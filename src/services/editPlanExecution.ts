import type { EditPlan, EditPlanApplyResult, EditPlanOperation, EditPlanPreview, EditPlanTextPosition, EditPlanClipSnapshot, TimelineClip, TimelineTrack, MediaItem } from '../types';

export type EditPlanExecutionContext = {
    timelineClips: readonly TimelineClip[];
    timelineTracks: readonly TimelineTrack[];
    mediaItems: readonly MediaItem[];
    selectedClipId: string | null;
    normalizeClipTiming: (clip: TimelineClip) => TimelineClip;
    createEditPlanClipSnapshot: (clip: TimelineClip) => EditPlanClipSnapshot;
    getTrackTypeForMedia: (media: MediaItem) => 'video' | 'audio';
    clampNumber: (value: number, min: number, max: number) => number;
    minDuration: number;
    validTransitionTypes: readonly string[];
};

export type EditPlanSimulation = EditPlanApplyResult & {
    preview: EditPlanPreview;
    nextClips: TimelineClip[];
    nextSelectedClipId: string | null;
};

const finite = (value: unknown): value is number => typeof value === 'number' && Number.isFinite(value);
function validSequenceTiming(clip: TimelineClip, min: number): boolean {
    return finite(clip.start) && finite(clip.end) && clip.start >= 0 && clip.end - clip.start >= min - 1e-6 &&
        (clip.speed === undefined || (finite(clip.speed) && clip.speed > 0)) && (clip.duration === undefined || (finite(clip.duration) && clip.duration > 0)) &&
        (clip.sourceIn === undefined || (finite(clip.sourceIn) && clip.sourceIn >= 0)) && (clip.sourceOut === undefined || (finite(clip.sourceOut) && clip.sourceOut >= 0)) &&
        (clip.sourceIn === undefined || clip.sourceOut === undefined || clip.sourceOut > clip.sourceIn);
}
function validateOperation(operation: EditPlanOperation, validTransitions: readonly string[]): string | null {
    if (typeof operation.clipId !== 'string' || !operation.clipId.trim()) return 'Missing clip ID.';
    const optionalTime = (value: unknown) => value === undefined || (finite(value) && value >= 0);
    switch (operation.type) {
        case 'trim_clip':
            return optionalTime(operation.start) && optionalTime(operation.end) &&
                (operation.start !== undefined || operation.end !== undefined) ? null : 'Trim timing is missing or invalid.';
        case 'move_clip':
            return finite(operation.start) && operation.start >= 0 &&
                (operation.trackId === undefined || (typeof operation.trackId === 'string' && operation.trackId.trim())) ? null : 'Move target or timing is invalid.';
        case 'delete_clip':
            return operation.ripple === undefined || typeof operation.ripple === 'boolean' ? null : 'Invalid ripple delete flag.';
        case 'set_transition':
            return validTransitions.includes(operation.transitionType) &&
                (operation.transitionDuration === undefined || (finite(operation.transitionDuration) && operation.transitionDuration > 0)) ? null : 'Transition type or duration is invalid.';
        case 'set_text_overlay':
            return typeof operation.textContent === 'string' && operation.textContent.trim() &&
                (operation.textSize === undefined || (finite(operation.textSize) && operation.textSize > 0)) ? null : 'Text overlay content or size is invalid.';
        default:
            return 'Unknown edit operation.';
    }
}

