import React, { useEffect, useRef, useState } from 'react';
import type { MediaItem } from '../types';
import { productionReadiness, productionShotSignature, inspectProductionVideos, type ProductionShot } from '../services/autoProduction';
import { readClipMetadata } from '../services/externalFilming';
import { chooseRoughCutAspectRatio } from '../services/roughCutTimeline';

type Props = {
    projectName?: string | null;
    scriptReady: boolean;
    referenceReady: boolean;
    shots: ProductionShot[];
    timelineCount: number;
    canAssemble: boolean;
    onReference: () => void;
    onGo: (phase: 'script' | 'storyboard' | 'filming' | 'edit') => void;
    onAssemble: (media: MediaItem[], ratio: string) => void;
    onClose: () => void;
};
export default function AutoProductionDialog(props: Props) {
    const { shots, timelineCount, canAssemble, scriptReady, referenceReady } = props;
    const readiness = productionReadiness(shots, timelineCount);
    const latest = useRef(props); latest.current = props;
    const dialog = useRef<HTMLDialogElement>(null);
    const active = useRef<object | null>(null);
    const [busy, setBusy] = useState(false);
    const [progress, setProgress] = useState(0);
    const [status, setStatus] = useState('');
    const [ratio, setRatio] = useState('16:9');
    useEffect(() => {
        if (dialog.current && !dialog.current.open) dialog.current.showModal();
        return () => { active.current = null; };
    }, []);
    const stop = () => { active.current = null; setBusy(false); setStatus('Đã dừng. Không thay đổi Timeline.'); };
    const close = () => { active.current = null; dialog.current?.close(); props.onClose(); };
    const run = async () => {
        if (active.current || readiness.state !== 'ready' || !canAssemble) return;
        const token = {}; active.current = token; setBusy(true); setStatus(''); setProgress(0);
        const signature = productionShotSignature(shots);
        const valid = () => active.current === token && latest.current.canAssemble &&
            latest.current.timelineCount === 0 && productionShotSignature(latest.current.shots) === signature;
        try {
            const results = await inspectProductionVideos(shots, readClipMetadata, valid, done => setProgress(done));
            if (!valid()) throw new Error('Dữ liệu đã thay đổi. Hãy kiểm tra lại.');
            const media: MediaItem[] = results.map(({ shot, metadata }) => ({
                id: 'auto-video-shot-' + shot.shot + '-' + Date.now(),
                name: 'Cảnh ' + shot.shot + ': ' + (shot.description || '').slice(0,40),
                type: 'video', source: 'generated', url: shot.videoUrl!, duration: metadata.duration,
            }));
            latest.current.onAssemble(media, chooseRoughCutAspectRatio(results.map(r => r.metadata), ratio));
            close();
        } catch (error) {
            if (active.current === token) setStatus(error instanceof Error ? error.message : String(error));
        } finally { if (active.current === token) { active.current = null; setBusy(false); } }
    };
    return <dialog ref={dialog} className="reference-study-dialog" aria-labelledby="auto-production-title" onCancel={event => {event.preventDefault(); close();}}>
        <header className="reference-study-dialog__head">
            <div><h2 id="auto-production-title">Sản xuất tự động</h2><p>{props.projectName || 'Dự án chưa đặt tên'}</p></div>
            <button type="button" className="app-button app-secondary" onClick={close}>Đóng</button>
        </header>
        <div className="reference-study-dialog__body space-y-3">
            <p>Chế độ miễn phí ưu tiên: kiểm tra dữ liệu và dựng phim từ video đã có, không gọi API tạo video hoặc thay thế Timeline hiện tại.</p>
            <div className="space-y-2">
                <div className="flex items-center justify-between gap-2"><span>Video mẫu / định hướng kỹ thuật: {referenceReady ? 'Đã áp dụng' : 'Tùy chọn'}</span><button type="button" className="app-button app-secondary" disabled={busy} onClick={props.onReference}>Học từ video mẫu</button></div>
                <div className="flex items-center justify-between gap-2"><span>Kịch bản: {scriptReady ? 'Đã có' : 'Chưa có'}</span><button type="button" className="app-button app-secondary" disabled={busy} onClick={() => props.onGo('script')}>Kịch bản</button></div>
                <div className="flex items-center justify-between gap-2"><span>Storyboard: {readiness.total} cảnh · {readiness.frameCount} có khung hình</span><button type="button" className="app-button app-secondary" disabled={busy} onClick={() => props.onGo('storyboard')}>Storyboard</button></div>
                <div className="flex items-center justify-between gap-2"><span>Video: {readiness.videoCount}/{readiness.total} · Flow, Muse, AI khác</span><button type="button" className="app-button app-secondary" disabled={busy} onClick={() => props.onGo('filming')}>Quay phim / nhập video</button></div>
                <div className="flex items-center justify-between gap-2"><span>Timeline: {timelineCount} clip</span><button type="button" className="app-button app-secondary" disabled={busy || !canAssemble} onClick={() => props.onGo('edit')}>Biên tập / âm thanh / phụ đề</button></div>
            </div>
            {readiness.state === 'needs-storyboard' && <p role="status">Cần tạo danh sách cảnh trước khi dựng tự động.</p>}
            {readiness.state === 'needs-video' && <p role="status">Đang chờ video các cảnh: {readiness.missing.join(', ')}. Nhập video từ công cụ miễn phí rồi quay lại tiếp tục.</p>}
            {readiness.state === 'invalid-shots' && <p role="alert">Danh sách cảnh bị trùng số. Kiểm tra storyboard trước.</p>}
            {readiness.state === 'existing-timeline' && <p role="status">Timeline đã có dữ liệu. Bảo toàn bản dựng hiện tại; không tự ghi đè.</p>}
            {readiness.state === 'ready' && <p role="status">Đủ video để kiểm tra và dựng bản nháp.</p>}
            <label className="block">Tỷ lệ khi video có kích thước hỗn hợp
                <select className="app-input ml-2" value={ratio} disabled={busy} onChange={event => setRatio(event.target.value)}><option>16:9</option><option>9:16</option><option>1:1</option><option>4:3</option><option>3:4</option></select>
            </label>
            <button type="button" className="app-button app-primary" disabled={busy || !canAssemble || readiness.state !== 'ready'} onClick={() => void run()}>Bắt đầu dựng tự động</button>
            {busy && <><progress className="w-full" value={progress} max={Math.max(1,readiness.total)} /><p role="status">Đã kiểm tra {progress}/{readiness.total} video</p><button type="button" className="app-button app-secondary" onClick={stop}>Dừng</button></>}
            {status && <p role="status">{status}</p>}
            <p className="text-xs">Tạo kịch bản, sinh ảnh/video, lồng tiếng và xuất phim vẫn sử dụng các công cụ hiện có; chưa chạy tự động xuyên suốt.</p>
        </div>
    </dialog>;
}
