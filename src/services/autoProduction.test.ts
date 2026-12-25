import test from 'node:test';
import assert from 'node:assert/strict';
import { productionReadiness, productionShotSignature, inspectProductionVideos } from './autoProduction.ts';
const shots = [{ shot: 2, sceneNumber: 1, sceneShotNumber: 2, videoUrl: 'b' }, { shot: 7, sceneNumber: 1, sceneShotNumber: 1, videoUrl: 'a', imageUrl: 'frame' }];
test('readiness never allows replacing an existing timeline', () => {
    assert.equal(productionReadiness(shots, 1).state, 'existing-timeline');
    assert.equal(productionReadiness(shots, 0).state, 'ready');
    assert.equal(productionReadiness([], 0).state, 'needs-storyboard');
    assert.deepEqual(productionReadiness([{shot: 3}], 0).missing, [3]);
    assert.equal(productionReadiness([shots[0], shots[0]], 0).state, 'invalid-shots');
});
test('all input videos are inspected in screen order and progress is exact', async () => {
    const progress: number[] = [];
    const result = await inspectProductionVideos(shots, async url => url, () => true, done => progress.push(done));
    assert.deepEqual(result.map(item => item.metadata), ['a','b']);
    assert.deepEqual(progress, [1,2]);
});
test('missing input does not invoke reader', async () => {
    let calls = 0;
    await assert.rejects(inspectProductionVideos([{shot: 3}], async () => ++calls, () => true, () => {}));
    assert.equal(calls, 0);
});
test('failed inspection stops and identifies shot', async () => {
    let calls = 0;
    await assert.rejects(inspectProductionVideos(shots, async () => { calls++; throw Error('codec'); }, () => true, () => {}), /Cảnh 7: codec/);
    assert.equal(calls, 1);
});
test('cancel after read prevents reporting or starting the next shot', async () => {
    let active = true;
    let progress = 0;
    await assert.rejects(inspectProductionVideos(shots, async () => { active = false; return 2; }, () => active, () => progress++), /đã dừng/);
    assert.equal(progress, 0);
    assert.notEqual(productionShotSignature(shots), productionShotSignature([{...shots[0],videoUrl:'other'}, shots[1]]));
});
