import React, { useEffect, useRef, useState } from 'react';
import { analyzeReferenceVideo, suggestStudyDirection, type ReferenceVideoStudy } from '../services/referenceVideoStudy';

type Props = { direction?: string; onApply: (direction: string) => void };
const seconds = (value: number) => value.toLocaleString('vi-VN', { maximumFractionDigits: 1 }) + ' giây';

export default function ReferenceVideoStudyPanel({ direction, onApply }: Props) {
    const [result, setResult] = useState<ReferenceVideoStudy | null>(null);
    const [draft, setDraft] = useState(direction || '');
    const [busy, setBusy] = useState(false);
    const [progress, setProgress] = useState(0);
    const [error, setError] = useState('');
    const [authorized, setAuthorized] = useState(false);
    const active = useRef<AbortController | null>(null);
    useEffect(() => () => { const current = active.current; active.current = null; current?.abort(); }, []);
    const analyze = async (file: File) => {
        if (!authorized || active.current) return;
        const controller = new AbortController();
        active.current = controller;
        setBusy(true); setProgress(0); setError(''); setResult(null);
        try {
            const study = await analyzeReferenceVideo(file, controller.signal, (done, total) => {
                if (active.current === controller) setProgress(Math.round(done / total * 100));
            });
            if (active.current !== controller || controller.signal.aborted) return;
            setResult(study); setDraft(suggestStudyDirection(study));
        } catch (reason) {
            if (active.current === controller) setError(reason instanceof Error ? reason.message : String(reason));
        } finally {
            if (active.current === controller) { active.current = null; setBusy(false); }
        }
    };
    return (
        <details className="rounded-xl border border-gray-700 bg-gray-800/60 p-4 text-sm">
            <summary className="cursor-pointer font-bold text-white">Nghiên cứu video tham chiếu {direction?.trim() ? '· Đã áp dụng' : ''}</summary>
            <div className="mt-3 space-y-3">
                <p className="text-gray-300">Học kỹ thuật dựng, nhịp cắt và ánh sáng từ video có quyền sử dụng. Phân tích hình ảnh tại máy, không gửi file lên AI, không phát hoặc trích âm thanh.</p>
                <label className="flex items-start gap-2 text-gray-300">
                    <input type="checkbox" checked={authorized} disabled={busy} onChange={event => setAuthorized(event.target.checked)} />
                    Tôi có quyền sử dụng video tham chiếu để nghiên cứu.
                </label>
                <div className="flex flex-wrap items-center gap-2">
                    <input aria-label="Chọn video tham chiếu" type="file" accept=".mp4,.webm,.mov,video/mp4,video/webm,video/quicktime" disabled={!authorized || busy}
                        onChange={event => {
                            const file = event.currentTarget.files?.[0];
                            event.currentTarget.value = '';
                            if (file) void analyze(file);
                        }} className="max-w-full text-xs text-gray-300" />
                    {busy && <button type="button" className="app-button app-secondary" onClick={() => active.current?.abort()}>Hủy</button>}
                    {busy && <span role="status" className="text-gray-300">Đang phân tích {progress}%</span>}
                </div>
                {error && <p role="alert" className="text-red-300">{error}</p>}
                {result && <div className="space-y-2 rounded-lg border border-gray-600 p-3 text-gray-200">
                    <div className="grid grid-cols-2 gap-2 md:grid-cols-3">
                        <div>Thời lượng: <strong>{seconds(result.duration)}</strong></div>
                        <div>Độ phân giải: <strong>{result.width} × {result.height}</strong></div>
                        <div>Mốc cắt nghi vấn: <strong>{result.cuts.length}</strong></div>
                        <div>Đoạn trung bình ước tính: <strong>{seconds(result.meanSegment)}</strong></div>
                        <div>Độ sáng trung bình: <strong>{Math.round(result.brightness * 100)}%</strong></div>
                        <div>Biến đổi hình ngoài mốc cắt: <strong>{Math.round(result.visualChange * 100)}%</strong></div>
                    </div>
                    <div className="relative h-3 rounded bg-gray-600" aria-hidden="true">
                        {result.cuts.map((time, i) => <span key={i} className="absolute top-0 h-3 w-px bg-amber-300" style={{ left: (time / result.duration * 100) + '%' }} />)}
                    </div>
                    <p className="break-words text-xs">{result.cuts.length ? 'Mốc ước tính: ' + result.cuts.map(seconds).join(' · ') : 'Không phát hiện thay đổi mạnh tại các mẫu.'}</p>
                    <p className="text-xs text-gray-400">{result.samples} mẫu, khoảng cách {seconds(result.interval)}. Có thể bỏ sót cảnh ngắn hoặc nhầm chuyển động với cắt cảnh. Không tự nhận dạng góc máy, cốt truyện hay chuyển động camera.</p>
                </div>}
                <label className="block text-gray-300">
                    Định hướng cho dự án (có thể sửa, bổ sung kỹ thuật bố cục và camera quan sát được)
                    <textarea aria-label="Định hướng kỹ thuật tham chiếu" className="app-input mt-1 min-h-[96px] w-full p-2 text-sm" maxLength={2000}
                        value={draft} onChange={event => setDraft(event.target.value)} />
                </label>
                <div className="flex flex-wrap gap-2">
                    <button type="button" className="app-button app-primary" disabled={busy || !draft.trim() || draft.trim() === (direction || '').trim()}
                        onClick={() => onApply(draft.trim())}>Áp dụng cho dự án</button>
                    {direction?.trim() && <button type="button" className="app-button app-secondary" disabled={busy}
                        onClick={() => { onApply(''); setDraft(''); }}>Bỏ định hướng đã áp dụng</button>}
                </div>
                <p className="text-xs text-gray-400">Chỉ lưu định hướng kỹ thuật đã duyệt; không lưu video, khung hình hoặc mốc cắt. Áp dụng cho các yêu cầu tạo mới và câu lệnh bàn giao, không tự sửa cảnh đã có.</p>
            </div>
        </details>
    );
}
