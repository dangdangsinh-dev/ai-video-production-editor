/** Provider-neutral, user-controlled direction. An empty custom note never falls back to global. */
export type ShotStudyMode = 'inherit' | 'off' | 'custom';
export type ShotStudyOptions = {
    referenceVideoMode?: ShotStudyMode;
    referenceVideoDirection?: string;
};
export function resolveShotStudyDirection(projectDirection: string | undefined, shot: ShotStudyOptions): string {
    if (shot.referenceVideoMode === 'off') return '';
    if (shot.referenceVideoMode === 'custom') return (shot.referenceVideoDirection || '').trim().slice(0, 2000);
    return (projectDirection || '').trim().slice(0, 2000);
}
export const SHOT_TECHNIQUES = [
    { id: 'establish', label: 'Toàn cảnh giới thiệu không gian', direction: 'If consistent with the shot, favor clear spatial geography, readable subject placement and stable framing.' },
    { id: 'reaction', label: 'Tập trung cảm xúc và phản ứng', direction: 'If consistent with the shot, emphasize natural facial expression, restrained reactions and unobtrusive framing.' },
    { id: 'detail', label: 'Cận cảnh chi tiết', direction: 'If consistent with the shot, isolate the described detail with controlled depth of field and readable texture.' },
    { id: 'steady', label: 'Máy quay ổn định', direction: 'Where appropriate, use a stable camera and avoid unintended camera shake or abrupt reframing.' },
    { id: 'slow', label: 'Chuyển động máy nhẹ nhàng', direction: 'Where appropriate, use a restrained, motivated camera movement without changing the action or blocking.' },
    { id: 'light', label: 'Ánh sáng tự nhiên', direction: 'Preserve the established time of day and lighting direction; favor readable faces, natural contrast and controlled highlights.' },
] as const;
export function addShotTechnique(current: string, id: string): string {
    const technique = SHOT_TECHNIQUES.find(t => t.id === id);
    const clean = current.trim();
    if (!technique || clean.includes(technique.direction)) return clean;
    const candidate = [clean, technique.direction].filter(Boolean).join('\n');
    return candidate.length <= 2000 ? candidate : clean;
}

/** Match explicit words in the current shot description, not inferred image/video content. */
export function suggestShotTechniqueIds(description: string): string[] {
    const words = description.normalize('NFC').toLowerCase();
    const matches: string[] = [];
    if (/wide shot|establishing shot|long shot|toàn cảnh|đại cảnh/.test(words)) matches.push('establish');
    if (/reaction|expression|facial|biểu cảm|ánh mắt|phản ứng/.test(words)) matches.push('reaction');
    if (/close[- ]?up|insert shot|detail shot|cận cảnh|đặc tả/.test(words)) matches.push('detail');
    if (/static camera|locked.off|fixed camera|máy quay cố định|máy tĩnh/.test(words)) matches.push('steady');
    if (/slow push|slow dolly|slow pan|slow tilt|máy quay chậm|lia máy chậm/.test(words)) matches.push('slow');
    if (/natural light|daylight|window light|ánh sáng tự nhiên|ánh sáng cửa sổ/.test(words)) matches.push('light');
    return matches;
}
