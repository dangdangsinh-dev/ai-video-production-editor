import test from 'node:test';
import assert from 'node:assert/strict';
import { studySampleTimes, summarizeStudy, suggestStudyDirection, appendStudyDirection, buildReferenceAnalysisPrompt, referenceStudyLink } from './referenceVideoStudy.ts';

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

test('color statistics reflect saturation and warm/cool bias, not camera identification', () => {
    const pixel = (time: number, r: number, g: number, b: number) => ({ time, rgba: Uint8ClampedArray.from([r,g,b,255]) });
    const study = summarizeStudy(2, 16, 9, [pixel(.5, 200, 80, 20), pixel(1.5, 200, 80, 20)]);
    assert.ok(study.saturation > .8);
    assert.ok(study.colorBias > .6);
    assert.match(suggestStudyDirection(study), /warm accents/);
    assert.ok(study.tonalContrast < 1e-8);
});

test('segment metrics are separated at an estimated cut and cover the full duration', () => {
    const study = summarizeStudy(4, 16, 9, [frame(.5, 10), frame(1.5, 10), frame(2.5, 240), frame(3.5, 240)]);
    assert.equal(study.segments.length, 2);
    assert.deepEqual(study.segments.map(s => [s.start,s.end,s.samples]), [[0,2,2],[2,4,2]]);
    assert.ok(study.segments[0].brightness < .1 && study.segments[1].brightness > .9);
});
test('all neighboring samples being cuts gives unknown motion rather than zero motion', () => {
    const study = summarizeStudy(2, 16, 9, [frame(.5, 0), frame(1.5, 255)]);
    assert.equal(study.visualChange, null);
    assert.ok(study.segments.every(s => s.visualChange === null));
});
test('external analysis prompt is useful without a sample and includes estimates only when available', () => {
    const prompt = buildReferenceAnalysisPrompt();
    assert.match(prompt, /góc máy/);
    assert.match(prompt, /không sao chép/);
    assert.doesNotMatch(prompt, /Local estimates/);
    const study = summarizeStudy(2, 16, 9, [frame(.5, 0), frame(1.5, 255)]);
    assert.match(buildReferenceAnalysisPrompt(study), /1 possible cuts/);
    assert.match(buildReferenceAnalysisPrompt(study), /not ground truth/);
});

test('reference links are explicit http(s) handoffs only', () => {
    assert.equal(referenceStudyLink(' https://example.com/video?q=1 '), 'https://example.com/video?q=1');
    for (const raw of ['', 'javascript:alert(1)', 'file:///tmp/a.mp4', 'data:text/html,test', 'https://user:pass@example.com', '//example.com/a']) assert.equal(referenceStudyLink(raw), null);
});
test('study prompt teaches original script and filming with optional target idea and valid URL', () => {
    const prompt = buildReferenceAnalysisPrompt(undefined, { link: 'https://example.com/video', projectIdea: 'Phim tình cảm 9:16' });
    assert.match(prompt, /https:\/\/example\.com\/video/);
    assert.match(prompt, /Phim tình cảm 9:16/);
    assert.match(prompt, /cấu trúc kịch bản/);
    assert.match(prompt, /khung kịch bản nguyên bản/);
    assert.doesNotMatch(buildReferenceAnalysisPrompt(undefined, { link: 'javascript:alert(1)' }), /javascript:/);
});
