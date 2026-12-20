/**
 * FX bake: the renderer runs a clip's GPU effect stack frame by frame and
 * streams raw RGBA frames here; ffmpeg encodes them to an intermediate
 * ProRes 422 HQ .mov (with the clip's original audio) that the HQ export
 * then uses instead of the source. Stills are written as PNG.
 */
const path = require('path');
const fs = require('fs');
const { spawn } = require('child_process');
const { pathToFileURL } = require('url');
const { requestChildShutdown } = require('./process-shutdown');

const sessions = new Map();
let sessionCounter = 0;
let pendingSessions = 0;
const pendingOutputKeys = new Set();
const MAX_ACTIVE_BAKE_SESSIONS = 2;
const MAX_FRAME_WIDTH = 7680;
const MAX_FRAME_HEIGHT = 4320;
const MAX_FRAME_BYTES = MAX_FRAME_WIDTH * MAX_FRAME_HEIGHT * 4;

const safeName = (value) => String(value || 'fx').replace(/[^a-zA-Z0-9._-]+/g, '_').slice(0, 96) || 'fx';

const ensureBakeDir = async (folderPath, resolveApprovedProjectPath) => {
  if (!folderPath || typeof folderPath !== 'string') throw new Error('A project folder is required for FX bake.');
  if (typeof resolveApprovedProjectPath !== 'function') throw new Error('Project folder authorization is required for FX bake.');
  const dir = await resolveApprovedProjectPath(folderPath, 'renders/fx', { createParents: true });
  fs.mkdirSync(dir, { recursive: true });
  return dir;
};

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
  if (Buffer.isBuffer(bytes)) return bytes;
  if (bytes instanceof ArrayBuffer) return Buffer.from(bytes);
  if (ArrayBuffer.isView(bytes)) return Buffer.from(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  throw new Error('Unsupported frame data.');
};

