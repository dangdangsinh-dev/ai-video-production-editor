import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
    AgentApplyBatchSummary,
    AgentReviewPassResult,
    EditPlan,
    EditPlanApplyResult,
    EditPlanOperation,
    EditPlanOperationPreview,
    EditPlanPreview,
    MediaItem,
    NeurocinematicsAnalysisResult,
    TimelineClip,
    TimelineTrack,
} from '../types';
import { generateEditPlan } from '../services/editorAgentService';
import { AiDraftEditor, useSessionAiDraft } from './AiDraftEditor';
import { agentTimelineRevision, agentPlanContext, agentPlanFreshness, selectAgentNonDelete, agentReadySelection, agentDeleteCount, type AgentPlanContext } from './agentPlanGuard';

interface EditorAgentPanelProps {
    mediaItems: MediaItem[];
    timelineClips: TimelineClip[];
    timelineTracks: TimelineTrack[];
    selectedClipId: string | null;
    playheadPosition: number;
    apiKeyReady: boolean;
    projectName?: string | null;
    draftScope?: string | null;
    storyContext?: string | null;
    analysisResult?: NeurocinematicsAnalysisResult | null;
    lastAppliedBatch?: AgentApplyBatchSummary | null;
    canUndoLastAppliedBatch: boolean;
    onPreviewPlan: (plan: EditPlan, selectedOperationIds?: string[]) => EditPlanPreview;
    onSelectClip: (clipId: string | null) => void;
    onApplyPlan: (plan: EditPlan, selectedOperationIds?: string[]) => EditPlanApplyResult;
    onUndoLastAppliedBatch: () => void;
    onRunReviewPass: (objective: string) => Promise<AgentReviewPassResult>;
}

const formatTime = (seconds: number | null | undefined) => {
    if (seconds === null || seconds === undefined || !Number.isFinite(seconds)) return '--:--.-';
    const totalTenths = Math.max(0, Math.round(seconds * 10));
    const mins = Math.floor(totalTenths / 600);
    const secs = Math.floor((totalTenths % 600) / 10);
    const tenths = totalTenths % 10;
    return `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}.${tenths}`;
};

const summarizeText = (value: string | undefined, fallback: string, maxLength = 84) => {
    const compact = (value || '').replace(/\s+/g, ' ').trim();
    if (!compact) return fallback;
    if (compact.length <= maxLength) return compact;
    return `${compact.slice(0, maxLength - 3).trimEnd()}...`;
};

const normalizeColor = (value: string | undefined) => {
    if (!value) return '#FFFFFF';
    return /^#(?:[0-9a-f]{3}){1,2}$/i.test(value.trim()) ? value.trim() : '#FFFFFF';
};

const describeOperation = (operation: EditPlanOperation, clipLabel: string) => {
    switch (operation.type) {
        case 'trim_clip':
            return `Trim ${clipLabel}${typeof operation.start === 'number' ? ` from ${formatTime(operation.start)}` : ''}${typeof operation.end === 'number' ? ` to ${formatTime(operation.end)}` : ''}`;
        case 'move_clip':
            return `Move ${clipLabel} to ${formatTime(operation.start)}${operation.trackId ? ` on ${operation.trackId}` : ''}`;
        case 'delete_clip':
            return `${operation.ripple ? 'Ripple delete' : 'Delete'} ${clipLabel}`;
        case 'set_transition':
            return `Add ${operation.transitionType} to ${clipLabel}${typeof operation.transitionDuration === 'number' ? ` (${operation.transitionDuration.toFixed(2)}s)` : ''}`;
        case 'set_text_overlay':
            return `Overlay "${summarizeText(operation.textContent, 'Text', 36)}" on ${clipLabel}`;
        default:
            return clipLabel;
    }
};

