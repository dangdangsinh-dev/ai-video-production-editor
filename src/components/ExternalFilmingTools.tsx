import React, { useState } from 'react';
import { EXTERNAL_VIDEO_TOOLS, externalVideoTool } from '../services/externalVideoTools';
import { ProductionCostControls, useProductionCostControls, confirmExternalCost } from './ProductionCostControls';
import { assessProductionCost } from '../services/productionCostPolicy';
import { MUSE_RATIOS, type MuseRatio } from '../services/museVideoService';

type Props = {
    shotLabel: string; ratio: string; hasFrame: boolean; busy: boolean; apiEnabled: boolean;
    onCopy: () => void; onDownloadFrame: () => void;
    packBusy: boolean; batchBusy: boolean; pendingCount: number;
    onPackShot: () => void; onPackRemaining: () => void; onImportBatch: () => void;
    onRenderMuse: (key: string, duration: number, ratio: MuseRatio) => void;
};

export default function ExternalFilmingTools({ shotLabel, ratio, hasFrame, busy, apiEnabled, onCopy, onDownloadFrame, onRenderMuse, packBusy, batchBusy, pendingCount, onPackShot, onPackRemaining, onImportBatch }: Props) {
    const [selected, setSelected] = useState('flow');
    const cost = useProductionCostControls();
    const allowPaid = cost.kind === 'paid';
    const costDecision = assessProductionCost(cost.mode, cost.kind, cost.budget, cost.estimate, 1);
    const [key, setKey] = useState('');
    const [seconds, setSeconds] = useState(5);
    const [approved, setApproved] = useState(false);
    const current = externalVideoTool(selected);
    const isApi = selected === 'muse-api';
    const ratioSupported = MUSE_RATIOS.some(value => value === ratio);
    const canSubmit = costDecision.allowed && apiEnabled && allowPaid && !busy && approved && !!key.trim() && hasFrame && ratioSupported && Number.isInteger(seconds) && seconds >= 4 && seconds <= 30;
    React.useEffect(() => {
        setApproved(false); setKey('');
        if (!allowPaid && isApi) setSelected('flow');
    }, [cost.mode, cost.kind]);
    React.useEffect(() => { setApproved(false); }, [cost.budget, cost.estimate, shotLabel, ratio]);
    React.useEffect(() => { cost.setEstimate(''); }, [shotLabel, ratio]);
    return (
        <details className="w-full rounded-lg border border-gray-700 p-2 space-y-2">
            <summary className="cursor-pointer text-xs font-bold">Công cụ AI ngoài · Cảnh {shotLabel} (Muse, Flow và các công cụ khác)</summary>
            <div className="flex flex-wrap items-center gap-2">
                <label className="text-xs font-bold" htmlFor="external-filming-tool">Công cụ AI ngoài · Cảnh {shotLabel}</label>
                <select id="external-filming-tool" className="app-input" value={selected} disabled={busy} onChange={(event) => {
                    setSelected(event.target.value); setKey(''); setApproved(false); cost.setEstimate('');
                }}>
                    {EXTERNAL_VIDEO_TOOLS.map(tool => <option key={tool.id} value={tool.id}>{tool.label} — Web</option>)}
                    {apiEnabled && allowPaid && <option value="muse-api">Muse Video 2 — API (có thể tính phí)</option>}
                </select>
                {current && <a className="app-button app-secondary" href={current.url} target="_blank" rel="noopener noreferrer" aria-disabled={busy || !costDecision.allowed} onClick={e=>{if(busy || !confirmExternalCost(cost,1))e.preventDefault();}}>Mở {current.label} để tạo</a>}
                {current && allowPaid && <a className="app-button app-secondary" href={current.url} target="_blank" rel="noopener noreferrer">Xem báo giá {current.label}</a>}
                <button type="button" className="app-button app-secondary" onClick={onCopy}>Sao chép prompt</button>
                <button type="button" className="app-button app-secondary" disabled={!hasFrame} onClick={onDownloadFrame}>Tải ảnh storyboard</button>
            </div>
            <div className="flex flex-wrap items-center gap-2">
                <button type="button" className="app-button app-secondary" disabled={packBusy || batchBusy || busy} onClick={onPackShot}>Xuất ZIP cảnh này</button>
                <button type="button" className="app-button app-secondary" disabled={packBusy || batchBusy || busy || pendingCount === 0} onClick={onPackRemaining}>Xuất ZIP {pendingCount} cảnh chưa có video</button>
                <button type="button" className="app-button app-secondary" disabled={batchBusy || packBusy || busy} onClick={onImportBatch}>Nhập nhiều video</button>
                <span className="text-xs text-gray-400">Tên tệp: shot-001.mp4 / shot-001.webm</span>
            </div>
            <ProductionCostControls cost={cost} busy={busy} jobs={1}/>
            {!isApi && <p className="text-xs text-gray-400">Mở công cụ, dán prompt và tải ảnh tham chiếu lên bằng tài khoản của bạn. Sau đó tải MP4/WebM về và bấm Nhập video cảnh. Các dịch vụ có thể giới hạn lượt sử dụng hoặc tính phí.</p>}
            {isApi && <div className="space-y-2">
                <p className="text-xs text-gray-400">API riêng của Meta, không dùng khóa Gemini. Chỉ gửi prompt và ảnh storyboard của cảnh đang chọn tới Meta khi bạn bấm tạo. Meta có thể lưu dữ liệu và tính phí. Khóa không lưu trong dự án hoặc cài đặt.</p>
                <div className="flex flex-wrap gap-2 items-center">
                    <label className="text-xs" htmlFor="muse-session-key">Khóa Meta Model API</label>
                    <input id="muse-session-key" className="app-input" type="password" autoComplete="off" spellCheck={false} disabled={busy} value={key} onChange={event => { setKey(event.target.value); setApproved(false); }} />
                    <label className="text-xs" htmlFor="muse-seconds">Giây (4–30)</label>
                    <input id="muse-seconds" className="app-input w-20" type="number" min={4} max={30} step={1} value={seconds} disabled={busy} onChange={event => { setSeconds(Number(event.target.value)); setApproved(false); cost.setEstimate(''); }} />
                    <span className="text-xs">720p · {ratio}</span>
                    <a className="app-button app-secondary" href="https://dev.meta.ai/docs/muse-video" target="_blank" rel="noopener noreferrer">Tài liệu API</a>
                </div>
                {!hasFrame && <p className="text-xs text-amber-400">Cần ảnh storyboard trước khi gọi API.</p>}
                {!ratioSupported && <p className="text-xs text-amber-400">Muse không hỗ trợ tỷ lệ hiện tại. Chọn 9:16, 16:9, 4:3, 3:4, 1:1 hoặc 21:9.</p>}
                <label className="flex items-center gap-2 text-xs">
                    <input type="checkbox" checked={approved} disabled={busy} onChange={event => setApproved(event.target.checked)} />
                    Tôi đồng ý gửi ảnh/prompt cảnh {shotLabel} tới Meta và chấp nhận chi phí theo tài khoản.
                </label>
                <button type="button" className="app-button app-primary" disabled={!canSubmit} onClick={() => {
                    if (!canSubmit || !confirmExternalCost(cost,1)) return;
                    const token = key.trim();
                    setKey(''); setApproved(false);
                    onRenderMuse(token, seconds, ratio as MuseRatio);
                }}>Tạo một video Muse (có thể tính phí)</button>
            </div>}
        </details>
    );
}


