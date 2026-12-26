export const AI_CATEGORIES = {
    script: 'Kịch bản', reference: 'Phân tích tham chiếu', image: 'Tạo ảnh', video: 'Tạo video',
    speech: 'Giọng nói / âm thanh', subtitles: 'Phụ đề',
} as const;
export type AiCategory = keyof typeof AI_CATEGORIES;
export const AI_ACCESS = {
    local: 'Cục bộ, tùy mô hình và phần cứng', limited: 'Có hạn mức miễn phí', trial: 'Tín dụng dùng thử một lần',
    unknown: 'Chưa xác minh', paid: 'Có thể cần trả phí',
} as const;
export type AiAccess = keyof typeof AI_ACCESS;
export type AiEntry = {
    id: string; label: string; url: string; source?: string; categories: AiCategory[];
    access: AiAccess; note: string; webVideo?: boolean; userAdded?: boolean;
};
export const AI_DIRECTORY: readonly AiEntry[] = [
    {id:'flow',label:'Google Flow',url:'https://flow.google/',source:'https://support.google.com/flow/answer/16526234',categories:['image','video'],access:'limited',note:'Xem tín dụng còn lại và giới hạn mô hình trong tài khoản.',webVideo:true},
    {id:'runway',label:'Runway',url:'https://app.runwayml.com/',source:'https://help.runwayml.com/hc/en-us/articles/50404627334547-Free-plan-details',categories:['image','video'],access:'trial',note:'Gói thử có tín dụng một lần; không tự làm mới.',webVideo:true},
    {id:'comfy',label:'ComfyUI',url:'https://www.comfy.org/download',source:'https://docs.comfy.org/',categories:['image','video','speech'],access:'local',note:'Phần mềm chạy cục bộ; tải mô hình tương thích và kiểm tra giấy phép. Dịch vụ cloud có thể tính phí.'},
    {id:'ollama',label:'Ollama',url:'https://ollama.com/',source:'https://docs.ollama.com/quickstart',categories:['script','reference'],access:'local',note:'Chọn mô hình chạy trên máy; khả năng hiểu ảnh tùy mô hình. Không phải mọi mô hình đều hỗ trợ video.'},
    {id:'whisper',label:'Whisper',url:'https://github.com/openai/whisper',source:'https://github.com/openai/whisper',categories:['subtitles'],access:'local',note:'Nhận dạng lời nói trên máy; tạo bản chép lời và mốc thời gian. Cần cài đặt riêng.'},
    {id:'pika',label:'Pika',url:'https://pika.art/apps/create-video',source:'https://pika.art/faq',categories:['image','video'],access:'paid',note:'Gói không thuê bao không đồng nghĩa có tín dụng tạo miễn phí; kiểm tra giá trước khi dùng.',webVideo:true},
];

/** No API tokens or query strings are stored in the user's directory. */
export function safeDirectoryUrl(value: string): string {
    if (value.length > 2000) throw new Error('Link quá dài.');
    let parsed: URL;
    try { parsed = new URL(value.trim()); } catch { throw new Error('Nhập link HTTPS hợp lệ.'); }
    if (parsed.protocol !== 'https:' || parsed.username || parsed.password || parsed.search || parsed.hash || !parsed.hostname.includes('.') || /^\d/.test(parsed.hostname) || parsed.port)
        throw new Error('Chỉ lưu link HTTPS công khai, không có thông tin đăng nhập, cổng riêng hay tham số.');
    return parsed.href;
}
export function normalizeUserAiEntry(value: unknown): AiEntry {
    if (!value || typeof value !== 'object') throw new Error('Dữ liệu AI không hợp lệ.');
    const data = value as Record<string,unknown>;
    const label = typeof data.label === 'string' ? data.label.trim() : '';
    if (!label || label.length > 80 || typeof data.url !== 'string') throw new Error('Nhập tên AI và link.');
    const url = safeDirectoryUrl(data.url);
    const categories = Array.isArray(data.categories) ? [...new Set(data.categories.filter((cat): cat is AiCategory => typeof cat === 'string' && Object.hasOwn(AI_CATEGORIES,cat)))] : [];
    if (!categories.length) throw new Error('Chọn công việc của AI.');
    const access = typeof data.access === 'string' && Object.hasOwn(AI_ACCESS,data.access) ? data.access as AiAccess : 'unknown';
    const note = typeof data.note === 'string' ? data.note.trim().slice(0,300) : '';
    return {id:'saved:'+url,label,url,categories,access,note,userAdded:true,webVideo:categories.includes('video') && access!=='local'};
}
export function readUserAiEntries(raw: string | null): AiEntry[] {
    try {
        const input: unknown = JSON.parse(raw || '[]');
        if (!Array.isArray(input)) return [];
        const seen = new Set(AI_DIRECTORY.map(entry=>entry.url));
        const result: AiEntry[] = [];
        for (const value of input.slice(0,100)) {
            try { const entry = normalizeUserAiEntry(value); if (!seen.has(entry.url)) { seen.add(entry.url); result.push(entry); } } catch {}
        }
        return result;
    } catch { return []; }
}
export type AiFilter = 'free' | 'trial' | 'all';
export function findAiEntries(entries: readonly AiEntry[], category: AiCategory | 'all', filter: AiFilter, query: string): AiEntry[] {
    const fold = (s: string) => s.normalize('NFD').replace(/[\u0300-\u036f]/g,'').replace(/đ/gi,'d').toLowerCase();
    const search = fold(query.trim());
    return entries.filter(entry => (category==='all' || entry.categories.includes(category))
        && (filter==='all' || (filter==='free' ? entry.access==='local' || entry.access==='limited' : entry.access==='trial'))
        && (!search || fold([entry.label,entry.note,...entry.categories.map(c=>AI_CATEGORIES[c])].join(' ')).includes(search)));
}
const SEARCH_CATEGORIES: Record<AiCategory,string> = {
    script:'script writing',reference:'video analysis',image:'image generation',video:'video generation',
    speech:'speech audio tools',subtitles:'automatic subtitles transcription',
};
export function aiSearchUrl(category: AiCategory | 'all', query: string): string {
    const text = ['AI',category==='all' ? 'creative video production' : SEARCH_CATEGORIES[category], 'free tier open source official pricing',query.trim().slice(0,100)].filter(Boolean).join(' ');
    return 'https://www.google.com/search?q='+encodeURIComponent(text);
}