/** Pure preview/execution simulation. No project writes and no implicit destructive selection. */
export function simulateAgentEditPlan(plan: EditPlan, selectedOperationIds: string[] | undefined, context: EditPlanExecutionContext): EditPlanSimulation {
    const { timelineClips, timelineTracks, mediaItems, selectedClipId, normalizeClipTiming, createEditPlanClipSnapshot,
        getTrackTypeForMedia, clampNumber, minDuration: MIN_TIMELINE_CLIP_DURATION, validTransitionTypes } = context;
    const operations = (Array.isArray(plan.operations) ? plan.operations : []).filter((operation) => operation && typeof operation.id === 'string' && operation.id.trim());
    const operationsToApply = new Set(selectedOperationIds === undefined
        ? operations.filter((operation) => operation.type !== 'delete_clip').map((operation) => operation.id)
        : Array.isArray(selectedOperationIds) ? selectedOperationIds.filter((id) => typeof id === 'string' && id.trim()) : []);
    const seen = new Set<string>();
    const duplicates = new Set<string>();
    for (const operation of operations) {
        if (seen.has(operation.id)) duplicates.add(operation.id);
        seen.add(operation.id);
    }
    const processed = new Set<string>();
    const changedClipIds = new Set<string>();
    const validTextPositions = new Set<EditPlanTextPosition>([
        'center',
        'top-left',
        'top-center',
        'top-right',
        'bottom-left',
        'bottom-center',
        'bottom-right',
    ]);
    const appliedOperationIds: string[] = [];
    const rejected: EditPlanApplyResult['rejected'] = [];
    const operationPreviews: EditPlanPreview['operationPreviews'] = [];
    let nextClips = [...timelineClips];
    let nextSelectedClipId = selectedClipId;

    const getClipIndex = (clipId: string) => nextClips.findIndex((clip) => clip.id === clipId);
    const getTrackById = (trackId: string) => timelineTracks.find((track) => track.id === trackId) || null;
    const overlapsAnyClip = (candidate: TimelineClip, ignoreClipId: string) =>
        nextClips.some((clip) =>
            clip.id !== ignoreClipId &&
            clip.trackId === candidate.trackId &&
            candidate.start < clip.end - 0.001 &&
            candidate.end > clip.start + 0.001,
        );
    const buildOperationTitle = (
        operation: EditPlanOperation,
        before?: EditPlanClipSnapshot | null,
        after?: EditPlanClipSnapshot | null,
    ) => {
        const reference = after || before;
        const clipLabel = reference ? `${reference.trackLabel} ${reference.label}` : typeof operation.clipId === 'string' ? operation.clipId : 'Unknown clip';
        switch (operation.type) {
            case 'trim_clip':
                return `Trim ${clipLabel}`;
            case 'move_clip':
                return `Move ${clipLabel}`;
            case 'delete_clip':
                return `${operation.ripple ? 'Ripple delete' : 'Delete'} ${clipLabel}`;
            case 'set_transition':
                return `Transition ${clipLabel}`;
            case 'set_text_overlay':
                return `Text overlay ${clipLabel}`;
            default:
                return clipLabel;
        }
    };
    const pushPreview = (
        operation: EditPlanOperation,
        status: 'ready' | 'rejected',
        message: string,
        before?: EditPlanClipSnapshot | null,
        after?: EditPlanClipSnapshot | null,
    ) => {
        operationPreviews.push({
            operationId: operation.id,
            status,
            title: buildOperationTitle(operation, before, after),
            message,
            before,
            after,
        });
    };
    const rejectOperation = (operation: EditPlanOperation, message: string, before?: EditPlanClipSnapshot | null, after?: EditPlanClipSnapshot | null) => {
        rejected.push({ operationId: operation.id, message });
        pushPreview(operation, 'rejected', message, before, after);
    };
    const acceptOperation = (operation: EditPlanOperation, before?: EditPlanClipSnapshot | null, after?: EditPlanClipSnapshot | null) => {
        appliedOperationIds.push(operation.id);
        if (before) changedClipIds.add(before.clipId);
        if (after) changedClipIds.add(after.clipId);
        pushPreview(operation, 'ready', typeof operation.reason === 'string' ? operation.reason : 'Ready.', before, after);
    };

    for (const id of operationsToApply) {
        if (seen.has(id)) continue;
        const message = 'Operation is not part of this plan.';
        rejected.push({ operationId: id, message });
        operationPreviews.push({ operationId: id, status: 'rejected', title: 'Unknown operation', message });
    }

    for (const operation of operations) {
        if (!operationsToApply.has(operation.id) || processed.has(operation.id)) continue;
        processed.add(operation.id);
        if (duplicates.has(operation.id)) {
            rejectOperation(operation, 'Duplicate operation ID; review the plan again.');
            continue;
        }
        const invalid = validateOperation(operation, validTransitionTypes);
        if (invalid) {
            rejectOperation(operation, invalid);
            continue;
        }

        const clipIndex = getClipIndex(operation.clipId);
        if (clipIndex < 0) {
            rejectOperation(operation, `Clip ${operation.clipId} no longer exists.`);
            continue;
        }

        const clip = nextClips[clipIndex];
        if (!validSequenceTiming(clip, MIN_TIMELINE_CLIP_DURATION)) {
            rejectOperation(operation, 'Clip timing is invalid; repair the clip before applying this plan.');
            continue;
        }
        const beforeSnapshot = createEditPlanClipSnapshot(clip);
        const currentTrack = getTrackById(clip.trackId);
        if (!currentTrack || currentTrack.isLocked) {
            rejectOperation(operation, `Track ${clip.trackId} is locked or unavailable.`, beforeSnapshot);
            continue;
        }

        if (operation.type === 'trim_clip') {
            if (clip.speedRamp) {
                rejectOperation(operation, 'Variable-speed clip requires manual trimming.', beforeSnapshot);
                continue;
            }
            const requestedStart = typeof operation.start === 'number' ? operation.start : clip.start;
            const requestedEnd = typeof operation.end === 'number' ? operation.end : clip.end;
            if (requestedStart < clip.start - 0.001 || requestedEnd > clip.end + 0.001) {
                rejectOperation(operation, 'Phase 1 trim operations may only shorten clips.', beforeSnapshot);
                continue;
            }
            if (requestedEnd - requestedStart < MIN_TIMELINE_CLIP_DURATION) {
                rejectOperation(operation, 'Trim would create an invalid clip duration.', beforeSnapshot);
                continue;
            }

            const speed = Math.max(0.05, clip.speed || 1);
            const currentSourceIn = clip.sourceIn ?? 0;
            const currentSourceOut = clip.sourceOut ?? (currentSourceIn + Math.max(MIN_TIMELINE_CLIP_DURATION, clip.duration || (clip.end - clip.start)));
            const newSourceIn = currentSourceIn + Math.max(0, requestedStart - clip.start) * speed;
            const newSourceOut = currentSourceOut - Math.max(0, clip.end - requestedEnd) * speed;
            if (!Number.isFinite(newSourceIn) || !Number.isFinite(newSourceOut) || newSourceOut - newSourceIn < MIN_TIMELINE_CLIP_DURATION - 1e-6) {
                rejectOperation(operation, 'Trim would create an invalid source range.', beforeSnapshot);
                continue;
            }
            const candidate = normalizeClipTiming({
                ...clip,
                start: requestedStart,
                end: requestedEnd,
                duration: requestedEnd - requestedStart,
                sourceIn: newSourceIn,
                sourceOut: newSourceOut,
            });

            if (!validSequenceTiming(candidate, MIN_TIMELINE_CLIP_DURATION)) {
                rejectOperation(operation, 'Trim produced invalid timing.', beforeSnapshot);
                continue;
            }
            if (overlapsAnyClip(candidate, clip.id)) {
                rejectOperation(operation, 'Trim would create an overlap on the same track.', beforeSnapshot);
                continue;
            }

            nextClips[clipIndex] = candidate;
            nextSelectedClipId = candidate.id;
            acceptOperation(operation, beforeSnapshot, createEditPlanClipSnapshot(candidate));
            continue;
        }

        if (operation.type === 'move_clip') {
            const media = mediaItems.find((item) => item.id === clip.mediaId) || null;
            const targetTrackId = operation.trackId || clip.trackId;
            const targetTrack = getTrackById(targetTrackId);
            if (!targetTrack || targetTrack.isLocked) {
                rejectOperation(operation, `Target track ${targetTrackId} is locked or unavailable.`, beforeSnapshot);
                continue;
            }
            if (media && getTrackTypeForMedia(media) !== targetTrack.type) {
                rejectOperation(operation, `Target track ${targetTrackId} is incompatible with ${media.type} media.`, beforeSnapshot);
                continue;
            }

            const sequenceDuration = Math.max(MIN_TIMELINE_CLIP_DURATION, clip.end - clip.start);
            const start = Math.max(0, operation.start);
            const candidate = normalizeClipTiming({
                ...clip,
                trackId: targetTrackId,
                start,
                end: start + sequenceDuration,
                duration: sequenceDuration,
            });

            if (!validSequenceTiming(candidate, MIN_TIMELINE_CLIP_DURATION)) {
                rejectOperation(operation, 'Move produced invalid timing.', beforeSnapshot);
                continue;
            }
            if (overlapsAnyClip(candidate, clip.id)) {
                rejectOperation(operation, 'Move would overlap another clip on the target track.', beforeSnapshot);
                continue;
            }

            nextClips[clipIndex] = candidate;
            nextSelectedClipId = candidate.id;
            acceptOperation(operation, beforeSnapshot, createEditPlanClipSnapshot(candidate));
            continue;
        }

        if (operation.type === 'delete_clip') {
            const cutDuration = Math.max(MIN_TIMELINE_CLIP_DURATION, clip.end - clip.start);
            if (operation.ripple) {
                const shiftedIds = new Set<string>();
                const candidateClips = nextClips
                    .filter((entry) => entry.id !== clip.id)
                    .map((entry) => {
                        if (entry.trackId !== clip.trackId || entry.start < clip.end) return entry;
                        shiftedIds.add(entry.id);
                        return { ...entry, start: entry.start - cutDuration, end: entry.end - cutDuration };
                    });
                // Reject the whole ripple if it would newly overlap an earlier, unshifted clip.
                const newOverlap = candidateClips.some((entry) => shiftedIds.has(entry.id) &&
                    (!validSequenceTiming(entry, MIN_TIMELINE_CLIP_DURATION) ||
                    candidateClips.some((other) => other.id !== entry.id && !shiftedIds.has(other.id) &&
                        other.trackId === entry.trackId && entry.start < other.end - 0.001 && entry.end > other.start + 0.001)));
                if (newOverlap) {
                    rejectOperation(operation, 'Ripple delete would create an overlap or invalid timing.', beforeSnapshot);
                    continue;
                }
                nextClips = candidateClips;
                for (const id of shiftedIds) changedClipIds.add(id);
            } else {
                nextClips = nextClips.filter((entry) => entry.id !== clip.id);
            }
            if (nextSelectedClipId === clip.id) {
                nextSelectedClipId = null;
            }
            acceptOperation(operation, beforeSnapshot, null);
            continue;
        }

        if (operation.type === 'set_transition') {
            const maxTransition = Math.min(2.5, (clip.end - clip.start) - 0.05);
            if (maxTransition < 0.1 - 1e-6) {
                rejectOperation(operation, 'Clip is too short for this transition.', beforeSnapshot);
                continue;
            }
            const duration = clampNumber(
                typeof operation.transitionDuration === 'number' ? operation.transitionDuration : (clip.transitionOut?.duration || 0.35),
                0.1,
                maxTransition,
            );
            const candidate = {
                ...clip,
                transitionOut: { type: operation.transitionType, duration },
            };
            nextClips[clipIndex] = candidate;
            nextSelectedClipId = clip.id;
            acceptOperation(operation, beforeSnapshot, createEditPlanClipSnapshot(candidate));
            continue;
        }

        if (operation.type === 'set_text_overlay') {
            const content = (operation.textContent || '').trim();
            if (!content) {
                rejectOperation(operation, 'Text overlay content is empty.', beforeSnapshot);
                continue;
            }
            const color = typeof operation.textColor === 'string' && /^#(?:[0-9a-f]{3}){1,2}$/i.test(operation.textColor.trim())
                ? operation.textColor.trim()
                : '#FFFFFF';
            const position = typeof operation.textPosition === 'string' && validTextPositions.has(operation.textPosition)
                ? operation.textPosition
                : 'center';
            const size = clampNumber(typeof operation.textSize === 'number' ? operation.textSize : (clip.textConfig?.size || 48), 18, 160);

            const candidate = {
                ...clip,
                textConfig: {
                    content,
                    font: clip.textConfig?.font || 'Arial',
                    size,
                    color,
                    position,
                },
            };
            nextClips[clipIndex] = candidate;
            nextSelectedClipId = clip.id;
            acceptOperation(operation, beforeSnapshot, createEditPlanClipSnapshot(candidate));
        }
    }

    // Only candidates involved in timing edits were normalized; unrelated clips stay untouched.
    const readyOperationIds = operationPreviews
        .filter((entry) => entry.status === 'ready')
        .map((entry) => entry.operationId);
    const rejectedOperationIds = operationPreviews
        .filter((entry) => entry.status === 'rejected')
        .map((entry) => entry.operationId);
    const touchedClipIds = [...changedClipIds];
    const totalDurationDelta = operationPreviews.reduce((sum, entry) => {
        if (entry.status !== 'ready') return sum;
        return sum + ((entry.after?.duration || 0) - (entry.before?.duration || 0));
    }, 0);

    return {
        appliedOperationIds,
        rejected,
        preview: {
            operationPreviews,
            readyOperationIds,
            rejectedOperationIds,
            totalDurationDelta,
            touchedClipIds,
        },
        nextClips,
        nextSelectedClipId,
    };
}
