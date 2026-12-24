import React from 'react';
import { addShotTechnique, resolveShotStudyDirection, SHOT_TECHNIQUES, type ShotStudyMode, type ShotStudyOptions } from '../services/shotReferenceDirection';

type Props = {
    shot: ShotStudyOptions; projectDirection?: string; disabled?: boolean;
    onChange: (updates: ShotStudyOptions) => void;
};

export default function ShotReferenceDirection({ shot, projectDirection, disabled, onChange }: Props) {
    const mode = shot.referenceVideoMode || 'inherit';
    const effective = resolveShotStudyDirection(projectDirection, shot);
    const custom = shot.referenceVideoDirection || '';
    return <details className="mb-3 rounded-lg border border-gray-700 p-2 text-xs">
        <summary className="cursor-pointer font-semibold text-gray-200">Đạo diễn cảnh · {mode === 'off' ? 'Không áp dụng' : mode === 'custom' ? 'Tùy chỉnh' : effective ? 'Theo dự án' : 'Chưa có định hướng'}</summary>
        <div className="mt-2 space-y-2 text-gray-300">
            <label className="block">Kỹ thuật tham chiếu
                <select className="app-input mt-1 w-full" value={mode} disabled={disabled}
                    onChange={event => {
                        const next = event.target.value as ShotStudyMode;
                        onChange({ referenceVideoMode: next, ...(next === 'custom' && shot.referenceVideoDirection === undefined ? { referenceVideoDirection: projectDirection || '' } : {}) });
                    }}>
                    <option value="inherit">Theo định hướng chung của dự án</option>
                    <option value="custom">Tùy chỉnh riêng cảnh này</option>
                    <option value="off">Không thêm định hướng tham chiếu</option>
                </select>
            </label>
            {mode === 'inherit' && <p className="max-h-24 overflow-auto whitespace-pre-wrap">{effective || 'Chưa có. Mở Nghiên cứu video tham chiếu ở Storyboard để thiết lập.'}</p>}
            {mode === 'custom' && <>
                <label className="block">Thêm kỹ thuật (do bạn chọn)
                    <select className="app-input mt-1 w-full" value="" disabled={disabled} onChange={event => onChange({ referenceVideoDirection: addShotTechnique(custom,event.target.value) })}>
                        <option value="">Chọn kỹ thuật...</option>
                        {SHOT_TECHNIQUES.map(t => <option key={t.id} value={t.id}>{t.label}</option>)}
                    </select>
                </label>
                <textarea aria-label="Định hướng riêng của cảnh" className="app-input min-h-[88px] w-full p-2" maxLength={2000}
                    disabled={disabled} value={custom} onChange={event => onChange({ referenceVideoDirection: event.target.value })} />
                <p className="text-gray-400">{custom.length}/2000 ký tự. Nếu để trống thì không thêm định hướng.</p>
            </>}
            <p className="text-gray-400">Chỉ dùng cho yêu cầu tạo mới và bàn giao cảnh; không thay đổi ảnh, video hay lời thoại đã có. Không ghi đè kịch bản, nhân vật và bố cục đã khóa. Prompt Burst Frame và prompt có cấu trúc được giữ nguyên khi tạo video trực tiếp.</p>
        </div>
    </details>;
}
