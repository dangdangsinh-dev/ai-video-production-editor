import React, { useEffect, useRef, useState } from 'react';
import ReferenceStudyAiPanel from './ReferenceStudyAiPanel';
import { analyzeReferenceVideo, suggestStudyDirection, buildReferenceAnalysisPrompt, referenceStudyLink, type ReferenceVideoStudy } from '../services/referenceVideoStudy';

type Props = { direction?: string; onApply: (direction: string) => void; initiallyOpen?: boolean };
const percent = (value: number | null) => value === null ? 'Không đủ mẫu' : Math.round(value * 100) + '%';
const biasLabel = (value: number) => value > .10 ? 'Nghiêng đỏ/ấm' : value < -.10 ? 'Nghiêng xanh/lạnh' : 'Cân bằng đỏ–xanh';
const seconds = (value: number) => value.toLocaleString('vi-VN', { maximumFractionDigits: 1 }) + ' giây';

export default function ReferenceVideoStudyPanel({ direction, onApply, initiallyOpen = false }: Props) {
    const [link, setLink] = useState('');
    const [projectIdea, setProjectIdea] = useState('');
    const [result, setResult] = useState<ReferenceVideoStudy | null>(null);
    const [studyFile, setStudyFile] = useState<File | null>(null);
    const [draft, setDraft] = useState(direction || '');
    const [busy, setBusy] = useState(false);
    const [progress, setProgress] = useState(0);
    const [error, setError] = useState('');
    const [copyStatus, setCopyStatus] = useState('');
    const [authorized, setAuthorized] = useState(false);
    const validLink = referenceStudyLink(link);
    const analysisPrompt = buildReferenceAnalysisPrompt(result || undefined, {
        link: authorized ? validLink || undefined : undefined,
        projectIdea,
    });
    const active = useRef<AbortController | null>(null);
    useEffect(() => () => { const current = active.current; active.current = null; current?.abort(); }, []);
    const analyze = async (file: File) => {
        if (!authorized || active.current) return;
        const controller = new AbortController();
        active.current = controller;
        setBusy(true); setProgress(0); setError(''); setResult(null); setStudyFile(null);
        try {
            const study = await analyzeReferenceVideo(file, controller.signal, (done, total) => {
                if (active.current === controller) setProgress(Math.round(done / total * 100));
            });
            if (active.current !== controller || controller.signal.aborted) return;
            setResult(study); setStudyFile(file); setDraft(suggestStudyDirection(study));
        } catch (reason) {
            if (active.current === controller) setError(reason instanceof Error ? reason.message : String(reason));
        } finally {
            if (active.current === controller) { active.current = null; setBusy(false); }
        }
    };
    return (
        <details open={initiallyOpen || undefined} className="rounded-xl border border-gray-700 bg-gray-800/60 p-4 text-sm">
            <summary className="cursor-pointer font-bold text-white">Học kịch bản và cách quay từ video mẫu {direction?.trim() ? '· Đã áp dụng' : ''}</summary>
            <div className="mt-3 space-y-3">
                <p className="text-gray-300">Học kỹ thuật dựng, nhịp cắt và ánh sáng từ video có quyền sử dụng. Phân tích hình ảnh tại máy, không gửi file lên AI, không phát hoặc trích âm thanh. Có thể kết hợp nhận xét từ AI bên ngoài bằng câu lệnh chuẩn bị sẵn.</p>
                <label className="flex items-start gap-2 text-gray-300">
                    <input type="checkbox" checked={authorized} disabled={busy} onChange={event => { setAuthorized(event.target.checked); if (!event.target.checked) { setStudyFile(null); setResult(null); } }} />
                    Tôi có quyền sử dụng video tham chiếu để nghiên cứu.
                </label>
                <div className="space-y-2 rounded-lg border border-gray-600 p-3">
                    <label className="block font-semibold">Link video mẫu
                        <input type="url" aria-label="Link video mẫu" value={link} maxLength={2048} disabled={busy}
                            onChange={event => { setLink(event.target.value); setCopyStatus(''); }}
                            placeholder="https://..." className="app-input mt-1 w-full" />
                    </label>
                    {link.trim() && !validLink && <p role="alert" className="text-xs">Nhập liên kết HTTP hoặc HTTPS hợp lệ, không chứa thông tin đăng nhập.</p>}
                    {authorized && validLink && <a className="app-button app-secondary" href={validLink} target="_blank" rel="noopener noreferrer">Mở video mẫu</a>}
                    <p className="text-xs text-gray-300">Link chỉ dùng để mở nguồn và chuẩn bị prompt cho AI bên ngoài. Không tự tải video hay gọi API. Để phân tích cục bộ, chọn tệp video có quyền sử dụng bên dưới.</p>
                    <label className="block font-semibold">Ý tưởng video bạn muốn tạo (tùy chọn)
                        <textarea aria-label="Ý tưởng video mới" className="app-input mt-1 min-h-[72px] w-full p-2" maxLength={1000}
                            value={projectIdea} onChange={event => { setProjectIdea(event.target.value); setCopyStatus(''); }} placeholder="Ví dụ: phim tình cảm Đinh và Ninh, tỷ lệ 9:16..." />
                    </label>
                </div>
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
                        <div>Biến đổi hình ngoài mốc cắt: <strong>{percent(result.visualChange)}</strong></div>
                        <div>Độ bão hòa màu: <strong>{percent(result.saturation)}</strong></div>
                        <div>Độ phân tán sáng tối: <strong>{percent(result.tonalContrast)}</strong></div>
                        <div>Thiên hướng màu: <strong>{biasLabel(result.colorBias)}</strong></div>
                    </div>
                    <div className="relative h-3 rounded bg-gray-600" aria-hidden="true">
                        {result.cuts.map((time, i) => <span key={i} className="absolute top-0 h-3 w-px bg-amber-300" style={{ left: (time / result.duration * 100) + '%' }} />)}
                    </div>
                    <p className="break-words text-xs">{result.cuts.length ? 'Mốc ước tính: ' + result.cuts.map(seconds).join(' · ') : 'Không phát hiện thay đổi mạnh tại các mẫu.'}</p>
                    <details className="rounded border border-gray-600 p-2">
                        <summary className="cursor-pointer">Xem từng đoạn ước tính ({result.segments.length})</summary>
                        <div className="mt-2 max-h-60 overflow-auto">
                            <table className="w-full text-left text-xs">
                                <thead><tr><th className="p-1">Mốc</th><th className="p-1">Sáng</th><th className="p-1">Bão hòa</th><th className="p-1">Sáng tối</th><th className="p-1">Thiên màu</th><th className="p-1">Biến đổi</th></tr></thead>
                                <tbody>{result.segments.map((segment, i) => <tr key={i} className="border-t border-gray-700">
                                    <td className="p-1">{seconds(segment.start)} – {seconds(segment.end)} ({segment.samples} mẫu)</td>
                                    <td className="p-1">{percent(segment.brightness)}</td>
                                    <td className="p-1">{percent(segment.saturation)}</td>
                                    <td className="p-1">{percent(segment.tonalContrast)}</td>
                                    <td className="p-1">{biasLabel(segment.colorBias)}</td>
                                    <td className="p-1">{percent(segment.visualChange)}</td>
                                </tr>)}</tbody>
                            </table>
                        </div>
                    </details>
                    <p className="text-xs text-gray-400">Thiên màu dựa trên chênh lệch trung bình kênh đỏ/xanh, không phải nhiệt độ màu hay nhận dạng nguồn sáng. Độ phân tán sáng tối là độ lệch chuẩn độ sáng của từng khung.</p>
                    <p className="text-xs text-gray-400">{result.samples} mẫu, khoảng cách {seconds(result.interval)}. Có thể bỏ sót cảnh ngắn hoặc nhầm chuyển động với cắt cảnh. Không tự nhận dạng góc máy, cốt truyện hay chuyển động camera.</p>
                </div>}
                {authorized && studyFile && <ReferenceStudyAiPanel file={studyFile} disabled={busy} onUse={setDraft} />}
                <details className="rounded-lg border border-gray-600 p-3 text-gray-200">
                    <summary className="cursor-pointer font-semibold">Phân tích chuyên sâu qua AI bên ngoài (tùy chọn)</summary>
                    <p className="mt-2 text-xs text-gray-300">Sao chép câu lệnh và tự gửi cùng video có quyền sử dụng vào công cụ AI bạn chọn, nếu công cụ hỗ trợ video. Chế độ sao chép câu lệnh này không gửi dữ liệu hoặc gọi API. Không bảo đảm hạn mức miễn phí của dịch vụ bên ngoài. Dán phần định hướng kỹ thuật vào ô bên dưới sau khi xem xét.</p>
                    <textarea aria-label="Câu lệnh phân tích chuyên sâu" className="app-input mt-2 min-h-[96px] w-full p-2 text-xs" readOnly value={analysisPrompt} />
                    <button type="button" className="app-button app-secondary mt-2" onClick={async () => {
                        try { await navigator.clipboard.writeText(analysisPrompt); setCopyStatus('Đã sao chép câu lệnh.'); }
                        catch { setCopyStatus('Không sao chép tự động được. Hãy chọn và sao chép nội dung trong ô.'); }
                    }}>Sao chép prompt học kịch bản và cách quay</button>
                    {copyStatus && <p className="mt-1 text-xs" role="status">{copyStatus}</p>}
                </details>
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
