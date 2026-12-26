import type { ShotPrompt } from '../types';
import { buildExternalShotPrompt } from './externalFilming.ts';
import { resolveVideoSkill, type VideoSkillSelection } from './customVideoSkills.ts';

const clean = (value: unknown, limit: number, label: string, required = false): string => {
    if (typeof value !== 'string') {
        if (!required && value == null) return '';
        throw new Error(label + ' phải là văn bản.');
    }
    const result = value.trim();
    if (result.length > limit || (required && !result)) throw new Error(label + ' trống hoặc quá dài.');
    return result;
};
const RATIOS = ['9:16','16:9','1:1','4:3','3:4'] as const;
export type FastRatio = typeof RATIOS[number];
export function fastPlanRequest(idea: string, direction: string, count: number, ratio: FastRatio, skillId?: VideoSkillSelection): string {
    const subject = clean(idea, 50000, 'Ý tưởng', true);
    if (!Number.isInteger(count) || count < 1 || count > 30 || !RATIOS.includes(ratio)) throw new Error('Số cảnh hoặc tỷ lệ không hợp lệ.');
    const skill = skillId ? resolveVideoSkill(skillId) : undefined;
    return [
        'Bạn là biên kịch và đạo diễn phim ngắn. Tạo một câu chuyện nguyên bản, không sao chép video mẫu.',
        'Ý tưởng / kịch bản: ' + subject,
        skill ? 'Kỹ năng chủ đề: ' + skill.title + '. ' + skill.planning + '\nHướng dẫn hình ảnh: ' + skill.visual + '\nChỉ áp dụng khi phù hợp với ý tưởng; yêu cầu của người dùng, số cảnh và tỷ lệ vẫn được ưu tiên.' : '',
        direction.trim() ? 'Định hướng kỹ thuật tham khảo (chỉ áp dụng kỹ thuật chung): ' + direction.trim() : '',
        'Tạo đúng ' + count + ' cảnh độc lập, liên tục, mỗi cảnh khoảng 5–8 giây, tỷ lệ ' + ratio + '.',
        'Mô tả bằng tiếng Việt, prompt hình ảnh và chuyển động bằng tiếng Anh. Giữ nhất quán tên, ngoại hình, trang phục, đạo cụ và bối cảnh. Không tự bịa lời thoại; chuẩn bị hình ảnh để lồng tiếng sau.',
        'Chỉ trả về một mảng JSON hợp lệ, không thêm giải thích, theo mẫu:',
        '[{"description":"Mô tả hành động", "prompt":"Visual prompt", "motionPrompt":"Camera and motion", "characters":["Tên nhân vật"], "environment":"Bối cảnh"}]'
    ].filter(Boolean).join('\n\n');
}
export function parseFastPlan(input: string): ShotPrompt[] {
    const raw = clean(input, 180000, 'Danh sách cảnh', true).replace(/^```(?:json)?\s*/i, '').replace(/\s*```$/, '');
    let data: unknown;
    try { data = JSON.parse(raw); } catch { throw new Error('JSON chưa hợp lệ. Hãy sao chép đúng mảng JSON từ AI.'); }
    if (!Array.isArray(data) || data.length < 1 || data.length > 30) throw new Error('Cần mảng từ 1 đến 30 cảnh.');
    return data.map((item, index) => {
        if (!item || typeof item !== 'object' || Array.isArray(item)) throw new Error('Cảnh ' + (index + 1) + ' không hợp lệ.');
        const values = item as Record<string, unknown>;
        if (values.characters != null && (!Array.isArray(values.characters) || values.characters.length > 20)) throw new Error('Danh sách nhân vật không hợp lệ.');
        return {
            shot: index + 1,
            description: clean(values.description, 4000, 'Mô tả cảnh ' + (index + 1), true),
            prompt: clean(values.prompt, 12000, 'Prompt cảnh ' + (index + 1), true),
            motionPrompt: clean(values.motionPrompt, 6000, 'Chuyển động'),
            characters: (Array.isArray(values.characters) ? values.characters : []).map(value => clean(value, 120, 'Tên nhân vật', true)),
            environment: clean(values.environment, 300, 'Bối cảnh') || null,
        };
    });
}
export function fastShotPrompt(shot: ShotPrompt, ratio: FastRatio, direction: string, skillId?: VideoSkillSelection): string {
    const frame = Boolean(shot.startFrameUrl || shot.imageUrl);
    const study = shot.referenceVideoMode === 'off' ? '' : shot.referenceVideoMode === 'custom' ? shot.referenceVideoDirection || '' : direction;
    return [
        'AUDIO CONSTRAINT (applies to the entire clip): no spoken dialogue, no voiceover, no singing, no subtitles. Natural environmental ambience only. Dialogue will be recorded separately in Vietnamese with fixed character voices and pronouns. Ignore requests for generated speech in descriptions below.',
        buildExternalShotPrompt(shot, ratio, frame),
        skillId ? 'Topic skill (adapt only within the shot description and reference): ' + resolveVideoSkill(skillId).visual : '',
        shot.characters?.length ? 'Character identities: ' + shot.characters.join(', ') + '. Use their supplied reference images if available; keep faces and wardrobe consistent.' : '',
        study.trim() ? 'General filmmaking guidance: ' + study.trim() : '',
        'Final audio requirement: no intelligible speech, no music and no captions. Preserve natural ambient sounds only.'
    ].filter(Boolean).join('\n\n');
}

/** A local handoff for missing clips; no provider calls or changes to the project. */
export function fastMissingShotPack(shots: readonly ShotPrompt[], ratio: FastRatio, direction: string, skillId?: VideoSkillSelection): { count: number; text: string } {
    if (!RATIOS.includes(ratio)) throw new Error('Tỷ lệ không hợp lệ.');
    const ids = new Set<number>();
    for (const shot of shots) {
        if (!Number.isSafeInteger(shot.shot) || shot.shot < 1 || ids.has(shot.shot)) throw new Error('Số cảnh không hợp lệ hoặc bị trùng.');
        ids.add(shot.shot);
    }
    const missing = shots.filter(shot => !shot.videoUrl?.trim()).sort((a,b) => a.shot - b.shot);
    if (!missing.length) return { count: 0, text: '' };
    const blocks = missing.map(shot => [
        '=== CẢNH ' + shot.shot + ' | shot-' + String(shot.shot).padStart(3,'0') + '.mp4 ===',
        fastShotPrompt(shot, ratio, direction, skillId)
    ].join('\n\n'));
    return { count: missing.length, text: ['Creative Studio — ' + missing.length + ' cảnh chưa có video',
        'Dán từng prompt vào công cụ tạo video đã chọn; lưu video theo đúng tên cảnh. Không tự gửi prompt hay gọi API.',
        ...blocks].join('\n\n') };
}
