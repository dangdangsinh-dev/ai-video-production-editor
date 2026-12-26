import React, { useState } from 'react';
import { AI_ACCESS, AI_CATEGORIES, AI_DIRECTORY, aiSearchUrl, findAiEntries, normalizeUserAiEntry, readUserAiEntries, type AiAccess, type AiCategory, type AiEntry, type AiFilter } from '../services/freeAiDirectory';

const STORAGE_KEY = 'creative-studio.ai-directory.v1';
export function loadSavedAiTools(): AiEntry[] {
    try { return readUserAiEntries(localStorage.getItem(STORAGE_KEY)); }
    catch { return []; }
}
export function saveAiTools(entries: AiEntry[]) {
    try { localStorage.setItem(STORAGE_KEY,JSON.stringify(entries)); return true; }
    catch { return false; }
}

export default function FreeAiFinder({saved,onChange,onSelectVideo,busy}:{
    saved:AiEntry[]; onChange:(entries:AiEntry[])=>boolean; onSelectVideo:(id:string)=>void; busy:boolean;
}) {
    const [category,setCategory] = useState<AiCategory|'all'>('all');
    const [filter,setFilter] = useState<AiFilter>('free');
    const [query,setQuery] = useState('');
    const [label,setLabel] = useState('');
    const [url,setUrl] = useState('');
    const [newCategory,setNewCategory] = useState<AiCategory>('video');
    const [access,setAccess] = useState<AiAccess>('unknown');
    const [note,setNote] = useState('');
    const [status,setStatus] = useState('');
    const entries = findAiEntries([...AI_DIRECTORY,...saved],category,filter,query);
    const add = () => {
        if (busy) return;
        try {
            const entry = normalizeUserAiEntry({label,url,categories:[newCategory],access,note});
            if (saved.length>=50) throw new Error('Tối đa 50 công cụ riêng; hãy xóa mục không dùng.');
            if ([...AI_DIRECTORY,...saved].some(x=>x.url===entry.url)) throw new Error('Link này đã có trong danh sách.');
            const persisted = onChange([...saved,entry]);
            setLabel(''); setUrl(''); setNote(''); setAccess('unknown'); setFilter('all'); setCategory('all'); setQuery('');
            setStatus(persisted?'Đã lưu công cụ.':'Đã thêm cho phiên này; không lưu được cài đặt.');
        } catch(error) { setStatus(error instanceof Error ? error.message : String(error)); }
    };
    return <details className="space-y-2 border rounded-lg p-3">
        <summary className="cursor-pointer font-bold">Tìm AI miễn phí</summary>
        <div className="flex flex-wrap gap-2 items-center">
            <label>Công việc <select className="app-input" value={category} onChange={e=>setCategory(e.target.value as AiCategory|'all')}>
                <option value="all">Tất cả</option>{Object.entries(AI_CATEGORIES).map(([key,title])=><option key={key} value={key}>{title}</option>)}
            </select></label>
            <label>Loại <select className="app-input" value={filter} onChange={e=>setFilter(e.target.value as AiFilter)}>
                <option value="free">Miễn phí / cục bộ</option><option value="trial">Dùng thử một lần</option><option value="all">Tất cả, kể cả chưa xác minh</option>
            </select></label>
            <input className="app-input" aria-label="Từ khóa AI" placeholder="Tên AI hoặc từ khóa" value={query} maxLength={100} onChange={e=>setQuery(e.target.value)}/>
            <a className="app-button app-secondary" href={aiSearchUrl(category,query)} target="_blank" rel="noopener noreferrer">Tìm thêm trên web</a>
        </div>
        <p className="text-xs">Danh mục tham khảo, không kiểm tra trực tiếp tài khoản. Đọc nguồn và kiểm tra hạn mức, giấy phép trước khi tạo. Tìm web chỉ mở truy vấn bạn nhập, không gửi kịch bản hay ảnh/video dự án.</p>
        <div className="space-y-2" role="list">
            {entries.map(entry=><article key={entry.id} role="listitem" className="border rounded-lg p-2 space-y-1">
                <div className="flex flex-wrap items-baseline justify-between gap-1">
                    <strong>{entry.label}</strong><span className="text-xs">{AI_ACCESS[entry.access]}{entry.userAdded?' · Người dùng khai báo':' · Tham khảo'}</span>
                </div>
                <p className="text-xs">{entry.categories.map(c=>AI_CATEGORIES[c]).join(' · ')}</p>
                {entry.note&&<p className="text-xs">{entry.note}</p>}
                <div className="flex flex-wrap gap-2">
                    <a className="app-button app-secondary" href={entry.url} target="_blank" rel="noopener noreferrer">{entry.access==='local'?'Xem cài đặt':'Mở trang AI'}</a>
                    {entry.source&&<a className="app-button app-secondary" href={entry.source} target="_blank" rel="noopener noreferrer">Nguồn / hạn mức</a>}
                    {entry.webVideo&&<button type="button" className="app-button app-primary" disabled={busy} onClick={()=>{onSelectVideo(entry.id);setStatus('Đã chọn '+entry.label+' cho bước tạo video.');}}>Chọn tạo video</button>}
                    {entry.userAdded&&<button type="button" className="app-button app-secondary" disabled={busy} onClick={()=>{const ok=onChange(saved.filter(x=>x.id!==entry.id));setStatus(ok?'Đã xóa công cụ.':'Đã xóa trong phiên này; không lưu được cài đặt.');}}>Xóa</button>}
                </div>
            </article>)}
            {!entries.length&&<p role="status">Chưa có công cụ phù hợp. Hãy đổi bộ lọc hoặc tìm thêm trên web.</p>}
        </div>
        <details className="border rounded-lg p-2 space-y-2">
            <summary className="cursor-pointer font-medium">Lưu AI bạn tìm được</summary>
            <div className="flex flex-wrap gap-2">
                <input className="app-input" aria-label="Tên AI mới" placeholder="Tên công cụ" value={label} maxLength={80} onChange={e=>setLabel(e.target.value)}/>
                <input className="app-input flex-1" aria-label="Link AI mới" placeholder="https://..." value={url} maxLength={2000} onChange={e=>setUrl(e.target.value)}/>
            </div>
            <div className="flex flex-wrap gap-2">
                <label>Công việc <select className="app-input" value={newCategory} onChange={e=>setNewCategory(e.target.value as AiCategory)}>{Object.entries(AI_CATEGORIES).map(([key,title])=><option key={key} value={key}>{title}</option>)}</select></label>
                <label>Loại đã kiểm tra <select className="app-input" value={access} onChange={e=>setAccess(e.target.value as AiAccess)}>{Object.entries(AI_ACCESS).map(([key,title])=><option key={key} value={key}>{title}</option>)}</select></label>
            </div>
            <input className="app-input w-full" aria-label="Ghi chú hạn mức" placeholder="Ghi chú số lượt, ngày làm mới (tùy chọn)" value={note} maxLength={300} onChange={e=>setNote(e.target.value)}/>
            <button type="button" className="app-button app-primary" disabled={busy||!label.trim()||!url.trim()} onClick={add}>Lưu công cụ</button>
            <p className="text-xs">Chỉ lưu tên và link trang công cụ, không lưu khóa API, mật khẩu hoặc cookie. Công cụ mới chỉ mở web, không tự kết nối API.</p>
        </details>
        {status&&<p role="status">{status}</p>}
    </details>;
}
