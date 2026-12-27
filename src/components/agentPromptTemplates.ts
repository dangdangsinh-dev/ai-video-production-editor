/** Local prompt templates for Edit Agent. They never execute a command. */
export type AgentPromptTemplate = { id: string; name: string; text: string };
export const AGENT_PROMPT_TEMPLATES_KEY = 'creative_agent_prompt_templates_v1';
export const MAX_AGENT_PROMPT_TEMPLATES = 24;
export const MAX_AGENT_PROMPT_LENGTH = 12000;
export const BUILTIN_AGENT_PROMPTS: readonly AgentPromptTemplate[] = [
    { id: 'builtin-pacing', name: 'Nhịp dựng tự nhiên', text: 'Đề xuất cắt bỏ khoảng lặng không cần thiết và cải thiện nhịp dựng. Giữ nguyên diễn biến câu chuyện, các câu thoại có ý nghĩa và sự liên tục giữa các cảnh. Ưu tiên thay đổi ít rủi ro.' },
    { id: 'builtin-dialogue', name: 'Bảo toàn lời thoại', text: 'Rà soát các điểm cắt gần lời thoại. Đề xuất điều chỉnh điểm vào và ra để câu thoại trọn vẹn, giữ khoảng nghỉ tự nhiên, không cắt ngang từ hoặc thay đổi thứ tự đối thoại. Không xóa đoạn khi chưa chắc chắn.' },
    { id: 'builtin-romance', name: 'Phim tình cảm điện ảnh', text: 'Đề xuất nhịp dựng nhẹ nhàng, giữ khoảnh khắc ánh mắt và phản ứng của nhân vật. Ưu tiên chuyển cảnh tinh tế, không làm mất diễn biến cảm xúc hoặc thay đổi nội dung câu chuyện.' },
    { id: 'builtin-short', name: 'Video ngắn dọc', text: 'Đề xuất mở đầu rõ ràng, nhịp dựng gọn và kết thúc có điểm nhấn cho video ngắn. Chỉ sử dụng cảnh hiện có, giữ thông điệp chính và không làm mất lời thoại quan trọng. Không tự đổi tỉ lệ khung hình.' },
    { id: 'builtin-continuity', name: 'Kiểm tra mạch cảnh', text: 'Rà soát thứ tự cảnh và tính liên tục về hành động, không gian và thời gian. Đề xuất điều chỉnh điểm cắt hoặc thứ tự clip khi có căn cứ. Giữ nguyên ý nghĩa câu chuyện; nêu rõ lý do khi đề xuất xóa hoặc di chuyển clip.' },
    { id: 'builtin-review', name: 'Rà soát bản dựng an toàn', text: 'Kiểm tra bản dựng hiện có và đề xuất một số cải tiến cụ thể. Ưu tiên các điểm cắt, chuyển cảnh và chữ xuất hiện thực sự cần thiết. Không đề xuất thay đổi không thể kiểm chứng từ dữ liệu hiện có.' },
];
type StorageRead = { getItem(key: string): string | null };
type StorageWrite = { setItem(key: string, value: string): void };
const validName = (name: string) => name.trim().length > 0 && name.trim().length <= 64;
const validText = (text: string) => text.trim().length > 0 && text.length <= MAX_AGENT_PROMPT_LENGTH;
const personalId = (id: string) => /^personal-[a-z0-9-]{1,70}$/.test(id);

export function loadAgentPromptTemplates(storage?: StorageRead | null): AgentPromptTemplate[] {
    try {
        const raw = JSON.parse(storage?.getItem(AGENT_PROMPT_TEMPLATES_KEY) ?? 'null');
        if (!Array.isArray(raw)) return [];
        const templates: AgentPromptTemplate[] = [];
        for (const entry of raw) {
            if (templates.length >= MAX_AGENT_PROMPT_TEMPLATES) break;
            if (!entry || typeof entry.id !== 'string' || !personalId(entry.id) ||
                typeof entry.name !== 'string' || !validName(entry.name) ||
                typeof entry.text !== 'string' || !validText(entry.text) || templates.some((item) => item.id === entry.id)) continue;
            templates.push({ id: entry.id, name: entry.name.trim(), text: entry.text });
        }
        return templates;
    } catch { return []; }
}

export function saveAgentPromptTemplates(storage: StorageWrite | null | undefined, templates: readonly AgentPromptTemplate[]): boolean {
    if (!storage) return false;
    try {
        storage.setItem(AGENT_PROMPT_TEMPLATES_KEY, JSON.stringify(templates));
        return true;
    } catch { return false; }
}

export function addAgentPromptTemplate(templates: readonly AgentPromptTemplate[], id: string, name: string, text: string):
    { ok: true; templates: AgentPromptTemplate[]; template: AgentPromptTemplate } | { ok: false; message: string } {
    if (!validName(name)) return { ok: false, message: 'Tên mẫu phải từ 1 đến 64 ký tự.' };
    if (!validText(text)) return { ok: false, message: 'Nội dung mẫu phải từ 1 đến 12.000 ký tự.' };
    if (templates.length >= MAX_AGENT_PROMPT_TEMPLATES) return { ok: false, message: 'Thư viện đã đầy. Hãy xóa một mẫu cá nhân trước.' };
    if (!personalId(id) || templates.some((entry) => entry.id === id)) return { ok: false, message: 'Mã mẫu không hợp lệ. Hãy thử lại.' };
    if (templates.some((entry) => entry.name.trim().toLocaleLowerCase('vi') === name.trim().toLocaleLowerCase('vi'))) {
        return { ok: false, message: 'Tên mẫu này đã tồn tại.' };
    }
    const template = { id, name: name.trim(), text };
    return { ok: true, templates: [...templates, template], template };
}

export function applyAgentPromptTemplate(current: string, text: string, mode: 'append' | 'replace'): string {
    if (!text.trim() || current === text) return current;
    if (mode === 'replace' || !current.trim()) return text;
    return current + (current.endsWith('\n\n') ? '' : current.endsWith('\n') ? '\n' : '\n\n') + text;
}

export function undoAgentPromptTemplate(current: string, last: { before: string; after: string } | null): string | undefined {
    return last && current === last.after ? last.before : undefined;
}
