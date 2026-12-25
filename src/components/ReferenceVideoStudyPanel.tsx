import React, { useEffect, useRef, useState } from 'react';
import { youtubeStudyUrl } from '../services/referenceLinkAnalysis';
import { analyzeStudyLinkWithGemini } from '../services/referenceStudyGemini';
import type { StudyAiReport } from '../services/referenceStudyAi';
import ReferenceStudyAiPanel from './ReferenceStudyAiPanel';
import { analyzeReferenceVideo, suggestStudyDirection, buildReferenceAnalysisPrompt, referenceStudyLink, type ReferenceVideoStudy } from '../services/referenceVideoStudy';

type Props = { direction?: string; onApply: (direction: string) => void; initiallyOpen?: boolean };
const percent = (value: number | null) => value === null ? 'Không đủ mẫu' : Math.round(value * 100) + '%';
const biasLabel = (value: number) => value > .10 ? 'Nghiêng đỏ/ấm' : value < -.10 ? 'Nghiêng xanh/lạnh' : 'Cân bằng đỏ–xanh';
const seconds = (value: number) => value.toLocaleString('vi-VN', { maximumFractionDigits: 1 }) + ' giây';

export default function ReferenceVideoStudyPanel({ direction, onApply, initiallyOpen = false }: Props) {
    const [mode, setMode] = useState<'link' | 'file'>('link');
    const fileInput = useRef<HTMLInputElement>(null);
    const [linkReport, setLinkReport] = useState<StudyAiReport | null>(null);
    const [linkModel, setLinkModel] = useState('gemini-helium');
    const [linkConsent, setLinkConsent] = useState(false);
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
    const youtubeLink = youtubeStudyUrl(link);
    const analysisPrompt = buildReferenceAnalysisPrompt(mode === 'file' ? result || undefined : undefined, {
        link: mode === 'link' && authorized ? validLink || undefined : undefined,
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
    const copyPrompt = async () => {
        try { await navigator.clipboard.writeText(analysisPrompt); setCopyStatus('Đã sao chép prompt.'); }
        catch { setCopyStatus('Không sao chép tự động được. Mở ô xem prompt và sao chép thủ công.'); }
    };
    const analyzeLink = async () => {
        if (!authorized || !linkConsent || !youtubeLink || active.current) return;
        const controller = new AbortController(); active.current = controller;
        setBusy(true); setError(''); setLinkReport(null); setLinkConsent(false);
        try {
            const report = await analyzeStudyLinkWithGemini(youtubeLink, linkModel, projectIdea, true, controller.signal);
            if (active.current !== controller || controller.signal.aborted) return;
            setLinkReport(report); setDraft(report.direction);
        } catch (reason) {
            if (active.current === controller) setError(controller.signal.aborted ? 'Đã dừng nhận kết quả.' : reason instanceof Error ? reason.message : String(reason));
        } finally {
            if (active.current === controller) { active.current = null; setBusy(false); }
        }
    };
    return (
        <details open={initiallyOpen || undefined} className="rounded-xl border border-gray-700 bg-gray-800/60 p-4 text-sm">
            <summary className="cursor-pointer font-bold text-white">Học kịch bản và cách quay từ video mẫu {direction?.trim() ? '· Đã áp dụng' : ''}</summary>
            <div className="mt-3 space-y-3">
                <div className="flex flex-wrap gap-2" role="group" aria-label="Nguồn video mẫu">
                    <button type="button" className={'app-button ' + (mode === 'link' ? 'app-primary' : 'app-secondary')} aria-pressed={mode === 'link'} disabled={busy} onClick={() => {setMode('link');setError('');setCopyStatus('');}}>Dán link</button>
                    <button type="button" className={'app-button ' + (mode === 'file' ? 'app-primary' : 'app-secondary')} aria-pressed={mode === 'file'} disabled={busy} onClick={() => {setMode('file');setError('');setCopyStatus('');}}>Tệp video · Miễn phí</button>
                </div>
                <label className="flex items-start gap-2 text-gray-300">
                    <input type="checkbox" checked={authorized} disabled={busy} onChange={event => { setAuthorized(event.target.checked); setLinkConsent(false); if (!event.target.checked) { setStudyFile(null); setResult(null); setLinkReport(null); } }} />
                    Tôi có quyền sử dụng video tham chiếu để nghiên cứu.
                </label>
                <label className="block font-semibold">Ý tưởng video mới (tùy chọn)
                    <textarea aria-label="Ý tưởng video mới" className="app-input mt-1 min-h-[48px] w-full p-2" maxLength={1000} disabled={busy}
                        value={projectIdea} onChange={event => { setProjectIdea(event.target.value); setCopyStatus(''); setLinkConsent(false); }} placeholder="Ví dụ: phim tình cảm lãng mạn 9:16..." />
                </label>
                {mode === 'link' ? <div className="space-y-2 rounded-lg border border-gray-600 p-3">
                    <label className="block font-semibold">Link video mẫu
                        <input type="url" aria-label="Link video mẫu" value={link} maxLength={2048} disabled={busy}
                            onChange={event => { setLink(event.target.value); setCopyStatus(''); setLinkReport(null); setLinkConsent(false); }} placeholder="https://..." className="app-input mt-1 w-full" />
                    </label>
                    {link.trim() && !validLink && <p role="alert" className="text-xs">Link không hợp lệ.</p>}
                    {validLink && <p className="text-xs">{youtubeLink ? 'YouTube: có thể thử phân tích trực tiếp bằng Gemini nếu video công khai.' : 'TikTok hoặc nguồn khác: chưa hỗ trợ phân tích trực tiếp. Dùng AI web hoặc chọn tệp video có quyền sử dụng.'}</p>}
                    <div className="flex flex-wrap items-center gap-2">
                        {authorized && validLink && <a className="app-button app-secondary" href={validLink} target="_blank" rel="noopener noreferrer">Mở video</a>}
                        <button type="button" className="app-button app-primary" disabled={!authorized || !validLink || busy} onClick={() => void copyPrompt()}>Sao chép prompt</button>
                        <a className="app-button app-secondary" href="https://gemini.google.com/" target="_blank" rel="noopener noreferrer">Mở Gemini Web</a>
                    </div>
                    {youtubeLink && authorized && <details className="rounded border border-gray-600 p-2">
                        <summary className="cursor-pointer font-semibold">Phân tích link trực tiếp bằng Gemini API (tùy chọn)</summary>
                        <p className="text-xs mt-2">Chỉ dùng video công khai do bạn sở hữu hoặc được phép sử dụng, không chứa nhạc được bảo hộ. Gửi link và ý tưởng tới Google. Cần khóa API, có thể tính phí; không tự thử lại.</p>
                        <label className="block mt-2 text-xs">Mô hình Gemini
                            <input className="app-input ml-2" value={linkModel} disabled={busy} onChange={event=>{setLinkModel(event.target.value);setLinkConsent(false);}} />
                        </label>
                        <label className="flex gap-2 items-start text-xs mt-2"><input type="checkbox" checked={linkConsent} disabled={busy} onChange={event=>setLinkConsent(event.target.checked)} /> Tôi xác nhận quyền sử dụng, video không có nhạc được bảo hộ và đồng ý gửi dữ liệu, chấp nhận chi phí nếu có.</label>
                        <button type="button" className="app-button app-secondary mt-2" disabled={!linkConsent || !linkModel.trim() || busy} onClick={()=>void analyzeLink()}>Phân tích link</button>
                    </details>}
                    {linkReport && <details open className="rounded border border-gray-600 p-2 text-xs">
                        <summary className="font-semibold cursor-pointer">Kết quả AI (cần kiểm tra)</summary>
                        {([['composition','Bố cục'],['camera','Góc máy'],['lighting','Ánh sáng'],['editing','Nhịp dựng'],['performance','Diễn xuất / kể chuyện'],['limitations','Giới hạn']] as const).map(([field,label])=><p key={field} className="mt-1"><strong>{label}: </strong>{linkReport[field]}</p>)}
                        <button type="button" className="app-button app-secondary mt-2" onClick={()=>setDraft(linkReport.direction)}>Đưa kết quả vào định hướng</button>
                    </details>}
                </div> : <div className="space-y-2">
                    <p className="text-xs">Phân tích hình ảnh trên máy, không gọi API hoặc tải lên.</p>
                    <input ref={fileInput} aria-label="Chọn video tham chiếu" type="file" accept=".mp4,.webm,.mov,video/mp4,video/webm,video/quicktime" hidden
                        onChange={event => { const file=event.currentTarget.files?.[0]; event.currentTarget.value=''; if(file) void analyze(file); }} />
                    <button type="button" className="app-button app-primary" disabled={!authorized || busy} onClick={()=>fileInput.current?.click()}>Chọn video và phân tích</button>
                    {studyFile && <span className="ml-2 text-xs break-all">{studyFile.name}</span>}
                </div>}
                {busy && <div className="flex items-center gap-2"><button type="button" className="app-button app-secondary" onClick={() => active.current?.abort()}>Dừng</button><span role="status">{mode === 'file' ? 'Đang phân tích '+progress+'%' : 'Đang chờ Gemini (dừng không hủy phí đã phát sinh)'}</span></div>}
                {error && <p role="alert" className="text-red-300">{error}</p>}
                {mode === 'file' && result && <div className="space-y-2 rounded-lg border border-gray-600 p-3 text-gray-200">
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
                {mode === 'file' && authorized && studyFile && <ReferenceStudyAiPanel file={studyFile} disabled={busy} onUse={setDraft} />}
                <details className="rounded-lg border border-gray-600 p-2 text-gray-200">
                    <summary className="cursor-pointer font-semibold">Xem / sao chép prompt chuyên sâu</summary>
                    <textarea aria-label="Câu lệnh phân tích chuyên sâu" className="app-input mt-2 min-h-[96px] w-full p-2 text-xs" readOnly value={analysisPrompt} />
                    <button type="button" className="app-button app-secondary mt-2" disabled={!authorized || busy || (mode === 'link' && !validLink)} onClick={() => void copyPrompt()}>Sao chép prompt</button>
                </details>
                {copyStatus && <p className="text-xs" role="status">{copyStatus}</p>}
                <label className="block text-gray-300">
                    Định hướng cho dự án (sửa hoặc dán kết quả AI)
                    <textarea aria-label="Định hướng kỹ thuật tham chiếu" className="app-input mt-1 min-h-[96px] w-full p-2 text-sm" maxLength={2000}
                        value={draft} onChange={event => setDraft(event.target.value)} />
                </label>
                <div className="flex flex-wrap gap-2">
                    <button type="button" className="app-button app-primary" disabled={busy || !draft.trim() || draft.trim() === (direction || '').trim()}
                        onClick={() => onApply(draft.trim())}>Áp dụng cho dự án</button>
                    {direction?.trim() && <button type="button" className="app-button app-secondary" disabled={busy}
                        onClick={() => { onApply(''); setDraft(''); }}>Bỏ định hướng đã áp dụng</button>}
                </div>
                <p className="text-xs text-gray-400">Chỉ lưu định hướng đã duyệt, không sửa các cảnh hiện có.</p>
            </div>
        </details>
    );
}
