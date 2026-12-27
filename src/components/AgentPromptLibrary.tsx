import React, { useId, useState } from 'react';
import { BUILTIN_AGENT_PROMPTS, addAgentPromptTemplate, applyAgentPromptTemplate, loadAgentPromptTemplates, saveAgentPromptTemplates, undoAgentPromptTemplate } from './agentPromptTemplates';

const localStorageOrNull = (): Storage | null => {
    try { return typeof window === 'undefined' ? null : window.localStorage; } catch { return null; }
};

/** Editing only: invoking a model always requires the separate Agent action. */
export const AgentPromptLibrary: React.FC<{ value: string; onChange: (value: string) => void; automationId: string }> = ({ value, onChange, automationId }) => {
    const controlId = useId();
    const [open, setOpen] = useState(false);
    const [personal, setPersonal] = useState(() => loadAgentPromptTemplates(localStorageOrNull()));
    const [selectedId, setSelectedId] = useState(BUILTIN_AGENT_PROMPTS[0].id);
    const [name, setName] = useState('');
    const [status, setStatus] = useState('');
    const [last, setLast] = useState<{ before: string; after: string } | null>(null);
    const selected = [...BUILTIN_AGENT_PROMPTS, ...personal].find((item) => item.id === selectedId) ?? BUILTIN_AGENT_PROMPTS[0];
    const isPersonal = personal.some((item) => item.id === selected.id);
    const undoValue = undoAgentPromptTemplate(value, last);

    const insert = (mode: 'append' | 'replace') => {
        if (mode === 'replace' && value.trim() && value !== selected.text && !window.confirm('Thay thế nội dung đang viết bằng mẫu này? Bạn có thể hoàn tác nếu chưa sửa thêm.')) return;
        const next = applyAgentPromptTemplate(value, selected.text, mode);
        if (next === value) return;
        setLast({ before: value, after: next });
        onChange(next);
        setStatus('Đã đưa mẫu vào ô soạn thảo.');
    };

    const add = () => {
        const storage = localStorageOrNull();
        if (!storage) { setStatus('Không thể truy cập bộ nhớ cục bộ. Chưa lưu mẫu.'); return; }
        const current = loadAgentPromptTemplates(storage);
        const base = `personal-${Date.now().toString(36)}`;
        let id = base;
        let suffix = 2;
        while (current.some((item) => item.id === id)) id = `${base}-${suffix++}`;
        const result = addAgentPromptTemplate(current, id, name, value);
        if (result.ok === false) { setStatus(result.message); return; }
        if (!saveAgentPromptTemplates(storage, result.templates)) { setStatus('Không lưu được mẫu trên thiết bị.'); return; }
        setPersonal(result.templates);
        setSelectedId(result.template.id);
        setName('');
        setStatus('Đã lưu mẫu trên thiết bị.');
    };

    const remove = () => {
        if (!isPersonal || !window.confirm(`Xóa mẫu “${selected.name}” khỏi thư viện cá nhân? Nội dung đang viết sẽ không bị xóa.`)) return;
        const storage = localStorageOrNull();
        const next = loadAgentPromptTemplates(storage).filter((item) => item.id !== selected.id);
        if (!saveAgentPromptTemplates(storage, next)) { setStatus('Không xóa được mẫu trên thiết bị.'); return; }
        setPersonal(next);
        setSelectedId(BUILTIN_AGENT_PROMPTS[0].id);
        setStatus('Đã xóa mẫu cá nhân.');
    };

    return (
        <div className="ai-prompt-library" data-automation-id={automationId}>
            <button type="button" className="edit-text-btn edit-text-btn--outline" aria-expanded={open} aria-controls={controlId}
                onClick={() => { setOpen((prev) => !prev); setPersonal(loadAgentPromptTemplates(localStorageOrNull())); setStatus(''); }}>
                {open ? '−' : '+'} Mẫu câu lệnh AI
            </button>
            {open && <div className="ai-prompt-library__body" id={controlId}>
                <label className="ai-prompt-library__label">Chọn mẫu
                    <select value={selected.id} onChange={(event) => { setSelectedId(event.target.value); setStatus(''); }} data-automation-id={`${automationId}.select`}>
                        <optgroup label="Mẫu dựng phim">{BUILTIN_AGENT_PROMPTS.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</optgroup>
                        {personal.length > 0 && <optgroup label="Mẫu cá nhân">{personal.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</optgroup>}
                    </select>
                </label>
                <div className="ai-prompt-library__preview">{selected.text}</div>
                <div className="ai-prompt-library__actions">
                    <button type="button" className="edit-text-btn edit-text-btn--outline" onClick={() => insert('append')}>Chèn vào cuối</button>
                    <button type="button" className="edit-text-btn edit-text-btn--outline" onClick={() => insert('replace')}>Thay thế</button>
                    <button type="button" className="edit-text-btn edit-text-btn--outline" disabled={undoValue === undefined}
                        onClick={() => { if (undoValue !== undefined) { onChange(undoValue); setLast(null); setStatus('Đã hoàn tác thao tác chèn mẫu.'); } }}>Hoàn tác</button>
                    {isPersonal && <button type="button" className="edit-text-btn edit-text-btn--outline" onClick={remove}>Xóa mẫu</button>}
                </div>
                <div className="ai-prompt-library__actions">
                    <input type="text" value={name} onChange={(event) => setName(event.target.value)} maxLength={64} placeholder="Tên mẫu cá nhân" aria-label="Tên mẫu cá nhân" />
                    <button type="button" className="edit-text-btn edit-text-btn--outline" disabled={!name.trim() || !value.trim()}
                        title="Lưu nội dung đang viết trên thiết bị này, dùng chung các dự án" onClick={add}>Lưu nội dung hiện tại</button>
                </div>
                {status && <span className="ai-prompt-library__status" role="status">{status}</span>}
            </div>}
        </div>
    );
};
