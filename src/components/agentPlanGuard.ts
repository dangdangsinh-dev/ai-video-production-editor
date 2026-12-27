import type { EditPlanOperation, TimelineClip, TimelineTrack } from '../types';

/** Local review context. A changed objective or relevant timeline geometry invalidates approval. */
export type AgentPlanContext = { objective: string; revision: string };
export function agentTimelineRevision(clips: readonly TimelineClip[], tracks: readonly TimelineTrack[]): string {
    return JSON.stringify([
        tracks.map((track) => [track.id, track.type, track.isLocked, track.isMuted, track.isSolo ?? false]),
        clips.map((clip) => [clip.id, clip.mediaId, clip.trackId, clip.start, clip.end, clip.duration, clip.sourceIn ?? null,
            clip.sourceOut ?? null, clip.speed, clip.speedRamp ?? null, clip.disabled ?? false, clip.volume ?? null,
            clip.transitionOut ?? null, clip.textConfig ?? null]),
    ]);
}
export function agentPlanContext(objective: string, revision: string): AgentPlanContext {
    return { objective: objective.trim(), revision };
}
export function agentPlanFreshness(saved: AgentPlanContext | null, current: AgentPlanContext): 'missing' | 'objective-changed' | 'timeline-changed' | 'ready' {
    if (!saved) return 'missing';
    if (saved.objective !== current.objective) return 'objective-changed';
    if (saved.revision !== current.revision) return 'timeline-changed';
    return 'ready';
}
export function selectAgentNonDelete(operations: readonly EditPlanOperation[], applied: readonly string[] = []): string[] {
    const excluded = new Set(applied);
    return [...new Set(operations.filter((operation) => operation.type !== 'delete_clip' && !excluded.has(operation.id)).map((operation) => operation.id))];
}
export function agentReadySelection(operations: readonly EditPlanOperation[], selected: readonly string[], ready: readonly string[], applied: readonly string[] = []): string[] {
    const chosen = new Set(selected);
    const valid = new Set(ready);
    const excluded = new Set(applied);
    return [...new Set(operations.filter((operation) => chosen.has(operation.id) && valid.has(operation.id) && !excluded.has(operation.id)).map((operation) => operation.id))];
}
export function agentDeleteCount(operations: readonly EditPlanOperation[], ids: readonly string[]): number {
    const selected = new Set(ids);
    return new Set(operations.filter((operation) => operation.type === 'delete_clip' && selected.has(operation.id)).map((operation) => operation.id)).size;
}