const describeClipSnapshot = (snapshot?: EditPlanOperationPreview['before'] | null) => {
    if (!snapshot) return 'Removed from timeline';
    const base = `${snapshot.trackLabel} ${formatTime(snapshot.start)}-${formatTime(snapshot.end)}`;
    const extras = [
        snapshot.transitionType || null,
        snapshot.textOverlay ? `Text: ${summarizeText(snapshot.textOverlay, '', 24)}` : null,
    ].filter(Boolean);
    return `${base}${extras.length > 0 ? ` · ${extras.join(' · ')}` : ''}`;
};

const EditorAgentPanel: React.FC<EditorAgentPanelProps> = ({
    mediaItems,
    timelineClips,
    timelineTracks,
    selectedClipId,
    playheadPosition,
    apiKeyReady,
    projectName,
    draftScope,
    storyContext,
    analysisResult,
    lastAppliedBatch,
    canUndoLastAppliedBatch,
    onPreviewPlan,
    onSelectClip,
    onApplyPlan,
    onUndoLastAppliedBatch,
    onRunReviewPass,
}) => {
    const [objective, setObjective] = useSessionAiDraft<string>(draftScope, 'agent-objective', 'Tighten pacing, reduce dead air, and improve continuity without changing the story.');
    const [plan, setPlan] = useState<EditPlan | null>(null);
    const [planContext, setPlanContext] = useState<AgentPlanContext | null>(null);
    const [appliedIds, setAppliedIds] = useState<string[]>([]);
    const actionInFlight = useRef(false);
    const mounted = useRef(true);
    useEffect(() => { mounted.current = true; return () => { mounted.current = false; }; }, []);
    const [selectedOperationIds, setSelectedOperationIds] = useState<string[]>([]);
    const [isGenerating, setIsGenerating] = useState(false);
    const [isApplying, setIsApplying] = useState(false);
    const [isReviewing, setIsReviewing] = useState(false);
    const [error, setError] = useState<string | null>(null);
    const [applyResult, setApplyResult] = useState<EditPlanApplyResult | null>(null);
    const [reviewResult, setReviewResult] = useState<AgentReviewPassResult | null>(null);

    const mediaById = useMemo(
        () => new Map(mediaItems.map((item) => [item.id, item])),
        [mediaItems],
    );

    const trackLabels = useMemo(() => {
        const labels = new Map<string, string>();
        timelineTracks.forEach((track) => {
            const siblings = timelineTracks.filter((entry) => entry.type === track.type);
            const index = siblings.findIndex((entry) => entry.id === track.id);
            const prefix = track.type === 'audio' ? 'A' : 'V';
            labels.set(track.id, `${prefix}${index >= 0 ? index + 1 : 1}`);
        });
        return labels;
    }, [timelineTracks]);

    const clipLabelById = useMemo(() => {
        const map = new Map<string, string>();
        timelineClips.forEach((clip) => {
            const media = mediaById.get(clip.mediaId);
            const trackLabel = trackLabels.get(clip.trackId) || clip.trackId;
            const label = `${trackLabel} ${formatTime(clip.start)}-${formatTime(clip.end)} · ${summarizeText(media?.prompt || media?.name, clip.id)}`;
            map.set(clip.id, label);
        });
        return map;
    }, [mediaById, timelineClips, trackLabels]);

    const timelineRevision = useMemo(() => agentTimelineRevision(timelineClips, timelineTracks), [timelineClips, timelineTracks]);
    const currentContext = agentPlanContext(objective, timelineRevision);
    const freshness = agentPlanFreshness(planContext, currentContext);
    const selectedCount = selectedOperationIds.length;
    const planPreview = useMemo(
        () => (plan ? onPreviewPlan(plan, selectedOperationIds) : null),
        [onPreviewPlan, plan, selectedOperationIds, timelineRevision],
    );
    const previewByOperationId = useMemo(
        () => new Map((planPreview?.operationPreviews || []).map((entry) => [entry.operationId, entry])),
        [planPreview],
    );
    const readyIds = agentReadySelection(plan?.operations ?? [], selectedOperationIds, planPreview?.readyOperationIds ?? [], appliedIds);
    const readyCount = readyIds.length;
    const deleteCount = agentDeleteCount(plan?.operations ?? [], readyIds);
    const rejectedCount = planPreview?.rejectedOperationIds.length || 0;

    useEffect(() => {
        return () => {
            if (reviewResult?.draftPreviewUrl?.startsWith('blob:')) {
                URL.revokeObjectURL(reviewResult.draftPreviewUrl);
            }
        };
    }, [reviewResult?.draftPreviewUrl]);

    const toggleOperation = (operationId: string) => {
        if (actionInFlight.current || appliedIds.includes(operationId)) return;
        setSelectedOperationIds((prev) =>
            prev.includes(operationId)
                ? prev.filter((id) => id !== operationId)
                : [...prev, operationId],
        );
    };

    const handleGenerate = async () => {
        if (actionInFlight.current) return;
        if (timelineClips.length === 0) {
            setError('Add clips to the timeline first.');
            return;
        }

        actionInFlight.current = true;
        const requestContext = currentContext;
        setIsGenerating(true);
        setError(null);
        setApplyResult(null);
        setReviewResult(null);

        try {
            const nextPlan = await generateEditPlan({
                objective,
                mediaItems,
                timelineClips,
                timelineTracks,
                selectedClipId,
                projectName,
                storyContext,
                analysisResult,
                playheadPosition,
            });
            if (!mounted.current) return;
            setPlan(nextPlan);
            setPlanContext(requestContext);
            setAppliedIds([]);
            setSelectedOperationIds(selectAgentNonDelete(nextPlan.operations));
        } catch (err: any) {
            if (mounted.current) setError(err instanceof Error ? err.message : String(err));
        } finally {
            actionInFlight.current = false;
            if (mounted.current) setIsGenerating(false);
        }
    };

    const handleApply = () => {
        if (actionInFlight.current || !plan || freshness !== 'ready' || readyCount === 0) return;
        if (deleteCount && !window.confirm(`Áp dụng ${deleteCount} đề xuất xóa clip khỏi timeline? Một số thao tác có thể dịch chuyển các clip phía sau.`)) return;

        actionInFlight.current = true;
        setIsApplying(true);
        setError(null);
        try {
            const result = onApplyPlan(plan, readyIds);
            setApplyResult(result);
            if (result.appliedOperationIds.length > 0) {
                setAppliedIds((prev) => [...new Set([...prev, ...result.appliedOperationIds])]);
                setSelectedOperationIds((prev) => prev.filter((id) => !result.appliedOperationIds.includes(id)));
            }
        } catch (err: any) {
            setError(err instanceof Error ? err.message : String(err));
        } finally {
            actionInFlight.current = false;
            setIsApplying(false);
        }
    };

    const handleReviewPass = async () => {
        if (actionInFlight.current) return;
        actionInFlight.current = true;
        const requestContext = currentContext;
        setIsReviewing(true);
        setError(null);
        setApplyResult(null);
        try {
            const result = await onRunReviewPass(objective);
            if (!mounted.current) {
                if (result.draftPreviewUrl?.startsWith('blob:')) URL.revokeObjectURL(result.draftPreviewUrl);
                return;
            }
            setReviewResult(result);
            setPlan(result.plan);
            setPlanContext(requestContext);
            setAppliedIds([]);
            setSelectedOperationIds(selectAgentNonDelete(result.plan.operations));
        } catch (err: any) {
            if (mounted.current) setError(err instanceof Error ? err.message : String(err));
        } finally {
            actionInFlight.current = false;
            if (mounted.current) setIsReviewing(false);
        }
    };

    const busy = isGenerating || isReviewing || isApplying;
    const scoreClass = (score: number) => (score >= 8 ? 'pk-score--good' : score >= 5 ? 'pk-score--mid' : 'pk-score--low');

    return (
        <div className="fx-browser">
            <div className="fx-browser__header">
                <h3 className="fx-browser__title">Edit Agent</h3>
                <span className={`pk-chip ${(plan ? plan.source === 'ai' : apiKeyReady) ? 'pk-chip--ok' : 'pk-chip--warn'}`} title={plan?.source === 'heuristic' ? 'Kế hoạch cục bộ — hãy xem cảnh báo trước khi áp dụng' : apiKeyReady ? 'Plans are written by the AI model' : 'No API key — plans use built-in heuristics'}>
                    {plan?.source === 'heuristic' ? 'Kế hoạch cục bộ' : plan?.source === 'ai' || apiKeyReady ? 'AI plan' : 'Heuristic plan'}
                </span>
            </div>

            <div className="fx-browser__scroll">
                <div className="pk-stack">
                    <AiDraftEditor label="Mục tiêu chỉnh sửa" value={objective} onChange={setObjective} rows={3}
                        placeholder="Bạn muốn AI chỉnh sửa điều gì? Ví dụ: bỏ khoảng lặng, cải thiện nhịp phim…"
                        automationId="editor-agent.objective" enableAgentTemplates />

                    <div className="pk-actions">
                        <button type="button" className="edit-text-btn edit-text-btn--primary grow" onClick={handleGenerate} disabled={busy || timelineClips.length === 0}>
                            {isGenerating ? 'Planning…' : plan ? 'Plan again' : 'Generate plan'}
                        </button>
                        <button type="button" className="edit-text-btn edit-text-btn--outline" onClick={handleReviewPass} disabled={busy || !apiKeyReady} title={apiKeyReady ? 'Render a draft and let the agent review it' : 'Needs an API key'}>
                            {isReviewing ? 'Reviewing…' : 'Review draft'}
                        </button>
                    </div>

                    <div className="pk-chips">
                        <span className="pk-chip"><strong>{timelineClips.length}</strong> clips</span>
                        <span className="pk-chip"><strong>{timelineTracks.length}</strong> tracks</span>
                        <span className="pk-chip pk-mono">{formatTime(playheadPosition)}</span>
                        {selectedClipId && <span className="pk-chip pk-chip--accent">1 selected</span>}
                    </div>

                    {timelineClips.length === 0 && !plan && (
                        <div className="pk-empty">
                            <strong>Nothing to plan yet</strong>
                            <span>Add clips to the timeline and the agent will propose trims, moves, transitions and text.</span>
                        </div>
                    )}

                    {error && <div className="pk-alert pk-alert--danger">{error}</div>}

                    {applyResult && (
                        <div className="pk-alert pk-alert--ok">
                            Applied {applyResult.appliedOperationIds.length} change{applyResult.appliedOperationIds.length === 1 ? '' : 's'} as one undo step.
                            {applyResult.rejected.length > 0 && (
                                <div className="pk-hint" style={{ marginTop: '0.25rem' }}>Skipped: {applyResult.rejected.map((entry) => entry.message).join(' · ')}</div>
                            )}
                        </div>
                    )}

                    {lastAppliedBatch && (
                        <div className="pk-card">
                            <div className="pk-card__head">
                                <div style={{ minWidth: 0 }}>
                                    <div className="pk-card__title">Last agent batch</div>
                                    <div className="pk-hint">{lastAppliedBatch.label} · {lastAppliedBatch.operationCount} ops</div>
                                </div>
                                <button type="button" className="edit-text-btn edit-text-btn--outline" onClick={onUndoLastAppliedBatch} disabled={!canUndoLastAppliedBatch} title={canUndoLastAppliedBatch ? 'Revert everything from that batch' : 'The timeline has changed since; undo is no longer safe'}>
                                    Undo
                                </button>
                            </div>
                        </div>
                    )}

                    {reviewResult && (
                        <div className="pk-card pk-card--accent">
                            <div className="pk-card__head">
                                <div className="pk-card__title">{reviewResult.usedRenderedDraft ? 'Draft review' : 'Timeline review'}</div>
                                {reviewResult.reviewFeedback && <span className={`pk-score ${scoreClass(reviewResult.reviewFeedback.overallScore)}`}>{reviewResult.reviewFeedback.overallScore}/10</span>}
                            </div>
                            {reviewResult.reviewFeedback?.summary && <p className="pk-body">{reviewResult.reviewFeedback.summary}</p>}
                            {reviewResult.reviewFeedback?.weaknesses?.length ? (
                                <p className="pk-hint">Weak spots: {reviewResult.reviewFeedback.weaknesses.slice(0, 3).join(' · ')}</p>
                            ) : null}
                            {reviewResult.note && <p className="pk-hint">{reviewResult.note}</p>}
                            {reviewResult.draftPreviewUrl && <video src={reviewResult.draftPreviewUrl} controls className="w-full rounded-lg bg-black" />}
                        </div>
                    )}

                    {plan && (
                        <>
                            {freshness === 'objective-changed' && <div className="pk-alert pk-alert--danger">Mục tiêu đã thay đổi. Hãy lập kế hoạch mới trước khi áp dụng.</div>}
                            {freshness === 'timeline-changed' && <div className="pk-alert">
                                Timeline đã thay đổi kể từ khi lập kế hoạch. Kiểm tra lại các đề xuất trên timeline hiện tại hoặc lập kế hoạch mới.
                                <div style={{ marginTop: '0.4rem' }}>
                                    <button type="button" className="edit-text-btn edit-text-btn--outline" disabled={busy}
                                        onClick={() => { if (!actionInFlight.current && freshness === 'timeline-changed') setPlanContext(currentContext); }}>
                                        Xác nhận đã kiểm tra lại
                                    </button>
                                </div>
                            </div>}
                            <div className="pk-card">
                                <div className="pk-card__head">
                                    <div className="pk-card__title">Plan</div>
                                    <span className="pk-chip">{plan.source}</span>
                                </div>
                                <p className="pk-body">{plan.summary}</p>
                                {plan.risks && plan.risks.length > 0 && <p className="pk-hint" style={{ color: 'var(--app-warm)' }}>{plan.risks.join(' ')}</p>}
                                {planPreview && (
                                    <div className="pk-chips">
                                        <span className="pk-chip pk-chip--ok"><strong>{readyCount}</strong> ready</span>
                                        {rejectedCount > 0 && <span className="pk-chip pk-chip--warn"><strong>{rejectedCount}</strong> blocked</span>}
                                        <span className="pk-chip"><strong>{planPreview.touchedClipIds.length}</strong> clips touched</span>
                                        <span className="pk-chip pk-mono">{planPreview.totalDurationDelta >= 0 ? '+' : ''}{planPreview.totalDurationDelta.toFixed(2)}s</span>
                                    </div>
                                )}
                            </div>

                            {plan.findings.length > 0 && (
                                <section className="fx-section">
                                    <header className="fx-section__title">Findings · {plan.findings.length}</header>
                                    <div className="pk-list">
                                        {plan.findings.map((finding) => (
                                            <div key={finding.id} className="pk-row">
                                                <div className="pk-row__body">
                                                    <div className="pk-row__title">{finding.title}</div>
                                                    <div className="pk-row__meta">{finding.detail}</div>
                                                    {finding.clipIds && finding.clipIds.length > 0 && (
                                                        <div className="pk-chips" style={{ marginTop: '0.2rem' }}>
                                                            {finding.clipIds.map((clipId) => (
                                                                <button key={clipId} type="button" className="pk-chip pk-chip--accent" onClick={() => onSelectClip(clipId)} title="Select this clip">
                                                                    {summarizeText(clipLabelById.get(clipId) || clipId, clipId, 28)}
                                                                </button>
                                                            ))}
                                                        </div>
                                                    )}
                                                </div>
                                                <span className={`pk-chip ${finding.severity === 'warning' ? 'pk-chip--warn' : finding.severity === 'opportunity' ? 'pk-chip--ok' : ''}`}>{finding.severity}</span>
                                            </div>
                                        ))}
                                    </div>
                                </section>
                            )}

                            <section className="fx-section">
                                <header className="fx-section__title" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                                    <span>Changes · {plan.operations.length}</span>
                                    <span style={{ display: 'flex', gap: '0.35rem', textTransform: 'none', letterSpacing: 0 }}>
                                        <button type="button" className="edit-text-btn" disabled={busy} onClick={() => setSelectedOperationIds(selectAgentNonDelete(plan.operations, appliedIds))}>Chọn không xóa</button>
                                        <button type="button" className="edit-text-btn" disabled={busy} onClick={() => setSelectedOperationIds([])}>Bỏ chọn</button>
                                    </span>
                                </header>
                                {plan.operations.length === 0 ? (
                                    <div className="pk-card pk-card--quiet"><p className="pk-hint">No concrete timeline changes were proposed for this snapshot.</p></div>
                                ) : (
                                    <div className="pk-list">
                                        {plan.operations.map((operation) => {
                                            const applied = appliedIds.includes(operation.id);
                                            const checked = !applied && selectedOperationIds.includes(operation.id);
                                            const clipLabel = clipLabelById.get(operation.clipId) || operation.clipId;
                                            const preview = previewByOperationId.get(operation.id);
                                            const blocked = preview && preview.status !== 'ready';
                                            return (
                                                <label key={operation.id} className={`pk-row pk-row--clickable ${checked ? 'pk-row--selected' : ''}`}>
                                                    <input type="checkbox" checked={checked} disabled={busy || applied} onChange={() => toggleOperation(operation.id)} aria-label={describeOperation(operation, clipLabel)} />
                                                    <div className="pk-row__body">
                                                        <div className="pk-row__title">{describeOperation(operation, summarizeText(clipLabel, operation.clipId, 40))}</div>
                                                        <div className="pk-row__meta pk-row__meta--clamp">{operation.reason}</div>
                                                        {applied && <span className="pk-chip pk-chip--ok">Đã áp dụng</span>}
                                                        {operation.type === 'delete_clip' && !applied && <span className="pk-chip pk-chip--warn">Xóa clip{operation.ripple ? ' · dịch chuyển clip sau' : ''}</span>}
                                                        {operation.type === 'set_text_overlay' && (
                                                            <div className="pk-row__meta">{operation.textPosition || 'center'} · {operation.textSize || 48}px · {normalizeColor(operation.textColor)}</div>
                                                        )}
                                                        {preview && (
                                                            <details className="pk-details" onClick={(event) => event.stopPropagation()}>
                                                                <summary style={{ padding: '0.3rem 0.5rem' }}>{blocked ? <span style={{ color: 'var(--app-warm)' }}>{preview.title}</span> : 'Before / after'}</summary>
                                                                <div className="pk-details__body" style={{ padding: '0.4rem 0.5rem 0.5rem' }}>
                                                                    <p className="pk-hint">{preview.message}</p>
                                                                    <p className="pk-hint pk-mono">Before · {describeClipSnapshot(preview.before)}</p>
                                                                    <p className="pk-hint pk-mono">After · {describeClipSnapshot(preview.after)}</p>
                                                                </div>
                                                            </details>
                                                        )}
                                                    </div>
                                                    <div className="pk-row__aside">
                                                        <span className="pk-score" title="Confidence">{Math.round(operation.confidence * 100)}%</span>
                                                        <button type="button" className="edit-text-btn" onClick={(event) => { event.preventDefault(); event.stopPropagation(); onSelectClip(operation.clipId); }} title="Select the affected clip">Show</button>
                                                    </div>
                                                </label>
                                            );
                                        })}
                                    </div>
                                )}
                            </section>
                        </>
                    )}
                </div>
            </div>

            <footer className="fx-browser__footer fx-browser__footer--bar">
                {plan ? (
                    <>
                        <span>{selectedCount} đã chọn · {readyCount} sẵn sàng{deleteCount ? ` · ${deleteCount} xóa clip` : ''}</span>
                        <button type="button" className="edit-text-btn edit-text-btn--primary" onClick={handleApply} disabled={busy || freshness !== 'ready' || readyCount === 0}>
                            {isApplying ? 'Đang áp dụng…' : `Áp dụng ${readyCount}`}
                        </button>
                    </>
                ) : (
                    <span>Every applied plan is one undo step — nothing changes until you press Apply.</span>
                )}
            </footer>
        </div>
    );
};

export default EditorAgentPanel;
