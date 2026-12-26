import test from 'node:test';
import assert from 'node:assert/strict';
import { buildRoughCutPlan, isSameRoughCut, chooseRoughCutAspectRatio } from './roughCutTimeline.ts';
import type { MediaItem } from '../types';

const video = (shot: number, duration: number, url = `asset-${shot}`): MediaItem => ({ id: `video-shot-${shot}-1`, name: `Shot ${shot}`, type: 'video', source: 'generated', url, duration });
test('creates all seven ordered clips on V1 with actual durations and no gaps', () => {
    const shots = Array.from({ length: 7 }, (_, i) => video(i + 1, i + 2));
    const plan = buildRoughCutPlan([], shots, 'v1');
    assert.equal(plan.mediaItems.length, 7);
    assert.deepEqual(plan.clips.map(c => c.mediaId), shots.map(s => s.id));
    assert.deepEqual(plan.clips.map(c => c.start), [0, 2, 5, 9, 14, 20, 27]);
    assert.equal(plan.clips[6].end, 35);
    assert.ok(plan.clips.every(c => c.trackId === 'v1' && c.sourceOut === c.duration));
});
test('re-export reuses media and detects a complete existing sequence, even with timing edits', () => {
    const shots = [video(1, 8), video(2, 6)];
    const first = buildRoughCutPlan([], shots, 'v1');
    const again = buildRoughCutPlan(first.mediaItems, shots.map(s => ({ ...s, id: s.id + '-retry' })), 'v1');
    assert.equal(again.mediaItems.length, 2);
    assert.ok(isSameRoughCut(first.clips, again.clips));
    assert.ok(isSameRoughCut([{ ...first.clips[0], end: 4 }, first.clips[1]], again.clips));
    assert.ok(!isSameRoughCut([first.clips[0], { ...first.clips[0], start: 8 }], again.clips));
});
test('preserves old media and adds changed takes without overwriting existing IDs', () => {
    const old = video(1, 8);
    const changed = video(1, 4, 'new-take');
    const plan = buildRoughCutPlan([old], [changed], 'v1');
    assert.equal(plan.mediaItems.length, 2);
    assert.equal(plan.mediaItems[0].url, old.url);
    assert.notEqual(plan.clips[0].mediaId, old.id);
});
test('matches vertical native sources and falls back on mixed formats', () => {
    assert.equal(chooseRoughCutAspectRatio([{ width: 720, height: 1280 }, { width: 1080, height: 1920 }]), '9:16');
    assert.equal(chooseRoughCutAspectRatio([{ width: 720, height: 1280 }, { width: 1920, height: 1080 }], '1:1'), '1:1');
});
test('invalid clip metadata blocks an incomplete rough cut', () => {
    assert.throws(() => buildRoughCutPlan([], [video(1, 0)], 'v1'));
});

test('optional original audio muting preserves the video track and clip duration', () => {
    const plan = buildRoughCutPlan([], [video(1,8),video(2,8)], 'v1', { muteOriginalAudio: true });
    assert.ok(plan.clips.every(c => c.volume === 0 && c.trackId === 'v1'));
    assert.equal(plan.clips[1].end,16);
    assert.equal(buildRoughCutPlan([], [video(1,8)], 'v1').clips[0].volume,undefined);
});
