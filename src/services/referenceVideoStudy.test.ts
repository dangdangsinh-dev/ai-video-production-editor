import test from 'node:test';
import assert from 'node:assert/strict';
import { studySampleTimes, summarizeStudy, suggestStudyDirection, appendStudyDirection } from './referenceVideoStudy.ts';

const frame = (time: number, rgb: number) => ({ time, rgba: Uint8ClampedArray.from([rgb,rgb,rgb,255,rgb,rgb,rgb,255]) });

test('sampling is bounded, ordered and avoids endpoints', () => {
    const times = studySampleTimes(600);
    assert.equal(times.length, 240);
    assert.ok(times[0] > 0 && times.at(-1)! < 600);
    assert.ok(times.every((t,i) => !i || t > times[i-1]));
    assert.equal(studySampleTimes(.01).length, 2);
    assert.throws(() => studySampleTimes(Infinity));
});
test('static frames do not create cuts, measure dark exposure', () => {
    const s = summarizeStudy(3, 1080, 1920, [frame(.5, 25), frame(1.5, 25), frame(2.5, 25)]);
    assert.deepEqual(s.cuts, []);
    assert.equal(s.meanSegment, 3);
    assert.equal(s.visualChange, 0);
    assert.match(suggestStudyDirection(s), /low-key/);
});
test('abrupt frame changes create approximate cuts and exclude cut motion', () => {
    const s = summarizeStudy(4, 1920, 1080, [frame(.5, 10), frame(1.5, 10), frame(2.5, 240), frame(3.5, 240)]);
    assert.deepEqual(s.cuts, [2]);
    assert.equal(s.meanSegment, 2);
    assert.equal(s.visualChange, 0);
    assert.match(suggestStudyDirection(s), /brisk/);
});
test('small changes are not cuts and are measured separately', () => {
    const s = summarizeStudy(2, 16, 9, [frame(.5, 100), frame(1.5, 120)]);
    assert.deepEqual(s.cuts, []);
    assert.ok(s.visualChange > 0);
});
test('rejects invalid metadata, frame times and dimensions', () => {
    assert.throws(() => summarizeStudy(3, 0, 9, [frame(.5, 10), frame(1.5, 10)]));
    assert.throws(() => summarizeStudy(3, 16, 9, [frame(.5, 10), frame(.5, 20)]));
    assert.throws(() => summarizeStudy(3, 16, 9, [frame(.5, 10)]));
});
test('study direction is optional and cannot erase the original shot prompt', () => {
    assert.equal(appendStudyDirection('Shot 1', '  '), 'Shot 1');
    assert.match(appendStudyDirection('Shot 1', 'Long takes'), /^Shot 1\n\n.*Long takes$/);
    assert.match(suggestStudyDirection(summarizeStudy(2, 16, 9, [frame(.5, 200), frame(1.5, 200)])), /chosen aspect ratio/);
});
