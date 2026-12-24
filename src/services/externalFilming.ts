/** Provider-independent filming handoff. No external API or credentials required. */
export type ExternalShot = {
    shot: number; description: string; prompt: string; motionPrompt?: string;
    videoUrl?: string; videoVersions?: string[]; selectedVideoIndex?: number;
    filmingContinuityRefinedPrompt?: string; burstFrame?: { prompt: string };
};

export function buildExternalShotPrompt(shot: ExternalShot, aspect: string, hasFrame = true): string {
    const motion = shot.burstFrame?.prompt?.trim() || shot.filmingContinuityRefinedPrompt?.trim() || shot.motionPrompt?.trim();
    return [
        `SHOT ${shot.shot} — ${aspect}`,
        shot.description.trim(),
        shot.prompt.trim(),
        motion ? `Motion: ${motion}` : 'Animate only the described action, with natural movement.',
        hasFrame ? 'Use the supplied storyboard frame as the visual reference. Preserve character identity, wardrobe, environment and composition.' : 'Preserve character identity, wardrobe, environment and composition using available references and the description.',
        `Deliver in ${aspect}. Do not add titles or watermarks.`,
    ].filter(Boolean).join('\n\n');
}

export function externalClipMime(file: Pick<File, 'name' | 'type' | 'size'>): string {
    if (file.size <= 0 || file.size > 250 * 1024 * 1024) throw new Error('Video phải có dung lượng từ 1 byte đến 250 MB.');
    const mime = /\.mp4$/i.test(file.name) ? 'video/mp4' : /\.webm$/i.test(file.name) ? 'video/webm' : '';
    if (!mime || (file.type && file.type !== 'application/octet-stream' && file.type !== mime)) {
        throw new Error('Chỉ nhận video MP4 hoặc WebM. Hãy chuyển đổi định dạng trước khi nhập.');
    }
    return mime;
}

/** Preserve existing takes in the session; selected video is the canonical project asset. */
export function attachExternalTake<T extends ExternalShot>(shot: T, url: string): T {
    const versions = Array.from(new Set([...(shot.videoVersions || []), shot.videoUrl, url].filter((value): value is string => Boolean(value))));
    return { ...shot, videoUrl: url, videoVersions: versions, selectedVideoIndex: versions.indexOf(url) };
}

export function readClipMetadata(url: string): Promise<{ duration: number; width: number; height: number }> {
    return new Promise((resolve, reject) => {
        const video = document.createElement('video');
        const finish = (error?: Error) => {
            clearTimeout(timer);
            video.onloadedmetadata = null;
            video.onerror = null;
            const metadata = { duration: video.duration, width: video.videoWidth, height: video.videoHeight };
            video.removeAttribute('src');
            video.load();
            if (error) reject(error);
            else if (!Number.isFinite(metadata.duration) || metadata.duration <= 0 || !metadata.width || !metadata.height) reject(new Error('Tệp không có video hợp lệ.'));
            else resolve(metadata);
        };
        const timer = setTimeout(() => finish(new Error('Không đọc được video trong 15 giây.')), 15000);
        video.preload = 'metadata';
        video.onloadedmetadata = () => finish();
        video.onerror = () => finish(new Error('Video bị lỗi hoặc codec không được hỗ trợ.'));
        video.src = url;
    });
}

export type FilmResult = { ok: true } | { ok: false; error: string };
export async function filmSequentially<T>(shots: T[], film: (shot: T) => Promise<FilmResult>): Promise<{ generatedCount: number; error?: string }> {
    let generatedCount = 0;
    for (const shot of shots) {
        try {
            const result = await film(shot);
            if (result.ok === false) return { generatedCount, error: result.error };
            generatedCount++;
        } catch (error) {
            return { generatedCount, error: error instanceof Error ? error.message : String(error) };
        }
    }
    return { generatedCount };
}