function registerFxBakeIpc(ipcMain, {
  getFfmpegPath, resolveSourcePath, resolveApprovedProjectPath,
  acquireApprovedProjectOperation = async () => ({ release: () => {} }),
  runApprovedProjectOperation = async (_root, operation) => operation(),
  writeApprovedProjectFile = async (root, relativePath, bytes) => {
    const targetPath = path.resolve(root, relativePath);
    await fs.promises.mkdir(path.dirname(targetPath), { recursive: true });
    await fs.promises.writeFile(targetPath, bytes);
    return targetPath;
  },
  spawnProcess = spawn,
}) {
  ipcMain.handle('fx:bakeDir', async (_event, { folderPath, name, extension }) => {
    try {
      return await runApprovedProjectOperation(folderPath, async () => {
        const dir = await ensureBakeDir(folderPath, resolveApprovedProjectPath);
        const outputPath = path.join(dir, `${safeName(name)}.${safeName(extension || 'mov')}`);
        return { ok: true, dir, path: outputPath, url: pathToFileURL(outputPath).href };
      });
    } catch (error) {
      return { ok: false, error: error instanceof Error ? error.message : String(error) };
    }
  });

  ipcMain.handle('fx:resolveSource', async (_event, { folderPath, media }) => {
    const sourcePath = resolveSourcePath ? resolveSourcePath(folderPath, media) : null;
    return sourcePath ? { ok: true, path: sourcePath } : { ok: false, error: 'Source file is missing or offline.' };
  });

  ipcMain.handle('fx:bakeImage', async (_event, { folderPath, name, bytes, ext }) => {
    try {
      return await runApprovedProjectOperation(folderPath, async (approvedRoot) => {
        const dir = await ensureBakeDir(folderPath, resolveApprovedProjectPath);
        // Only still formats the app writes itself (PNG previews, OpenEXR renders).
        const extension = ext === 'exr' ? 'exr' : 'png';
        const relativePath = path.join('renders', 'fx', `${safeName(name)}.${extension}`);
        const outputPath = await writeApprovedProjectFile(approvedRoot || folderPath, relativePath, toBuffer(bytes));
        return { ok: true, path: outputPath, url: pathToFileURL(outputPath).href };
      });
    } catch (error) {
      return { ok: false, error: error instanceof Error ? error.message : String(error) };
    }
  });

  ipcMain.handle('fx:bakeVideoBegin', async (_event, options) => {
    let reserved = false;
    let outputKey = null;
    let lease = null;
    let keepLease = false;
    try {
      const { folderPath, name, width, height, fps, audioMedia, audioStart, audioDuration } = options || {};
      lease = await acquireApprovedProjectOperation(folderPath);
      const w = Math.round(Number(width));
      const h = Math.round(Number(height));
      const rate = Number(fps);
      if (sessions.size + pendingSessions >= MAX_ACTIVE_BAKE_SESSIONS) throw new Error('FX bake is busy; finish or cancel an active bake first.');
      pendingSessions += 1;
      reserved = true;
      if (!(w > 0 && h > 0) || w % 2 || h % 2 || w > MAX_FRAME_WIDTH || h > MAX_FRAME_HEIGHT) {
        throw new Error(`Invalid bake size ${w}x${h} (must be even and no larger than ${MAX_FRAME_WIDTH}x${MAX_FRAME_HEIGHT}).`);
      }
      if (!Number.isFinite(rate) || rate < 1 || rate > 120) throw new Error('Invalid bake frame rate (expected 1–120 fps).');
      if (w * h * 4 > MAX_FRAME_BYTES) throw new Error('FX bake frame exceeds the memory limit.');
      outputKey = `${path.resolve(folderPath)}::${safeName(name)}`;
      if (pendingOutputKeys.has(outputKey) || [...sessions.values()].some((session) => session.outputKey === outputKey)) {
        throw new Error('An FX bake for this output name is already active.');
      }
      pendingOutputKeys.add(outputKey);
      const dir = await ensureBakeDir(folderPath, resolveApprovedProjectPath);
      const outputPath = path.join(dir, `${safeName(name)}.mov`);
      sessionCounter += 1;
      const id = `bake-${Date.now()}-${sessionCounter}`;
      const tempPath = path.join(dir, `.${safeName(name)}-${sessionCounter}.partial.mov`);
      const audioPath = audioMedia && resolveSourcePath ? resolveSourcePath(folderPath, audioMedia) : null;

      const args = ['-hide_banner', '-loglevel', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgba', '-s', `${w}x${h}`, '-r', String(rate), '-i', 'pipe:0'];
      if (audioPath) {
        args.push('-ss', String(Math.max(0, Number(audioStart) || 0)));
        if (Number(audioDuration) > 0) args.push('-t', String(Number(audioDuration)));
        args.push('-i', audioPath, '-map', '0:v:0', '-map', '1:a:0?', '-c:a', 'pcm_s16le');
      }
      args.push('-c:v', 'prores_ks', '-profile:v', '3', '-pix_fmt', 'yuv422p10le', '-vendor', 'apl0', '-shortest', tempPath);

      const child = spawnProcess(getFfmpegPath(), args, { stdio: ['pipe', 'ignore', 'pipe'] });
      let stderr = '';
      child.stderr.on('data', (chunk) => {
        stderr = (stderr + chunk.toString()).slice(-4000);
      });
      let processError = null;
      let processClosed = false;
      // A child 'error' (for example, a failed spawn or kill) does not prove
      // the OS process has stopped writing. Only 'close' is the cleanup fence.
      const exited = new Promise((resolve) => {
        child.once('error', (error) => { processError = error; });
        child.once('close', (code) => {
          processClosed = true;
          resolve({ code, error: processError });
        });
      });
      child.stdin.on('error', () => {});
      sessions.set(id, {
        child, exited, outputPath, tempPath, outputKey, frameBytes: w * h * 4,
        getStderr: () => stderr, isProcessClosed: () => processClosed,
        releaseProjectOperation: lease.release,
      });
      keepLease = true;
      return { ok: true, sessionId: id };
    } catch (error) {
      return { ok: false, error: error instanceof Error ? error.message : String(error) };
    } finally {
      if (reserved) pendingSessions = Math.max(0, pendingSessions - 1);
      if (outputKey) pendingOutputKeys.delete(outputKey);
      if (!keepLease) await lease?.release?.();
    }
  });

  ipcMain.handle('fx:bakeVideoFrame', async (_event, { sessionId, pixels }) => {
    const session = sessions.get(sessionId);
    if (!session) return { ok: false, error: 'Unknown bake session.' };
    if (session.ending) return { ok: false, error: 'Bake session is already ending.' };
    try {
      const buffer = toBuffer(pixels);
      if (buffer.length !== session.frameBytes) throw new Error(`Frame has ${buffer.length} bytes, expected ${session.frameBytes}.`);
      const accepted = session.child.stdin.write(buffer);
      if (!accepted) await waitForDrain(session.child.stdin);
      return { ok: true };
    } catch (error) {
      return { ok: false, error: error instanceof Error ? error.message : String(error) };
    }
  });

  ipcMain.handle('fx:bakeVideoEnd', async (_event, { sessionId, cancel }) => {
    const session = sessions.get(sessionId);
    if (!session) return { ok: false, error: 'Unknown bake session.' };
    if (session.ending) return { ok: false, error: 'Bake session is already ending.' };
    session.ending = true;
    try {
      if (cancel) {
        // A synchronous kill() failure is not proof that the encoder exited.
        // Retain the lease until the child's close event settles session.exited.
        requestChildShutdown(session.child, session.exited);
        await session.exited;
        fs.rmSync(session.tempPath, { force: true });
        return { ok: true, canceled: true };
      }
      session.child.stdin.end();
      const { code, error: processError } = await session.exited;
      if (code !== 0) {
        fs.rmSync(session.tempPath, { force: true });
        const cause = processError ? `: ${processError.message}` : '';
        throw new Error(`ffmpeg exited with ${code}${cause}: ${session.getStderr()}`);
      }
      fs.renameSync(session.tempPath, session.outputPath);
      return { ok: true, path: session.outputPath, url: pathToFileURL(session.outputPath).href };
    } catch (error) {
      // A failure while closing stdin must not release the project lease while
      // FFmpeg may still be writing its partial output. Stop and await the child
      // before deleting the temporary file or allowing another project operation.
      if (!session.isProcessClosed()) {
        requestChildShutdown(session.child, session.exited);
        await session.exited;
      }
      let message = error instanceof Error ? error.message : String(error);
      try {
        fs.rmSync(session.tempPath, { force: true });
      } catch (cleanupError) {
        const cleanupMessage = cleanupError instanceof Error ? cleanupError.message : String(cleanupError);
        message = `${message}; temporary output cleanup failed: ${cleanupMessage}`;
      }
      return { ok: false, error: message };
    } finally {
      sessions.delete(sessionId);
      await session.releaseProjectOperation?.();
    }
  });

  const dispose = () => {
    const cleanup = [];
    for (const [id, session] of sessions) {
      sessions.delete(id);
      cleanup.push((async () => {
        requestChildShutdown(session.child, session.exited);
        await session.exited;
        try {
          fs.rmSync(session.tempPath, { force: true });
        } finally {
          await session.releaseProjectOperation?.();
        }
      })());
    }
    return Promise.all(cleanup);
  };

  return { dispose };
}

module.exports = {
  registerFxBakeIpc,
  MAX_ACTIVE_BAKE_SESSIONS,
  MAX_FRAME_WIDTH,
  MAX_FRAME_HEIGHT,
  MAX_FRAME_BYTES,
};
