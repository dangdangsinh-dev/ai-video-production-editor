const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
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
