import test from 'node:test';
import assert from 'node:assert/strict';
import { simulateAgentEditPlan, type EditPlanExecutionContext } from './editPlanExecution.ts';
import type { EditPlan, EditPlanOperation, TimelineClip, TimelineTrack, MediaItem, TransitionType } from '../types';

const videoTrack: TimelineTrack = { id: 'v', type: 'video', isLocked: false, isMuted: false };
const lockedTrack: TimelineTrack = { id: 'locked', type: 'video', isLocked: true, isMuted: false };
const makeClip = (id: string, start: number, end: number, trackId = 'v'): TimelineClip =>
    ({ id, mediaId: id, trackId, start, end, duration: end - start, speed: 1, sourceIn: 0, sourceOut: end - start, effect: null });
const media = (clip: TimelineClip): MediaItem => ({ id: clip.mediaId, name: clip.id, type: 'video', url: '', source: 'upload', duration: 30 });
const context = (clips: TimelineClip[], tracks = [videoTrack, lockedTrack]): EditPlanExecutionContext => ({
    timelineClips: clips, timelineTracks: tracks, mediaItems: clips.map(media), selectedClipId: clips[0]?.id ?? null,
    normalizeClipTiming: (clip) => ({ ...clip }),
    createEditPlanClipSnapshot: (clip) => ({ clipId: clip.id, trackId: clip.trackId, trackLabel: clip.trackId, start: clip.start, end: clip.end, duration: clip.end - clip.start, label: clip.id }),
    getTrackTypeForMedia: (item) => item.type === 'audio' ? 'audio' : 'video',
    clampNumber: (value, min, max) => Math.min(max, Math.max(min, value)),
    minDuration: 0.05, validTransitionTypes: ['Cross Fade'],
});
const plan = (...operations: EditPlanOperation[]): EditPlan => ({ id: 'plan', createdAt: '', objective: '', summary: '', findings: [], operations, source: 'heuristic' });
const trim: EditPlanOperation = { id: 'trim', type: 'trim_clip', clipId: 'a', reason: '', confidence: 1, end: 4 };
const del: EditPlanOperation = { id: 'delete', type: 'delete_clip', clipId: 'b', reason: '', confidence: 1, ripple: false };

test('explicit empty selection is a no-op; omitted selection excludes delete operations', () => {
    const clips = [makeClip('a', 0, 5), makeClip('b', 5, 10)];
    const empty = simulateAgentEditPlan(plan(trim, del), [], context(clips));
    assert.deepEqual(empty.appliedOperationIds, []);
    assert.deepEqual(empty.preview.readyOperationIds, []);
    assert.deepEqual(empty.nextClips, clips);
    const invalid = simulateAgentEditPlan(plan(trim, del), null as unknown as string[], context(clips));
    assert.deepEqual(invalid.appliedOperationIds, []);
    const implicit = simulateAgentEditPlan(plan(trim, del), undefined, context(clips));
    assert.deepEqual(implicit.appliedOperationIds, ['trim']);
    assert.equal(implicit.nextClips.length, 2);
    assert.equal(implicit.nextClips[0].end, 4);
    assert.equal(implicit.nextClips[1], clips[1]);
    const explicit = simulateAgentEditPlan(plan(trim, del), ['delete'], context(clips));
    assert.deepEqual(explicit.appliedOperationIds, ['delete']);
    assert.equal(explicit.nextClips.length, 1);
    assert.equal(explicit.nextClips[0], clips[0]);
});

test('rejects duplicate operation IDs, unknown IDs, invalid numbers and unsupported transitions', () => {
    const clips = [makeClip('a', 0, 5)];
    const malformed = plan(trim, { ...trim }, { id: 'nan', type: 'move_clip', clipId: 'a', reason: '', confidence: 1, start: NaN },
        { id: 'infinite', type: 'trim_clip', clipId: 'a', reason: '', confidence: 1, end: Infinity },
        { id: 'transition', type: 'set_transition', clipId: 'a', reason: '', confidence: 1, transitionType: 'Unknown' as TransitionType });
    const result = simulateAgentEditPlan(malformed, ['trim', 'nan', 'infinite', 'transition', 'missing'], context(clips));
    assert.deepEqual(result.appliedOperationIds, []);
    assert.deepEqual(new Set(result.preview.rejectedOperationIds), new Set(['trim', 'nan', 'infinite', 'transition', 'missing']));
    assert.equal(result.preview.rejectedOperationIds.filter((id) => id === 'trim').length, 1);
    assert.equal(result.nextClips[0], clips[0]);
});

