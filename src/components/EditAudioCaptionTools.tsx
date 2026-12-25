import React, { useEffect, useRef, useState } from 'react';

type Props = {
    playhead: number;
    onAddMedia: (files: FileList) => void;
    onAddCaption: (content: string, duration: number, startTime: number) => void;
    onAutoCaption?: () => Promise<{ count: number; transcript: string }>;
};

/** Local manual captions and audio import, without calling a paid service. */
export default function EditAudioCaptionTools({ playhead, onAddMedia, onAddCaption, onAutoCaption }: Props) {
    const audioInput = useRef<HTMLInputElement>(null);
    const dialog = useRef<HTMLDialogElement>(null);
    const [text, setText] = useState('');
    const [duration, setDuration] = useState('3');
    const [start, setStart] = useState(0);
    const [open, setOpen] = useState(false);
    const [approved, setApproved] = useState(false);
    const [busy, setBusy] = useState(false);
    const [status, setStatus] = useState('');
    const active = useRef(false);
    useEffect(() => {
        if (open && dialog.current && !dialog.current.open) dialog.current.showModal();
    }, [open]);
    const close = () => { if (active.current) return; dialog.current?.close(); setOpen(false); };
    const seconds = Number(duration);
    return <>
        <button type="button" className="edit-text-btn" title="Nhập tệp âm thanh vào Media Bin, sau đó kéo vào rãnh Audio" onClick={() => audioInput.current?.click()}>+ Âm thanh</button>
        <input ref={audioInput} type="file" accept="audio/*,.mp3,.wav,.m4a,.aac,.flac,.ogg" multiple hidden
            onChange={event => { const files = event.currentTarget.files; if (files?.length) { const copy = new DataTransfer(); Array.from(files).forEach(file => copy.items.add(file)); onAddMedia(copy.files); } event.currentTarget.value = ''; }} />
        <button type="button" className="edit-text-btn" title="Tạo phụ đề thủ công tại vị trí phát, không gọi API" onClick={() => {
            setStart(Math.max(0, playhead || 0)); setText(''); setDuration('3'); setApproved(false); setStatus(''); setOpen(true);
        }}>+ Phụ đề</button>
        {open && <dialog ref={dialog} className="reference-study-dialog" aria-label="Thêm phụ đề thủ công"
            onCancel={event => { event.preventDefault(); close(); }}>
            <header className="reference-study-dialog__head">
                <h2>Thêm phụ đề thủ công</h2>
                <button type="button" className="app-button app-secondary" disabled={busy} onClick={close}>Đóng</button>
            </header>
            <form className="reference-study-dialog__body space-y-3" onSubmit={event => {
                event.preventDefault();
                if (!text.trim() || !Number.isFinite(seconds) || seconds < .2 || seconds > 60) return;
                onAddCaption(text.trim(), seconds, start); close();
            }}>
                <p>Vị trí bắt đầu: {start.toFixed(2)} giây. Không dùng API.</p>
                <label className="block">Nội dung phụ đề
                    <textarea autoFocus aria-label="Nội dung phụ đề" value={text} onChange={event => setText(event.target.value)} maxLength={500}
                        className="app-input mt-1 min-h-[90px] w-full" required />
                </label>
                <label className="block">Thời lượng (giây)
                    <input type="number" min=".2" max="60" step=".1" value={duration} onChange={event => setDuration(event.target.value)}
                        className="app-input ml-2 w-24" required />
                </label>
                <button type="submit" className="app-button app-primary" disabled={busy || !text.trim() || !Number.isFinite(seconds) || seconds < .2 || seconds > 60}>Thêm vào Timeline</button>
                <hr />
                <p className="font-semibold">Tự động tạo phụ đề từ clip đã chọn (AI)</p>
                <p className="text-xs">Nhận diện lời nói gốc, không tự dịch. API đang cấu hình có thể tính phí; chỉ chạy khi xác nhận. Nếu chưa chọn clip video/âm thanh, hãy đóng và chọn clip.</p>
                <label className="flex items-start gap-2 text-sm"><input type="checkbox" checked={approved} disabled={busy || !onAutoCaption} onChange={event => setApproved(event.target.checked)} /> Tôi đồng ý gửi dữ liệu clip tới dịch vụ nhận diện đã cấu hình và chấp nhận chi phí nếu có.</label>
                <button type="button" className="app-button app-secondary" disabled={!onAutoCaption || !approved || busy} onClick={async () => {
                    if (!onAutoCaption || !approved || active.current) return;
                    active.current = true; setBusy(true); setApproved(false); setStatus('');
                    try {
                        const result = await onAutoCaption();
                        setStatus('Đã tạo ' + result.count + ' đoạn phụ đề.');
                    } catch (error) {
                        setStatus(error instanceof Error ? error.message : String(error));
                    } finally { active.current = false; setBusy(false); }
                }}>{busy ? 'Đang nhận diện...' : 'Tạo phụ đề tự động'}</button>
                {status && <p role="status">{status}</p>}
            </form>
        </dialog>}
    </>;
}
