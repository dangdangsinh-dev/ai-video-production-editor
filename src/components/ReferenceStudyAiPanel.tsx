import React, { useEffect, useRef, useState } from 'react';
import { captureStudyAiFrames } from '../services/referenceVideoStudy';
import { validateStudyAiRequest, type StudyAiFrame, type StudyAiReport } from '../services/referenceStudyAi';
import { analyzeStudyFramesWithGemini } from '../services/referenceStudyGemini';

type Props = { file: File; onUse: (direction: string) => void; disabled?: boolean };
const fields: Array<[keyof StudyAiReport, string]> = [
    ['composition', 'Bố cục / cỡ cảnh'], ['camera', 'Góc máy'], ['lighting', 'Ánh sáng / màu'],
    ['editing', 'Nhịp dựng (suy luận)'], ['performance', 'Diễn xuất (suy luận)'], ['limitations', 'Giới hạn nhận xét'],
];
export default function ReferenceStudyAiPanel({ file, onUse, disabled }: Props) {
    const [frames, setFrames] = useState<StudyAiFrame[]>([]);
    const [selected, setSelected] = useState<number[]>([]);
    const [model, setModel] = useState('');
    const [confirmed, setConfirmed] = useState(false);
    const [phase, setPhase] = useState<'prepare' | 'send' | null>(null);
    const [report, setReport] = useState<StudyAiReport | null>(null);
    const [error, setError] = useState('');
    const active = useRef<AbortController | null>(null);
    useEffect(() => () => { const task = active.current; active.current = null; task?.abort(); }, []);
    const run = async (kind: 'prepare' | 'send') => {
        if (active.current || disabled) return;
        const controller = new AbortController();
        active.current = controller; setPhase(kind); setError(''); setReport(null);
        try {
            if (kind === 'prepare') {
                setFrames([]); setSelected([]); setConfirmed(false);
                const next = await captureStudyAiFrames(file, controller.signal);
                if (active.current !== controller || controller.signal.aborted) return;
                setFrames(next); setSelected(next.map((_, i) => i));
            } else {
                const chosen = frames.filter((_, i) => selected.includes(i));
                validateStudyAiRequest(model, chosen, confirmed);
                setConfirmed(false);
                const next = await analyzeStudyFramesWithGemini(model, chosen, confirmed, controller.signal);
                if (active.current === controller && !controller.signal.aborted) setReport(next);
            }
        } catch (reason) {
            if (active.current === controller && !controller.signal.aborted) setError(reason instanceof Error ? reason.message : String(reason));
        } finally {
            if (active.current === controller) { active.current = null; setPhase(null); }
        }
    };
    return <details className="rounded-lg border border-gray-600 p-3 text-gray-200">
        <summary className="cursor-pointer font-semibold">Phân tích ảnh bằng Gemini API (không bắt buộc)</summary>
        <div className="mt-2 space-y-3">
            <p className="text-xs">Tạo tối đa 6 ảnh JPEG thu nhỏ trên máy, xem và lựa chọn trước khi gửi. Không gửi video, âm thanh, kịch bản hoặc ảnh nhân vật của dự án. API có thể hết hạn mức miễn phí hoặc phát sinh phí; không tự gọi, không tự đổi mô hình, không tự thử lại.</p>
            <button type="button" className="app-button app-secondary" disabled={disabled || !!phase} onClick={() => void run('prepare')}>Chuẩn bị ảnh để xem trước (cục bộ)</button>
            {phase === 'prepare' && <p role="status">Đang chuẩn bị ảnh trên máy...</p>}
            {frames.length > 0 && <>
                <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
                    {frames.map((frame, i) => <label key={i} className="rounded border border-gray-600 p-1 text-xs">
                        <img src={'data:image/jpeg;base64,' + frame.base64} alt={'Ảnh tham chiếu tại ' + frame.time.toFixed(1) + ' giây'} className="h-24 w-full object-contain" />
                        <input type="checkbox" disabled={disabled || !!phase} checked={selected.includes(i)}
                            onChange={event => { setSelected(old => event.target.checked ? [...old, i] : old.filter(v => v !== i)); setConfirmed(false); }} /> {frame.time.toFixed(1)} giây
                    </label>)}
                </div>
                <label className="block text-xs">ID mô hình Gemini (ảnh đầu vào, văn bản đầu ra; lấy từ Google AI Studio)
                    <input className="app-input mt-1 w-full" disabled={disabled || !!phase} value={model}
                        placeholder="gemini-…"
                        onChange={event => { setModel(event.target.value); setConfirmed(false); }} />
                </label>
                <label className="flex items-start gap-2 text-xs">
                    <input type="checkbox" disabled={disabled || !!phase} checked={confirmed} onChange={event => setConfirmed(event.target.checked)} />
                    Tôi có quyền gửi {selected.length} ảnh đã chọn sang Google và hiểu API có thể tính phí; tôi đồng ý thực hiện một yêu cầu phân tích.
                </label>
                <button type="button" className="app-button app-primary" disabled={disabled || !!phase || !confirmed || !selected.length || !model.trim()} onClick={() => void run('send')}>Gửi {selected.length} ảnh đã chọn cho Gemini</button>
                <button type="button" className="app-button app-secondary ml-2" disabled={!!phase} onClick={() => { setFrames([]); setSelected([]); setReport(null); setConfirmed(false); }}>Xóa ảnh khỏi phiên</button>
            </>}
            {phase === 'send' && <p role="status">Đang chờ Gemini. Nếu đã gửi yêu cầu, dừng nhận kết quả không hủy được chi phí phía dịch vụ.</p>}
            {phase && <button type="button" className="app-button app-secondary" onClick={() => { const task = active.current; active.current = null; task?.abort(); setPhase(null); setConfirmed(false); }}>Dừng</button>}
            {error && <p role="alert" className="text-red-300">{error}</p>}
            {report && <div className="space-y-2 rounded border border-gray-600 p-2 text-xs">
                <p className="font-semibold">Nhận xét của AI trên ảnh tĩnh (cần kiểm tra)</p>
                {fields.map(([key,label]) => <div key={key}><strong>{label}: </strong>{report[key]}</div>)}
                <p><strong>Định hướng tổng quát: </strong>{report.direction}</p>
                <button type="button" className="app-button app-secondary" disabled={disabled} onClick={() => onUse(report.direction)}>Đưa định hướng vào ô soạn thảo</button>
            </div>}
        </div>
    </details>;
}