/** Visible in the filming toolbar even when provider controls are collapsed. */
export function BatchVideoDropButton({ busy, completed, total, onBrowse, onFiles }: {
    busy: boolean; completed: number; total: number;
    onBrowse: () => void; onFiles: (files: File[]) => void;
}) {
    const [dragging, setDragging] = useState(false);
    const unavailable = busy || total === 0;
    const hint = 'Kéo thả hoặc chọn nhiều MP4/WebM: shot-001.mp4, shot-002.mp4… Tự ghép theo số cảnh; bỏ qua cảnh đã có video.';
    return (
        <button type="button" className="app-button app-secondary"
            style={{ borderStyle: 'dashed', ...(dragging && !unavailable ? { outline: '2px solid #0ea5e9', outlineOffset: 2 } : {}) }}
            title={hint} aria-label={hint} aria-disabled={unavailable}
            onClick={() => { if (!unavailable) onBrowse(); }}
            onDragOver={event => {
                if (!Array.from(event.dataTransfer.types).includes('Files')) return;
                event.preventDefault();
                event.stopPropagation();
                event.dataTransfer.dropEffect = unavailable ? 'none' : 'copy';
                setDragging(!unavailable);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={event => {
                event.preventDefault();
                event.stopPropagation();
                setDragging(false);
                if (unavailable) return;
                const files = Array.from(event.dataTransfer.files);
                if (files.length) onFiles(files);
            }}>
            {busy ? 'Đang nhập video…' : dragging && !unavailable ? 'Thả video tại đây' : 'Nhập / kéo thả video'} · {completed}/{total}
        </button>
    );
}
