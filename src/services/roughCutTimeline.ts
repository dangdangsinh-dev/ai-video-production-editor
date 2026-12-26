import type { MediaItem, TimelineClip } from '../types';

/** A rough cut never drops media from the bin. Re-use the exact playable URL rather than overwriting old takes. */
export function buildRoughCutPlan(existing: MediaItem[], orderedVideos: MediaItem[], trackId: string, options: { muteOriginalAudio?: boolean } = {}): { mediaItems: MediaItem[]; clips: TimelineClip[] } {
    if (!trackId) throw new Error('Cần track video để dựng phim.');
    const mediaItems = [...existing];
    const clips: TimelineClip[] = [];
    let cursor = 0;
    for (const [index, incoming] of orderedVideos.entries()) {
        const duration = incoming.duration;
        if (incoming.type !== 'video' || !incoming.url || typeof duration !== 'number' || !Number.isFinite(duration) || duration <= 0) throw new Error(`Video cảnh ${index + 1} không hợp lệ.`);
        let media = mediaItems.find(item => item.type === 'video' && item.url === incoming.url);
        if (!media) {
            let id = incoming.id;
            let suffix = 1;
            while (mediaItems.some(item => item.id === id)) id = `${incoming.id}-${suffix++}`;
            media = { ...incoming, id };
            mediaItems.push(media);
        } else if (media.duration !== duration) {
            const updated = { ...media, duration };
            mediaItems[mediaItems.indexOf(media)] = updated;
            media = updated;
        }
        clips.push({ id: `roughcut-${media.id}-${index + 1}`, mediaId: media.id, trackId, start: cursor, end: cursor + duration, duration, speed: 1, sourceIn: 0, sourceOut: duration, ...(options.muteOriginalAudio ? { volume: 0 } : {}), effect: null });
        cursor += duration;
    }
    return { mediaItems, clips };
}

/** Reopening a complete existing rough cut must not remove manual timing, grading or effects. */
export function isSameRoughCut(current: TimelineClip[], desired: TimelineClip[]): boolean {
    if (current.length !== desired.length || !desired.length) return false;
    const ordered = [...current].sort((a, b) => a.start - b.start);
    return ordered.every((clip, index) => clip.mediaId === desired[index].mediaId);
}

/** For a consistent native ratio, start the editor with that ratio. Mixed sources keep the project's selected ratio. */
export function chooseRoughCutAspectRatio(frames: { width: number; height: number }[], fallback = '16:9'): string {
    const presets = [{ id: '16:9', value: 16 / 9 }, { id: '9:16', value: 9 / 16 }, { id: '1:1', value: 1 }, { id: '4:3', value: 4 / 3 }, { id: '3:4', value: 3 / 4 }, { id: '1.85:1', value: 1.85 }, { id: '2.35:1', value: 2.35 }, { id: '2.39:1', value: 2.39 }];
    const supportedFallback = presets.some(p => p.id === fallback) ? fallback : '16:9';
    if (!frames.length) return supportedFallback;
    const ratios = frames.map(({ width, height }) => {
        if (!(width > 0 && height > 0)) return null;
        const actual = width / height;
        const nearest = [...presets].sort((a, b) => Math.abs(a.value - actual) - Math.abs(b.value - actual))[0];
        return Math.abs(nearest.value - actual) / actual <= .04 ? nearest.id : null;
    });
    return ratios[0] && ratios.every(ratio => ratio === ratios[0]) ? ratios[0] : supportedFallback;
}
