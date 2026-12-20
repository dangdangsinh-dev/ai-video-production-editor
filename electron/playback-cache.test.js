const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
const fs = require('node:fs');
const os = require('node:os');
const { EventEmitter } = require('node:events');
const { PassThrough, Writable } = require('node:stream');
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

test('render cache retains key lock while an encoder is shutting down', async () => {
    const handlers = new Map();
    const ipcMain = { handle: (channel, handler) => handlers.set(channel, handler) };
    const root = fs.mkdtempSync(path.join(os.tmpdir(), 'creative-studio-cache-shutdown-'));
    let child;
    const spawnProcess = () => {
        child = new EventEmitter();
        child.stderr = new PassThrough();
        child.stdin = new Writable({ write(_chunk, _encoding, callback) { callback(); } });
        child.kill = () => true;
        return child;
    };
    const { registerPlaybackCacheIpc } = require('./playback-cache');
    const lifecycle = registerPlaybackCacheIpc(ipcMain, {
        getFfmpegPath: () => '/fake/ffmpeg',
        getCacheRoot: () => root,
        prepareVideoProxy: async () => ({ proxyPath: path.join(root, 'proxy.mp4') }),
        resolveSourcePath: async (candidate) => candidate,
        spawnProcess,
    });
    try {
        const invalidRate = await handlers.get('playback:cacheBegin')(null, { key: 'invalid-rate-key', fps: Number.NaN });
        assert.equal(invalidRate.ok, false);
        assert.match(invalidRate.error, /frame rate/i);
        const first = await handlers.get('playback:cacheBegin')(null, { key: 'locked-cache-key', fps: 24 });
        assert.equal(first.ok, true, first.error);
        const clearWhileActive = await handlers.get('playback:cacheClear')(null, { keys: ['locked-cache-key'] });
        assert.equal(clearWhileActive.ok, false);
        assert.match(clearWhileActive.error, /active/i);
        const ending = handlers.get('playback:cacheEnd')(null, { sessionId: first.sessionId, cancel: true });
        const duplicate = await handlers.get('playback:cacheBegin')(null, { key: 'locked-cache-key', fps: 24 });
        assert.equal(duplicate.ok, false);
        assert.match(duplicate.error, /already active/i);
        const frame = await handlers.get('playback:cacheFrame')(null, { sessionId: first.sessionId, jpeg: Buffer.from([1, 2, 3]) });
        assert.equal(frame.ok, false);
        assert.match(frame.error, /already ending/i);
        child.emit('close', 0);
        const canceled = await ending;
        assert.equal(canceled.ok, true, canceled.error);
        const next = await handlers.get('playback:cacheBegin')(null, { key: 'locked-cache-key', fps: 24 });
        assert.equal(next.ok, true, next.error);
        const cancelNext = handlers.get('playback:cacheEnd')(null, { sessionId: next.sessionId, cancel: true });
        child.emit('close', 0);
        await cancelNext;
    } finally {
        lifecycle.dispose();
        fs.rmSync(root, { recursive: true, force: true });
    }
});


test('render cache rejects coercible non-string keys and malformed clear payloads', async () => {
    const handlers = new Map();
    const ipcMain = { handle: (channel, handler) => handlers.set(channel, handler) };
    const root = fs.mkdtempSync(path.join(os.tmpdir(), 'creative-studio-cache-schema-'));
    try {
        const { registerPlaybackCacheIpc } = require('./playback-cache');
        registerPlaybackCacheIpc(ipcMain, {
            getFfmpegPath: () => '/fake/ffmpeg',
            getCacheRoot: () => root,
            prepareVideoProxy: async () => ({ proxyPath: path.join(root, 'proxy.mp4') }),
            resolveSourcePath: async (candidate) => candidate,
        });
        const invalidKey = await handlers.get('playback:cacheBegin')(null, { key: { toString: () => 'valid-cache-key' }, fps: 24 });
        assert.equal(invalidKey.ok, false);
        assert.match(invalidKey.error, /invalid cache key/i);
        for (const keys of ['valid-cache-key', 42, {}]) {
            const result = await handlers.get('playback:cacheClear')(null, { keys });
            assert.equal(result.ok, false);
            assert.match(result.error, /keys must be an array/i);
        }
        const nullKeys = await handlers.get('playback:cacheClear')(null, { keys: null });
        assert.equal(nullKeys.ok, false);
        assert.match(nullKeys.error, /keys must be an array/i);
        const invalidArray = await handlers.get('playback:cacheClear')(null, { keys: [42] });
        assert.equal(invalidArray.ok, false);
        assert.match(invalidArray.error, /invalid cache key/i);
    } finally {
        fs.rmSync(root, { recursive: true, force: true });
    }
});