test('track locking, overlapping moves and source ranges prevent unsafe timeline edits', () => {
    const clips = [makeClip('a', 0, 5), makeClip('b', 5, 10), makeClip('c', 0, 5, 'locked')];
    const ops = plan({ id: 'move', type: 'move_clip', clipId: 'a', reason: '', confidence: 1, start: 6 },
        { ...trim, id: 'locked-edit', clipId: 'c' }, { ...trim, id: 'extend', end: 8 });
    const result = simulateAgentEditPlan(ops, undefined, context(clips));
    assert.deepEqual(result.appliedOperationIds, []);
    assert.deepEqual(result.preview.rejectedOperationIds, ['move', 'locked-edit', 'extend']);
    assert.deepEqual(result.nextClips, clips);
});

test('ripple delete moves only eligible later clips and exposes all changed clip IDs', () => {
    const clips = [makeClip('a', 0, 5), makeClip('b', 5, 10), makeClip('c', 11, 15), makeClip('d', 7, 9, 'locked')];
    const ripple = { ...del, ripple: true };
    const result = simulateAgentEditPlan(plan(ripple), ['delete'], context(clips));
    assert.deepEqual(result.appliedOperationIds, ['delete']);
    assert.deepEqual(result.nextClips.map((clip) => [clip.id, clip.start, clip.end]), [['a', 0, 5], ['c', 6, 10], ['d', 7, 9]]);
    assert.equal(result.nextClips[0], clips[0]);
    assert.equal(result.nextClips[2], clips[3]);
    assert.deepEqual(new Set(result.preview.touchedClipIds), new Set(['b', 'c']));
    assert.equal(clips[2].start, 11);
});

test('ripple delete rejects a new collision as one operation without removing anything', () => {
    const clips = [makeClip('a', 0, 6), makeClip('b', 5, 10), makeClip('c', 10, 15)];
    const result = simulateAgentEditPlan(plan({ ...del, ripple: true }), ['delete'], context(clips));
    assert.deepEqual(result.appliedOperationIds, []);
    assert.deepEqual(result.preview.rejectedOperationIds, ['delete']);
    assert.deepEqual(result.nextClips, clips);
    assert.equal(result.nextClips[1], clips[1]);
});

test('transition and text edits do not normalize unrelated clips and preview is deterministic', () => {
    const clips = [makeClip('a', 0, 5), makeClip('b', 5, 10)];
    const ctx = context(clips);
    let normalized = 0;
    ctx.normalizeClipTiming = (clip) => { normalized++; return { ...clip }; };
    const selected = ['transition', 'text'];
    const p = plan({ id: 'transition', type: 'set_transition', clipId: 'a', reason: '', confidence: 1, transitionType: 'Cross Fade' as TransitionType },
        { id: 'text', type: 'set_text_overlay', clipId: 'a', reason: '', confidence: 1, textContent: 'Title' });
    const result = simulateAgentEditPlan(p, selected, ctx);
    assert.deepEqual(result.appliedOperationIds, selected);
    assert.equal(normalized, 0);
    assert.equal(result.nextClips[1], clips[1]);
    assert.equal(result.nextClips[0].textConfig?.content, 'Title');
    assert.equal(clips[0].textConfig, undefined);
    assert.deepEqual(simulateAgentEditPlan(p, selected, ctx), result);
});

test('variable-speed trims and too-short transitions fail without changing the clip', () => {
    const ramped = { ...makeClip('a', 0, 5), speedRamp: {} as NonNullable<TimelineClip['speedRamp']> };
    const short = makeClip('short', 5, 5.08);
    const clips = [ramped, short];
    const result = simulateAgentEditPlan(plan(trim,
        { id: 'transition-short', type: 'set_transition', clipId: 'short', reason: '', confidence: 1, transitionType: 'Cross Fade' as TransitionType }), undefined, context(clips));
    assert.deepEqual(result.appliedOperationIds, []);
    assert.deepEqual(result.preview.rejectedOperationIds, ['trim', 'transition-short']);
    assert.equal(result.nextClips[0], ramped);
    assert.equal(result.nextClips[1], short);
});
