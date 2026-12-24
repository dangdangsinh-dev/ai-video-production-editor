/** Meta Muse Video 2, opt-in BYOK. See https://dev.meta.ai/docs/muse-video.
 * Never proxy the token via a third party, automatically submit a second job,
 * or accept a caller-supplied host. Catalog/connection success is not a quota guarantee.
 */
const BASE = 'https://api.meta.ai/v1';
export const MUSE_VIDEO_MODEL = 'muse-video-2.0';
export const MUSE_RATIOS = ['16:9','9:16','4:3','3:4','1:1','21:9'] as const;
export type MuseRatio = typeof MUSE_RATIOS[number];
export type MuseRequest = { prompt: string; ratio: MuseRatio; duration: number; image: { base64: string; mimeType: string } };
type MuseJob = { id?: unknown; status?: unknown; progress?: unknown; error?: { code?: string } };
type MuseDeps = { fetcher?: typeof fetch; sleep?: (ms: number) => Promise<void>; maxPolls?: number };
const MAX_BYTES = 250 * 1024 * 1024;

export function makeMusePayload(input: MuseRequest) {
    if (!input.prompt.trim()) throw new Error('Muse: cần câu lệnh cảnh.');
    if (!MUSE_RATIOS.includes(input.ratio)) throw new Error('Muse: tỷ lệ khung hình không được hỗ trợ.');
    if (!Number.isInteger(input.duration) || input.duration < 4 || input.duration > 30) throw new Error('Muse: thời lượng phải từ 4 đến 30 giây.');
    const { base64, mimeType } = input.image;
    if (!/^image\/(png|jpeg|webp)$/i.test(mimeType) || !base64 || base64.length > 20 * 1024 * 1024 || !/^[A-Za-z0-9+/]+={0,2}$/.test(base64)) {
        throw new Error('Muse: cần ảnh PNG, JPEG hoặc WebP hợp lệ (tối đa khoảng 15 MiB).');
    }
    return {
        model: MUSE_VIDEO_MODEL,
        prompt: `Use @Image1 as the storyboard reference. ${input.prompt.trim()} Ambient sound and dialogue only; no music unless specified by the user.`,
        duration: input.duration,
        ratio: input.ratio,
        resolution: '720p',
        reference_images: [{ image_url: `data:${mimeType};base64,${base64}` }],
    };
}
function safeJobId(value: unknown): string {
    if (typeof value !== 'string' || !/^[A-Za-z0-9_-]{1,128}$/.test(value)) throw new Error('Muse: phản hồi không có mã công việc hợp lệ. Không tự gửi lại yêu cầu.');
    return value;
}
function statusError(status: number): Error {
    const advice = status === 401 || status === 403 ? 'Kiểm tra khóa API và quyền truy cập.'
        : status === 429 || status === 402 ? 'Kiểm tra hạn mức hoặc số dư tài khoản Meta.'
        : status === 400 ? 'Kiểm tra ảnh tham chiếu, prompt và thông số; có thể bị chính sách nội dung từ chối.'
        : 'Kiểm tra dịch vụ Meta hoặc dùng cách nhập video ngoài.';
    return new Error(`Muse API (${status}): ${advice} Không tự thử lại yêu cầu tạo video.`);
}
async function request(fetcher: typeof fetch, key: string, path: string, method: 'GET'|'POST', payload?: unknown): Promise<Response> {
    const token = key.trim();
    if (!token || /[\r\n]/.test(token)) throw new Error('Muse: cần khóa Meta Model API hợp lệ.');
    let response: Response;
    try {
        response = await fetcher(BASE + path, {
            method, redirect: 'error', credentials: 'omit', cache: 'no-store',
            headers: { Authorization: `Bearer ${token}`, ...(payload === undefined ? {} : { 'Content-Type': 'application/json' }) },
            body: payload === undefined ? undefined : JSON.stringify(payload),
            signal: AbortSignal.timeout(method === 'POST' ? 45_000 : 60_000),
        });
    } catch {
        throw new Error('Muse: không kết nối được API hoặc yêu cầu hết thời gian. Nếu đã gửi tạo video, kiểm tra tài khoản trước khi thử lại để tránh trùng chi phí.');
    }
    if (!response.ok) throw statusError(response.status);
    return response;
}
async function jsonJob(response: Response): Promise<MuseJob> {
    try {
        const value: unknown = await response.json();
        if (!value || typeof value !== 'object') throw new Error();
        return value as MuseJob;
    } catch {
        throw new Error('Muse: phản hồi API không hợp lệ.');
    }
}
/** Read-only credential check. Does not submit a generation. */
export async function checkMuseConnection(key: string, deps: MuseDeps = {}): Promise<void> {
    const response = await request(deps.fetcher || fetch, key, '/videos', 'GET');
    await response.body?.cancel();
}
async function readVideo(response: Response): Promise<Blob> {
    const type = response.headers.get('content-type')?.split(';')[0]?.trim().toLowerCase();
    if (type !== 'video/mp4' && type !== 'application/octet-stream') throw new Error('Muse: tệp trả về không phải MP4.');
    const length = Number(response.headers.get('content-length'));
    if (length > MAX_BYTES) { await response.body?.cancel(); throw new Error('Muse: video vượt quá 250 MiB.'); }
    const reader = response.body?.getReader();
    if (!reader) throw new Error('Muse: không nhận được dữ liệu video.');
    const chunks: BlobPart[] = [];
    let total = 0;
    try {
        while (true) {
            const { done, value } = await reader.read();
            if (done) break;
            total += value.byteLength;
            if (total > MAX_BYTES) { await reader.cancel(); throw new Error('Muse: video vượt quá 250 MiB.'); }
            const copy = new Uint8Array(value.byteLength);
            copy.set(value);
            chunks.push(copy.buffer);
        }
    } finally { reader.releaseLock(); }
    if (total === 0) throw new Error('Muse: video trả về rỗng.');
    return new Blob(chunks, { type: 'video/mp4' });
}

