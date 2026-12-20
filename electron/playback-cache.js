/**
 * Playback performance (Render cache + Optimized Media), main process side.
 *
 * Render cache: the renderer composites a timeline section frame by frame with the same code
 * as the program monitor (src/playback/compositor.ts) and streams JPEG frames here; ffmpeg
 * encodes them to an H.264 file that the monitor then plays instead of compositing live
 * (like Premiere "Render In to Out" / Resolve Smart Cache). Files are keyed by a content
 * hash of the section, so a changed clip, effect or grade simply misses the cache.
 *
 * Optimized Media: full-resolution, edit-friendly H.264 of heavy sources (ProRes, H.265
 * 10-bit, RAW wrappers …) next to the 1280 px editing proxies from prepareVideoProxy().
 */
const path = require('path');
const fs = require('fs');
const { spawn } = require('child_process');
const { pathToFileURL } = require('url');
const { requestChildShutdown } = require('./process-shutdown');

const sessions = new Map();
let sessionCounter = 0;
let pendingSessions = 0;

const CACHE_KEY_PATTERN = /^[a-z0-9-]{6,80}$/;
const MAX_ACTIVE_SESSIONS = 2;
const MAX_FRAME_BYTES = 20 * 1024 * 1024;

const waitForDrain = (stream) => new Promise((resolve, reject) => {
  const cleanup = () => {
    stream.removeListener('drain', onDrain);
    stream.removeListener('error', onError);
    stream.removeListener('close', onClose);
  };
  const onDrain = () => { cleanup(); resolve(); };
  const onError = (error) => { cleanup(); reject(error); };
  const onClose = () => { cleanup(); reject(new Error('FFmpeg input closed before frame data was flushed.')); };
  stream.once('drain', onDrain);
  stream.once('error', onError);
  stream.once('close', onClose);
});

