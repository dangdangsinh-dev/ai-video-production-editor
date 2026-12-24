import test from 'node:test';
import assert from 'node:assert/strict';
import { inspectMediaModel, runSelectedMedia, mediaFailure } from './productionGateway.ts';
import { attachExternalTake, buildExternalShotPrompt, externalClipMime, filmSequentially } from './externalFilming.ts';
import { collectAssetPathsFromProjectJson } from './projectAssetService.ts';

const catalog = (...models: { name: string; supportedActions?: string[] }[]) => async () => (async function* () { yield* models; })();

test('selected model gates media requests without substituting a provider', async () => {
    let calls = 0;
    await assert.rejects(runSelectedMedia(catalog({ name: 'models/veo-new', supportedActions: ['predictLongRunning'] }), 'veo-old', 'predictLongRunning', async () => ++calls), /404/);
    await assert.rejects(runSelectedMedia(catalog({ name: 'models/veo-old', supportedActions: ['generateContent'] }), 'veo-old', 'predictLongRunning', async () => ++calls), /404/);
    assert.equal(calls, 0);
    assert.equal(await runSelectedMedia(catalog({ name: 'models/veo-old', supportedActions: ['predictLongRunning'] }), 'veo-old', 'predictLongRunning', async () => ++calls), 1);
});

test('missing catalog permission is unknown, not a proof of model failure', async () => {
    const unavailableCatalog = async () => { throw new Error('403'); };
    assert.equal(await inspectMediaModel(unavailableCatalog, 'veo', 'predictLongRunning'), 'unknown');
    assert.equal(await runSelectedMedia(unavailableCatalog, 'veo', 'predictLongRunning', async () => 42), 42);
});

test('zero quota and ordinary rate limiting do not retry billable media calls', async () => {
    let attempts = 0;
    for (const message of ['429 RESOURCE_EXHAUSTED limit: 0', '429 RESOURCE_EXHAUSTED limit: 10']) {
        await assert.rejects(runSelectedMedia(catalog({ name: 'image' }), 'image', 'predict', async () => { attempts++; throw new Error(message); }), /429/);
    }
    assert.equal(attempts, 2);
    assert.equal(mediaFailure(new Error('429 limit: 0')), 'zero-quota');
    assert.equal(mediaFailure(new Error('429 limit: 10')), 'rate-limit');
    assert.equal(mediaFailure(new Error('404 NOT_FOUND')), 'unavailable');
});

test('offline prompt handoff preserves shot motion, identity, and vertical format', () => {
    const shot = { shot: 2, description: 'Đinh lên xe', prompt: 'Red Hyundai', motionPrompt: 'Open passenger door' };
    const prompt = buildExternalShotPrompt(shot, '9:16');
    assert.match(prompt, /9:16/);
    assert.match(prompt, /Red Hyundai/);
    assert.match(prompt, /Open passenger door/);
    assert.match(prompt, /character identity/);
});

test('valid video imports preserve prior takes and select the new clip', () => {
    assert.equal(externalClipMime({ name: 'shot.mp4', type: '', size: 12 }), 'video/mp4');
    assert.equal(externalClipMime({ name: 'shot.webm', type: 'video/webm', size: 12 }), 'video/webm');
    assert.throws(() => externalClipMime({ name: 'shot.exe', type: 'video/mp4', size: 12 }));
    assert.throws(() => externalClipMime({ name: 'shot.mp4', type: 'video/mp4', size: 0 }));
    const previous = { shot: 2, description: 'Đinh lên xe', prompt: 'Red Hyundai', videoUrl: 'blob:old' };
    const imported = attachExternalTake(previous, 'blob:new');
    assert.equal(imported.videoUrl, 'blob:new');
    assert.deepEqual((imported as typeof previous & {videoVersions: string[]}).videoVersions, ['blob:old', 'blob:new']);
    assert.equal(previous.videoUrl, 'blob:old');
});

test('batch stops on first failure and reports only successful shots', async () => {
    const called: number[] = [];
    const result = await filmSequentially([1, 2, 3], async shot => {
        called.push(shot);
        return shot === 2 ? { ok: false, error: '429' } : { ok: true };
    });
    assert.deepEqual(result, { generatedCount: 1, error: '429' });
    assert.deepEqual(called, [1, 2]);
});

test('all video take paths remain protected from project orphan cleanup', () => {
    const paths = ['media/videos/storyboards/shot_02_video_v1.mp4', 'media/videos/storyboards/shot_02_video_v2.webm'];
    const json = JSON.stringify({ projectHub: { shotPrompts: [{ videoPath: paths[1], videoVersionPaths: [...paths, '../outside.mp4'] }] } });
    assert.deepEqual(new Set(collectAssetPathsFromProjectJson(json)), new Set(paths));
});
