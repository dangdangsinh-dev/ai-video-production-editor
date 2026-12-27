import React, { useCallback, useId, useRef, useState } from 'react';
import { aiDraftKey, sessionAiDrafts, type AiDraftField } from './aiDraftStore';
import { AgentPromptLibrary } from './AgentPromptLibrary';
import './aiDraftEditor.css';

/** Draft writes are immediate so unmounting a tab cannot cancel a queued save. */
export function useSessionAiDraft<T extends string>(
    scope: string | null | undefined, field: AiDraftField, fallback: T,
): [T, React.Dispatch<React.SetStateAction<T>>] {
    const key = aiDraftKey(scope, field) ?? JSON.stringify([null, field]);
    const read = () => (sessionAiDrafts.read(scope, field) ?? fallback) as T;
    const [state, setState] = useState(() => ({ key, value: read() }));
    const current = state.key === key ? state : { key, value: read() };
    const latest = useRef(current);
    latest.current = current;
    const setValue = useCallback<React.Dispatch<React.SetStateAction<T>>>((next) => {
        if (latest.current.key !== key) return; // result from a previously selected project
        const value = typeof next === 'function' ? next(latest.current.value) : next;
        const updated = { key, value };
        latest.current = updated;
        sessionAiDrafts.write(scope, field, value);
        setState(updated);
    }, [key, scope, field]);
    return [current.value, setValue];
}

type AiDraftEditorProps = {
    label: string;
    value: string;
    onChange: (value: string) => void;
    placeholder?: string;
    rows?: number;
    automationId: string;
    enableAgentTemplates?: boolean;
};

export const AiDraftEditor: React.FC<AiDraftEditorProps> = ({ label, value, onChange, placeholder, rows = 4, automationId, enableAgentTemplates = false }) => {
    const id = useId();
    const [expanded, setExpanded] = useState(false);
    const textarea = useRef<HTMLTextAreaElement>(null);
    return (
        <div className="ai-draft-editor" data-automation-id={automationId}>
            <div className="ai-draft-editor__head">
                <label htmlFor={id}>{label}</label>
                <span className="ai-draft-editor__count">{value.length.toLocaleString('vi-VN')} ký tự</span>
                <button type="button" className="edit-text-btn edit-text-btn--outline"
                    aria-expanded={expanded} aria-controls={id} onClick={() => {
                        if (textarea.current) textarea.current.style.height = '';
                        setExpanded((previous) => !previous);
                    }}
                    data-automation-id={`${automationId}.expand`}>
                    {expanded ? 'Thu gọn' : 'Mở rộng'}
                </button>
            </div>
            <textarea ref={textarea} id={id} value={value} onChange={(event) => onChange(event.target.value)} placeholder={placeholder}
                data-automation-id={`${automationId}.text`} rows={expanded ? Math.max(rows + 6, 12) : rows}
                className={expanded ? 'ai-draft-editor__text ai-draft-editor__text--expanded' : 'ai-draft-editor__text'} />
            {enableAgentTemplates && <AgentPromptLibrary value={value} onChange={onChange} automationId={`${automationId}.templates`} />}
        </div>
    );
};