/** Exactly one POST, bounded polling, fixed-origin download. Returns a blob for the existing project import flow. */
export async function renderMuseVideo(input: MuseRequest, key: string, progress: (message: string, fraction?: number) => void, deps: MuseDeps = {}): Promise<Blob> {
    const payload = makeMusePayload(input);
    const fetcher = deps.fetcher || fetch;
    const sleep = deps.sleep || ((ms: number) => new Promise<void>(resolve => setTimeout(resolve, ms)));
    progress('Muse: gửi yêu cầu đã được xác nhận.');
    let job = await jsonJob(await request(fetcher, key, '/videos', 'POST', payload));
    const id = safeJobId(job.id);
    for (let poll = 0; poll <= (deps.maxPolls ?? 40); poll++) {
        if (job.status === 'completed') {
            progress('Muse: tải video về dự án.', 0.99);
            return readVideo(await request(fetcher, key, `/videos/${id}/content`, 'GET'));
        }
        if (job.status === 'failed' || job.status === 'cancelled' || job.status === 'canceled') {
            throw new Error(job.error?.code === 'content_policy_violation' ? 'Muse: video bị từ chối theo chính sách nội dung.' : 'Muse: công việc thất bại hoặc đã bị hủy.');
        }
        if (job.status !== 'queued' && job.status !== 'in_progress' && job.status !== 'running' && job.status !== 'processing') throw new Error('Muse: trạng thái công việc không xác định.');
        if (poll === (deps.maxPolls ?? 40)) break;
        progress(`Muse: đang tạo video (${id}).`, typeof job.progress === 'number' ? Math.min(0.98, Math.max(0, job.progress / 100)) : undefined);
        await sleep(15_000);
        job = await jsonJob(await request(fetcher, key, `/videos/${id}`, 'GET'));
    }
    throw new Error(`Muse: chưa hoàn thành công việc ${id}. Kiểm tra tài khoản Meta trước khi gửi lại; không tự chạy lần nữa.`);
}
