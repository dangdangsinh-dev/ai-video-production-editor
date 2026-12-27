import test from 'node:test';
import assert from 'node:assert/strict';
import { agentTimelineRevision, agentPlanContext, agentPlanFreshness, selectAgentNonDelete, agentReadySelection, agentDeleteCount } from './agentPlanGuard.ts';
import type { EditPlanOperation, TimelineClip, TimelineTrack } from '../types';

const clip: TimelineClip = { id: 'clip', mediaId: 'media', trackId: 'track', start: 0, end: 5, duration: 5, speed: 1, effect: null };
const track: TimelineTrack = { id: 'track', type: 'video', isLocked: false, isMuted: false };
const operations: EditPlanOperation[] = [
    { type: 'trim_clip', id: 'trim', clipId: 'clip', reason: '', confidence: 1, end: 4 },
    { type: 'delete_clip', id: 'delete', clipId: 'clip', reason: '', confidence: 1, ripple: true },
    { type: 'move_clip', id: 'move', clipId: 'clip', reason: '', confidence: 1, start: 1 },
];

test('new plans exclude deletion by default and cannot select already applied operations', () => {
    assert.deepEqual(selectAgentNonDelete(operations), ['trim', 'move']);
    assert.deepEqual(selectAgentNonDelete(operations, ['trim']), ['move']);
    assert.equal(agentDeleteCount(operations, ['trim', 'move']), 0);
    assert.equal(agentDeleteCount(operations, ['delete', 'delete']), 1);
});
test('apply selects only real, ready, selected and unapplied operations', () => {
    assert.deepEqual(agentReadySelection(operations, ['move', 'delete', 'trim', 'fake'], ['trim', 'delete', 'fake'], ['trim']), ['delete']);
    assert.deepEqual(agentReadySelection(operations, ['move', 'trim'], ['move', 'trim']), ['trim', 'move']);
    assert.deepEqual(agentReadySelection(operations, ['trim'], [], []), []);
});
test('plan freshness checks goal and relevant timeline changes', () => {
    const revision = agentTimelineRevision([clip], [track]);
    const saved = agentPlanContext('Goal', revision);
    assert.equal(agentPlanFreshness(saved, agentPlanContext(' Goal ', revision)), 'ready');
    assert.equal(agentPlanFreshness(saved, agentPlanContext('Different', revision)), 'objective-changed');
    assert.equal(agentPlanFreshness(saved, agentPlanContext('Goal', agentTimelineRevision([{ ...clip, end: 4 }], [track]))), 'timeline-changed');
    assert.equal(agentPlanFreshness(saved, agentPlanContext('Goal', agentTimelineRevision([clip], [{ ...track, isLocked: true }]))), 'timeline-changed');
    assert.equal(agentPlanFreshness(null, saved), 'missing');
});
test('revision ignores object identity but catches source trims, mute and clip replacement', () => {
    const initial = agentTimelineRevision([clip], [track]);
    assert.equal(agentTimelineRevision([{ ...clip }], [{ ...track }]), initial);
    assert.notEqual(agentTimelineRevision([{ ...clip, sourceIn: 1 }], [track]), initial);
    assert.notEqual(agentTimelineRevision([clip], [{ ...track, isMuted: true }]), initial);
    assert.notEqual(agentTimelineRevision([{ ...clip, mediaId: 'other' }], [track]), initial);
    assert.notEqual(agentTimelineRevision([], [track]), initial);
});
