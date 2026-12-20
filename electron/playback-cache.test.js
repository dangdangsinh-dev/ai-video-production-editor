const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
const fs = require('node:fs');
const os = require('node:os');
const { buildCacheEncodeArgs } = require('./playback-cache');

test('render cache encode args: JPEG pipe in, short-GOP H.264 out', () => {
    const args = buildCacheEncodeArgs({ fps: 24, outputPath: '/tmp/x.mp4', encoder: 'libx264' });
    assert.deepEqual(args.slice(args.indexOf('-f'), args.indexOf('-f') + 2), ['-f', 'image2pipe']);
    assert.ok(args.includes('pipe:0'));
    assert.equal(args[args.indexOf('-g') + 1], '12');
    assert.equal(args[args.length - 1], '/tmp/x.mp4');
    const vt = buildCacheEncodeArgs({ fps: 25, outputPath: '/tmp/y.mp4', encoder: 'h264_videotoolbox' });
    assert.equal(vt[vt.indexOf('-c:v', vt.indexOf('pipe:0')) + 1], 'h264_videotoolbox');
});


test('optimized media preparation resolves the source through the approval capability', async () => {
    const handlers = new Map();
    const ipcMain = { handle: (channel, handler) => handlers.set(channel, handler) };
    const approvedPath = '/approved/media/source.mov';
    let resolvedInput = null;
    let preparedInput = null;
    const { registerPlaybackCacheIpc } = require('./playback-cache');
    registerPlaybackCacheIpc(ipcMain, {
        getFfmpegPath: () => '/usr/bin/ffmpeg',
        getCacheRoot: () => '/cache',
        resolveSourcePath: async (candidate) => {
            resolvedInput = candidate;
            return approvedPath;
        },
        prepareVideoProxy: async (options) => {
            preparedInput = options;
            return { proxyPath: '/cache/proxy.mp4', durationSeconds: 12 };
        },
    });

    const result = await handlers.get('playback:prepareMedia')(null, {
        filePath: '/user-selected/source.mov',
        fileName: 'source.mov',
        variant: 'optimized',
    });

    assert.equal(result.ok, true);
    assert.equal(resolvedInput, '/user-selected/source.mov');
    assert.equal(preparedInput.sourcePath, approvedPath);
    assert.equal(preparedInput.cacheRoot, path.join('/cache', 'optimized-media'));
    assert.equal(result.durationSeconds, 12);
});

test('optimized media preparation fails closed when no approval resolver is configured', async () => {
    const handlers = new Map();
    const ipcMain = { handle: (channel, handler) => handlers.set(channel, handler) };
    const { registerPlaybackCacheIpc } = require('./playback-cache');
    registerPlaybackCacheIpc(ipcMain, {
        getFfmpegPath: () => '/usr/bin/ffmpeg',
        getCacheRoot: () => '/cache',
        prepareVideoProxy: async () => ({ proxyPath: '/cache/proxy.mp4' }),
    });

    const result = await handlers.get('playback:prepareMedia')(null, { filePath: '/outside/source.mov' });
    assert.equal(result.ok, false);
    assert.match(result.error, /resolver is required/i);
});


test('render cache rejects oversized frame payloads before buffering', () => {
    const { toBuffer, MAX_FRAME_BYTES } = require('./playback-cache');
    assert.throws(() => toBuffer(Buffer.alloc(MAX_FRAME_BYTES + 1)), /20 MiB limit/i);
    assert.equal(toBuffer(Buffer.alloc(16)).byteLength, 16);
});

test('render cache enforces a bounded number of active sessions and exposes shutdown cleanup', () => {
    const handlers = new Map();
    const ipcMain = { handle: (channel, handler) => handlers.set(channel, handler) };
    const { registerPlaybackCacheIpc, MAX_ACTIVE_SESSIONS } = require('./playback-cache');
    const lifecycle = registerPlaybackCacheIpc(ipcMain, {
        getFfmpegPath: () => '/usr/bin/ffmpeg',
        getCacheRoot: () => '/cache',
        resolveSourcePath: async (candidate) => candidate,
        prepareVideoProxy: async () => ({ proxyPath: '/cache/proxy.mp4' }),
    });
    assert.equal(MAX_ACTIVE_SESSIONS, 2);
    assert.equal(typeof lifecycle.dispose, 'function');
    lifecycle.dispose();
});

test('render cache clear rejects malformed keys instead of broadening the clear request', async () => {
    const handlers = new Map();
    const ipcMain = { handle: (channel, handler) => handlers.set(channel, handler) };
    const root = fs.mkdtempSync(path.join(os.tmpdir(), 'creative-studio-playback-cache-'));
    try {
        const { registerPlaybackCacheIpc } = require('./playback-cache');
        registerPlaybackCacheIpc(ipcMain, {
            getFfmpegPath: () => '/usr/bin/ffmpeg',
            getCacheRoot: () => root,
            prepareVideoProxy: async () => ({ proxyPath: path.join(root, 'proxy.mp4') }),
            resolveSourcePath: async (candidate) => candidate,
        });
        const result = await handlers.get('playback:cacheClear')(null, { keys: ['../outside'] });
        assert.equal(result.ok, false);
        assert.match(result.error, /invalid cache key/i);
    } finally {
        fs.rmSync(root, { recursive: true, force: true });
    }
});

test('render cache prevents overlapping sessions from publishing the same key', async () => {
    const handlers = new Map();
    const ipcMain = { handle: (channel, handler) => handlers.set(channel, handler) };
    const root = fs.mkdtempSync(path.join(os.tmpdir(), 'creative-studio-playback-session-'));
    const ffmpegStatic = require('ffmpeg-static');
    if (!ffmpegStatic || !fs.existsSync(ffmpegStatic)) {
        fs.rmSync(root, { recursive: true, force: true });
        return;
    }
    const { registerPlaybackCacheIpc } = require('./playback-cache');
    const lifecycle = registerPlaybackCacheIpc(ipcMain, {
        getFfmpegPath: () => ffmpegStatic,
        getCacheRoot: () => root,
        prepareVideoProxy: async () => ({ proxyPath: path.join(root, 'proxy.mp4') }),
        resolveSourcePath: async (candidate) => candidate,
    });
    try {
        const first = await handlers.get('playback:cacheBegin')(null, { key: 'same-cache-key', fps: 24 });
        assert.equal(first.ok, true, first.error);
        const duplicate = await handlers.get('playback:cacheBegin')(null, { key: 'same-cache-key', fps: 24 });
        assert.equal(duplicate.ok, false);
        assert.match(duplicate.error, /already active/i);
        const canceled = await handlers.get('playback:cacheEnd')(null, { sessionId: first.sessionId, cancel: true });
        assert.equal(canceled.ok, true, canceled.error);
    } finally {
        lifecycle.dispose();
        fs.rmSync(root, { recursive: true, force: true });
    }
});