const toBuffer = (bytes) => {
  if (!bytes) throw new Error('Missing frame data.');
  if (Buffer.isBuffer(bytes) || bytes instanceof ArrayBuffer || ArrayBuffer.isView(bytes)) {
    if (bytes.byteLength > MAX_FRAME_BYTES) throw new Error('Frame exceeds the 20 MiB limit.');
    if (Buffer.isBuffer(bytes)) return bytes;
    if (bytes instanceof ArrayBuffer) return Buffer.from(bytes);
    return Buffer.from(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  }
  throw new Error('Unsupported frame data.');
};

/** ffmpeg arguments for a render-cache file from a JPEG frame stream on stdin. */
const buildCacheEncodeArgs = ({ fps, outputPath, encoder = 'libx264' }) => {
  const rate = Math.max(1, Math.min(120, Number(fps) || 24));
  const args = ['-hide_banner', '-loglevel', 'error', '-y', '-f', 'image2pipe', '-framerate', String(rate), '-c:v', 'mjpeg', '-i', 'pipe:0'];
  if (encoder === 'h264_videotoolbox') {
    args.push('-c:v', 'h264_videotoolbox', '-b:v', '24M', '-allow_sw', '1');
  } else {
    args.push('-c:v', 'libx264', '-preset', 'veryfast', '-crf', '17', '-tune', 'fastdecode');
  }
  // Short GOP: the monitor seeks into cached sections at every cut.
  args.push('-g', String(Math.max(1, Math.round(rate / 2))), '-pix_fmt', 'yuv420p', '-an', '-movflags', '+faststart', '-f', 'mp4', outputPath);
  return args;
};

const cacheFileName = (key) => `${key}.mp4`;

function registerPlaybackCacheIpc(ipcMain, { getFfmpegPath, getCacheRoot, prepareVideoProxy, resolveSourcePath, spawnProcess = spawn }) {
  const renderCacheDir = () => {
    const dir = path.join(getCacheRoot(), 'render-cache');
    fs.mkdirSync(dir, { recursive: true });
    return dir;
  };

  const startEncoder = (key, fps, encoder, uniqueId) => {
    const dir = renderCacheDir();
    const outputPath = path.join(dir, cacheFileName(key));
    const tempPath = path.join(dir, `.${key}-${uniqueId}.partial.mp4`);
    const child = spawnProcess(getFfmpegPath(), buildCacheEncodeArgs({ fps, outputPath: tempPath, encoder }), { stdio: ['pipe', 'ignore', 'pipe'] });
    let stderr = '';
    child.stderr.on('data', (chunk) => { stderr = (stderr + chunk.toString()).slice(-4000); });
    const exited = new Promise((resolve) => {
      child.on('close', (code) => resolve(code));
      child.on('error', () => resolve(-1));
    });
    child.stdin.on('error', () => {});
    return { child, exited, outputPath, tempPath, getStderr: () => stderr, encoder };
  };

  ipcMain.handle('playback:cacheBegin', async (_event, { key, fps } = {}) => {
    let reserved = false;
    try {
      if (typeof key !== 'string' || !CACHE_KEY_PATTERN.test(key)) throw new Error('Invalid cache key.');
      const rate = Number(fps);
      if (!Number.isFinite(rate) || rate < 1 || rate > 120) throw new Error('Invalid cache frame rate (expected 1–120 fps).');
      if (sessions.size + pendingSessions >= MAX_ACTIVE_SESSIONS) throw new Error('Playback render cache is busy; finish or cancel an active render first.');
      if ([...sessions.values()].some((session) => session.key === key)) throw new Error('A render-cache session for this key is already active.');
      pendingSessions += 1;
      reserved = true;
      const encoder = process.platform === 'darwin' ? 'h264_videotoolbox' : 'libx264';
      sessionCounter += 1;
      const id = `cache-${Date.now()}-${sessionCounter}`;
      sessions.set(id, { ...startEncoder(key, rate, encoder, sessionCounter), key, fps: rate });
      return { ok: true, sessionId: id, encoder };
    } catch (error) {
      return { ok: false, error: error instanceof Error ? error.message : String(error) };
    } finally {
      if (reserved) pendingSessions = Math.max(0, pendingSessions - 1);
    }
  });

  ipcMain.handle('playback:cacheFrame', async (_event, { sessionId, jpeg } = {}) => {
    const session = sessions.get(sessionId);
    if (!session) return { ok: false, error: 'Unknown cache session.' };
    if (session.ending) return { ok: false, error: 'Cache session is already ending.' };
    try {
      const accepted = session.child.stdin.write(toBuffer(jpeg));
      if (!accepted) await waitForDrain(session.child.stdin);
      return { ok: true };
    } catch (error) {
      return { ok: false, error: error instanceof Error ? error.message : String(error) };
    }
  });

  ipcMain.handle('playback:cacheEnd', async (_event, { sessionId, cancel } = {}) => {
    const session = sessions.get(sessionId);
    if (!session) return { ok: false, error: 'Unknown cache session.' };
    if (session.ending) return { ok: false, error: 'Cache session is already ending.' };
    session.ending = true;
    try {
      if (cancel) {
        session.child.kill('SIGKILL');
        await session.exited;
        fs.rmSync(session.tempPath, { force: true });
        return { ok: true, canceled: true };
      }
      session.child.stdin.end();
      const code = await session.exited;
      if (code !== 0) {
        fs.rmSync(session.tempPath, { force: true });
        throw new Error(`ffmpeg (${session.encoder}) exited with ${code}: ${session.getStderr()}`);
      }
      fs.renameSync(session.tempPath, session.outputPath);
      return { ok: true, key: session.key, path: session.outputPath, url: pathToFileURL(session.outputPath).href };
    } catch (error) {
      return { ok: false, error: error instanceof Error ? error.message : String(error) };
    } finally {
      sessions.delete(sessionId);
    }
  });

  ipcMain.handle('playback:cacheList', async () => {
    try {
      const dir = renderCacheDir();
      const entries = fs.readdirSync(dir)
        .filter((name) => name.endsWith('.mp4') && !name.startsWith('.'))
        .map((name) => {
          const filePath = path.join(dir, name);
          const stats = fs.statSync(filePath);
          return { key: name.replace(/\.mp4$/, ''), path: filePath, url: pathToFileURL(filePath).href, bytes: stats.size, mtimeMs: stats.mtimeMs };
        });
      return { ok: true, dir, entries, totalBytes: entries.reduce((sum, entry) => sum + entry.bytes, 0) };
    } catch (error) {
      return { ok: false, error: error instanceof Error ? error.message : String(error), entries: [] };
    }
  });

  ipcMain.handle('playback:cacheClear', async (_event, { keys } = {}) => {
    try {
      const dir = renderCacheDir();
      if (keys !== undefined && !Array.isArray(keys)) {
        throw new Error('Invalid cache clear request; keys must be an array.');
      }
      if (Array.isArray(keys) && keys.some((key) => typeof key !== 'string' || !CACHE_KEY_PATTERN.test(key))) {
        throw new Error('Invalid cache key in clear request.');
      }
      const wanted = Array.isArray(keys) ? new Set(keys) : null;
      const activeKeys = [...sessions.values()].map((session) => session.key);
      if (wanted ? activeKeys.some((key) => wanted.has(key)) : activeKeys.length > 0) {
        throw new Error('Cannot clear render cache while a matching render session is active.');
      }
      let removed = 0;
      for (const name of fs.readdirSync(dir)) {
        if (!name.endsWith('.mp4')) continue;
        if (wanted && !wanted.has(name.replace(/\.mp4$/, ''))) continue;
        fs.rmSync(path.join(dir, name), { force: true });
        removed += 1;
      }
      return { ok: true, removed };
    } catch (error) {
      return { ok: false, error: error instanceof Error ? error.message : String(error) };
    }
  });

  /** Editing proxy (1280 px) or Optimized Media (full resolution) for a local video file. */
  ipcMain.handle('playback:prepareMedia', async (_event, { filePath, fileName, variant } = {}) => {
    try {
      if (typeof resolveSourcePath !== 'function') throw new Error('Approved media path resolver is required.');
      const sourcePath = await resolveSourcePath(filePath);
      const optimized = variant === 'optimized';
      const result = await prepareVideoProxy({
        sourcePath,
        cacheRoot: path.join(getCacheRoot(), optimized ? 'optimized-media' : 'video-proxies'),
        fileName,
        ...(optimized ? { maxWidth: 7680, crf: 17 } : {}),
      });
      return {
        ok: true,
        variant: optimized ? 'optimized' : 'proxy',
        sourcePath,
        path: result.proxyPath,
        url: pathToFileURL(result.proxyPath).href,
        durationSeconds: typeof result.durationSeconds === 'number' ? result.durationSeconds : null,
      };
    } catch (error) {
      return { ok: false, error: error instanceof Error ? error.message : String(error) };
    }
  });
  const dispose = () => {
    for (const [id, session] of sessions) {
      sessions.delete(id);
      requestChildShutdown(session.child, session.exited);
      session.exited.finally(() => {
        try { fs.rmSync(session.tempPath, { force: true }); } catch { /* best-effort shutdown cleanup */ }
      });
    }
  };

  return { dispose };
}

module.exports = { registerPlaybackCacheIpc, buildCacheEncodeArgs, toBuffer, MAX_ACTIVE_SESSIONS, MAX_FRAME_BYTES };
