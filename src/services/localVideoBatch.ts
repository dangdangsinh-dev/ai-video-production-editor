import type { ShotPrompt } from '../types';

export const LOCAL_VIDEO_MODEL = 'wan-22-5b-local';

export function localVideoOrigin(value: string): string {
    let url: URL;
    try { url = new URL(value); } catch { throw new Error('Địa chỉ ComfyUI không hợp lệ.'); }
    if (!['http:', 'https:'].includes(url.protocol) || !['127.0.0.1', 'localhost', '[::1]'].includes(url.hostname) ||
        url.username || url.password || url.search || url.hash || url.pathname !== '/') {
        throw new Error('Chế độ miễn phí cục bộ chỉ dùng ComfyUI trên localhost hoặc 127.0.0.1.');
    }
    return url.origin;
}

export function localVideoOutputUrl(value: string, origin: string): string {
    const url = new URL(value);
    if (url.origin !== localVideoOrigin(origin) || url.username || url.password || url.pathname !== '/view' ||
        !/\.(mp4|webm)$/i.test(url.searchParams.get('filename') || '') || url.searchParams.get('type') !== 'output') {
        throw new Error('ComfyUI không trả về video MP4/WebM cục bộ hợp lệ.');
    }
    return url.href;
}

export function localBatchShots(shots: readonly ShotPrompt[]): ShotPrompt[] {
    const ids = new Set<number>();
    for (const shot of shots) {
        if (!Number.isSafeInteger(shot.shot) || shot.shot < 1 || ids.has(shot.shot)) throw new Error('Số cảnh không hợp lệ hoặc trùng.');
        ids.add(shot.shot);
    }
    return shots.filter(shot => !shot.videoUrl?.trim()).sort((a,b) => a.shot - b.shot);
}

/** Sequential, never retries or switches providers. Completed clips are reported only while current. */
export async function runLocalVideoBatch<T>(shots: readonly ShotPrompt[], render: (shot: ShotPrompt) => Promise<T>,
    current: () => boolean, accept: (shot: ShotPrompt, result: T) => void): Promise<void> {
    for (const shot of localBatchShots(shots)) {
        if (!current()) throw new Error('Đã dừng; không gửi cảnh tiếp theo.');
        try {
            const result = await render(shot);
            if (!current()) throw new Error('Đã dừng; không nhập kết quả.');
            accept(shot, result);
        } catch (error) {
            throw new Error('Cảnh ' + shot.shot + ': ' + (error instanceof Error ? error.message : String(error)));
        }
    }
}

/** Copy the rendered clip into the project import flow instead of relying on ComfyUI playback. */
export async function readLocalVideo(value: string, origin: string, fetcher: typeof fetch = fetch): Promise<Blob> {
    const url = localVideoOutputUrl(value, origin);
    const response = await fetcher(url, {redirect:'error', credentials:'omit', cache:'no-store', signal:AbortSignal.timeout(120000)});
    const mime = response.headers.get('content-type')?.split(';')[0]?.trim();
    const expected = /\.webm$/i.test(new URL(url).searchParams.get('filename') || '') ? 'video/webm' : 'video/mp4';
    const limit = 100 * 1024 * 1024;
    if (!response.ok || (mime !== expected && mime !== 'application/octet-stream') ||
        Number(response.headers.get('content-length')) > limit || !response.body) {
        await response.body?.cancel();
        throw new Error('Không tải được video cục bộ hợp lệ (tối đa 100 MiB/cảnh).');
    }
    const reader = response.body.getReader();
    const parts: BlobPart[] = [];
    let total = 0;
    try {
        while (true) {
            const {done,value:bytes} = await reader.read();
            if (done) break;
            total += bytes.byteLength;
            if (total > limit) { await reader.cancel(); throw new Error('Video vượt 100 MiB.'); }
            const copy = new Uint8Array(bytes.byteLength); copy.set(bytes); parts.push(copy.buffer);
        }
    } finally { reader.releaseLock(); }
    if (!total) throw new Error('Video cục bộ rỗng.');
    return new Blob(parts, {type:expected});
}
