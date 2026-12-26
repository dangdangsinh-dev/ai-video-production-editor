import { studyAiTimes, MAX_STUDY_AI_FRAME_BASE64 } from "./referenceStudyAi.ts";
export type StudyFrame = { time: number; rgba: Uint8ClampedArray };
export type ReferenceVideoStudy = {
    duration: number; width: number; height: number; samples: number; interval: number;
    cuts: number[]; meanSegment: number; brightness: number; visualChange: number | null;
    saturation: number; tonalContrast: number; colorBias: number;
    segments: StudySegment[];
};
export type StudySegment = {
    start: number; end: number; samples: number; brightness: number; saturation: number;
    tonalContrast: number; colorBias: number; visualChange: number | null;
};

export function studySampleTimes(duration: number): number[] {
    if (!Number.isFinite(duration) || duration <= 0) throw new Error('Thời lượng video không hợp lệ.');
    const count = Math.min(240, Math.max(2, Math.ceil(duration * 2)));
    return Array.from({ length: count }, (_, i) => (i + 0.5) * duration / count);
}

function frameStats(rgba: Uint8ClampedArray) {
    if (rgba.length < 4 || rgba.length % 4) throw new Error('Khung hình không hợp lệ.');
    let light = 0, lightSquared = 0, saturation = 0, colorBias = 0;
    const histogram = Array<number>(48).fill(0);
    const count = rgba.length / 4;
    for (let i = 0; i < rgba.length; i += 4) {
        const r = rgba[i] / 255, g = rgba[i + 1] / 255, b = rgba[i + 2] / 255;
        const luma = 0.2126 * r + 0.7152 * g + 0.0722 * b;
        const high = Math.max(r, g, b), low = Math.min(r, g, b);
        light += luma; lightSquared += luma * luma;
        saturation += high ? (high - low) / high : 0;
        colorBias += r - b;
        for (let c = 0; c < 3; c++) histogram[c * 16 + Math.floor(rgba[i + c] / 16)] += 1 / count;
    }
    return { light: light / count, histogram, saturation: saturation / count,
        tonalContrast: Math.sqrt(Math.max(0, lightSquared / count - (light / count) ** 2)), colorBias: colorBias / count };
}

export function summarizeStudy(duration: number, width: number, height: number, frames: StudyFrame[]): ReferenceVideoStudy {
    if (!Number.isFinite(duration) || duration <= 0 || !Number.isFinite(width) || !Number.isFinite(height) ||
        width <= 0 || height <= 0 || frames.length < 2) throw new Error('Video không đủ dữ liệu để phân tích.');
    let brightness = 0, saturation = 0, tonalContrast = 0, colorBias = 0, change = 0, nonCut = 0;
    const segments: StudySegment[] = [];
    let segmentStart = 0;
    let segmentFrames: ReturnType<typeof frameStats>[] = [];
    let segmentChanges: number[] = [];
    const addFrame = (stats: ReturnType<typeof frameStats>) => {
        brightness += stats.light; saturation += stats.saturation; tonalContrast += stats.tonalContrast; colorBias += stats.colorBias;
        segmentFrames.push(stats);
    };
    const closeSegment = (end: number) => {
        const average = (key: 'light' | 'saturation' | 'tonalContrast' | 'colorBias') =>
            segmentFrames.reduce((sum, item) => sum + item[key], 0) / segmentFrames.length;
        segments.push({ start: segmentStart, end, samples: segmentFrames.length, brightness: average('light'),
            saturation: average('saturation'), tonalContrast: average('tonalContrast'), colorBias: average('colorBias'),
            visualChange: segmentChanges.length ? segmentChanges.reduce((sum, value) => sum + value, 0) / segmentChanges.length : null });
        segmentStart = end; segmentFrames = []; segmentChanges = [];
    };
    const cuts: number[] = [];
    let prior = frameStats(frames[0].rgba);
    addFrame(prior);
    if (!Number.isFinite(frames[0].time) || frames[0].time < 0 || frames[0].time >= duration) throw new Error('Mốc thời gian không hợp lệ.');
    for (let i = 1; i < frames.length; i++) {
        const a = frames[i - 1], b = frames[i];
        if (!Number.isFinite(b.time) || b.time <= a.time || b.time >= duration || a.rgba.length !== b.rgba.length) throw new Error('Chuỗi khung hình không hợp lệ.');
        const next = frameStats(b.rgba);
        let pixel = 0;
        for (let p = 0; p < a.rgba.length; p += 4) for (let c = 0; c < 3; c++) pixel += Math.abs(a.rgba[p + c] - b.rgba[p + c]);
        pixel /= (a.rgba.length / 4 * 3 * 255);
        const hist = next.histogram.reduce((sum, value, j) => sum + Math.abs(value - prior.histogram[j]), 0) / 6;
        if ((pixel >= 0.24 && hist >= 0.35) || pixel >= 0.48) {
            const cut = (a.time + b.time) / 2;
            cuts.push(cut); closeSegment(cut);
        } else { change += pixel; nonCut++; segmentChanges.push(pixel); }
        addFrame(next);
        prior = next;
    }
    closeSegment(duration);
    return { duration, width, height, samples: frames.length, interval: (frames[frames.length - 1].time - frames[0].time) / (frames.length - 1), cuts,
        meanSegment: duration / (cuts.length + 1), brightness: brightness / frames.length, visualChange: nonCut ? change / nonCut : null,
        saturation: saturation / frames.length, tonalContrast: tonalContrast / frames.length,
        colorBias: colorBias / frames.length, segments };
}

export function suggestStudyDirection(study: ReferenceVideoStudy): string {
    const pacing = study.cuts.length === 0 ? 'Consider sustained takes where the action benefits from them.' :
        study.meanSegment < 2.5 ? 'Favor concise shots and brisk editorial pacing where appropriate.' :
        study.meanSegment < 6 ? 'Favor balanced editorial pacing, allowing action and reactions to register.' :
        'Favor patient editorial pacing and longer holds when motivated by the story.';
    const lighting = study.brightness < 0.33 ? 'Consider restrained, low-key lighting while keeping important details readable.' :
        study.brightness > 0.66 ? 'Consider luminous, bright exposure while preserving highlight detail.' :
        'Consider balanced exposure with readable subjects and controlled highlights.';
    const color = study.saturation < 0.18 ? 'Consider a restrained color palette.' :
        study.saturation > 0.55 ? 'Consider richer colors in selected visual accents.' : 'Consider moderate color saturation.';
    const bias = study.colorBias > 0.10 ? 'Consider warm accents if motivated by the current location.' :
        study.colorBias < -0.10 ? 'Consider cool accents if motivated by the current location.' : '';
    return [pacing, lighting, color, bias, 'Use only general filmmaking techniques. Preserve the current project’s story, character identity, wardrobe, location, composition and chosen aspect ratio. Do not copy the source video’s scenes or audio.'].filter(Boolean).join(' ');
}

/** Validate a user-supplied link for explicit browser handoff only. Never fetch it here. */
export function referenceStudyLink(raw: string): string | null {
    if (!raw.trim() || raw.length > 2048) return null;
    try {
        const url = new URL(raw.trim());
        if (!['https:', 'http:'].includes(url.protocol) || url.username || url.password || !url.hostname) return null;
        return url.href;
    } catch { return null; }
}

/** Prompt is text-only; it does not transmit a reference asset or call an API. */
export function buildReferenceAnalysisPrompt(study?: ReferenceVideoStudy, options?: { link?: string; projectIdea?: string }): string {
    const stats = study ? `Local estimates: duration ${study.duration.toFixed(1)} s; ${study.cuts.length} possible cuts; average segment ${study.meanSegment.toFixed(1)} s; sample spacing ${study.interval.toFixed(2)} s; mean brightness ${Math.round(study.brightness * 100)}%; mean saturation ${Math.round(study.saturation * 100)}%. These are heuristics, not ground truth.` : '';
    return [
        'Phân tích video tham chiếu mà tôi có quyền sử dụng, nhằm học các kỹ thuật làm phim tổng quát. Hãy trả lời bằng tiếng Việt.',
        stats,
        options?.link && referenceStudyLink(options.link) ? 'Nguồn tham chiếu do người dùng cung cấp: ' + referenceStudyLink(options.link) + '. Nếu không truy cập được, yêu cầu người dùng cung cấp tệp được phép sử dụng; không suy đoán.' : '',
        options?.projectIdea?.trim() ? 'Ý tưởng tác phẩm mới (dữ liệu của người dùng): ' + options.projectIdea.trim().slice(0, 1000) : '',
        'Đánh giá: (1) cỡ cảnh và bố cục; (2) góc máy, chuyển động máy quay có thể quan sát; (3) ánh sáng, bảng màu, độ tương phản; (4) nhịp cắt và chuyển cảnh; (5) cách tạo cảm xúc qua diễn xuất và kể chuyện.',
        'Học cấu trúc kịch bản ở mức khái quát: mở đầu thu hút, thiết lập mục tiêu, phát triển mâu thuẫn, nhịp cao trào và kết thúc; đề xuất khung kịch bản nguyên bản cho ý tưởng mới, không chép cốt truyện hay thứ tự cảnh của mẫu.',
        'Đề xuất cách quay cho từng phần của tác phẩm mới: cỡ cảnh, góc máy, chuyển động camera, ánh sáng, nhịp cắt, và cách dùng âm thanh/phụ đề nếu có căn cứ. Không tái tạo nhạc hoặc lời thoại của mẫu.',
        'Phân biệt quan sát trực tiếp với suy đoán; ghi rõ điều không xác định được. Nếu chỉ nhận ảnh tĩnh, không khẳng định chuyển động máy quay hay âm thanh.',
        'Cuối cùng đưa ra 5–8 định hướng kỹ thuật có thể áp dụng cho một dự án khác (tối đa 1500 ký tự), không sao chép nhân vật, nội dung, cảnh cụ thể, lời thoại, nhạc hay trình tự nhận dạng của video. Giữ nguyên kịch bản, nhân vật và tỷ lệ khung hình của dự án mới.'
    ].filter(Boolean).join('\n\n');
}

export function appendStudyDirection(prompt: string, direction?: string): string {
    const clean = direction?.trim();
    return clean ? [prompt, 'Optional reference-study technique (keep current shot and continuity constraints): ' + clean].filter(Boolean).join('\n\n') : prompt;
}

function waitForVideo(video: HTMLVideoElement, event: 'loadeddata' | 'seeked', start: () => void, signal: AbortSignal): Promise<void> {
    return new Promise((resolve, reject) => {
        if (signal.aborted) { reject(new Error('Đã hủy phân tích.')); return; }
        const finish = (error?: Error) => {
            clearTimeout(timer);
            video.removeEventListener(event, onReady);
            video.removeEventListener('error', onError);
            signal.removeEventListener('abort', onAbort);
            error ? reject(error) : resolve();
        };
        const onReady = () => finish();
        const onError = () => finish(new Error('Không đọc được video. Hãy thử MP4 H.264 hoặc WebM.'));
        const onAbort = () => finish(new Error('Đã hủy phân tích.'));
        const timer = setTimeout(() => finish(new Error('Đọc video quá thời gian. Hãy thử clip ngắn hơn.')), 12000);
        video.addEventListener(event, onReady, { once: true });
        video.addEventListener('error', onError, { once: true });
        signal.addEventListener('abort', onAbort, { once: true });
        try { start(); } catch { finish(new Error('Không thể mở hoặc tìm khung hình video.')); }
    });
}

export async function analyzeReferenceVideo(file: File, signal: AbortSignal, onProgress: (done: number, total: number) => void): Promise<ReferenceVideoStudy> {
    if (!/\.(mp4|webm|mov)$/i.test(file.name) || !file.size || file.size > 500 * 1024 * 1024) throw new Error('Chọn video MP4, WebM hoặc MOV (tối đa 500 MB).');
    const video = document.createElement('video');
    video.muted = true; video.preload = 'auto'; video.playsInline = true;
    const url = URL.createObjectURL(file);
    try {
        await waitForVideo(video, 'loadeddata', () => { video.src = url; video.load(); }, signal);
        const { duration, videoWidth, videoHeight } = video;
        const times = studySampleTimes(duration);
        if (!videoWidth || !videoHeight) throw new Error('Video không có hình ảnh.');
        const canvas = document.createElement('canvas');
        const scale = 64 / Math.max(videoWidth, videoHeight);
        canvas.width = Math.max(1, Math.round(videoWidth * scale));
        canvas.height = Math.max(1, Math.round(videoHeight * scale));
        const context = canvas.getContext('2d', { willReadFrequently: true });
        if (!context) throw new Error('Không khởi tạo được bộ phân tích hình ảnh.');
        const frames: StudyFrame[] = [];
        for (const time of times) {
            if (signal.aborted) throw new Error('Đã hủy phân tích.');
            if (Math.abs(video.currentTime - time) > 0.0001) await waitForVideo(video, 'seeked', () => { video.currentTime = time; }, signal);
            context.drawImage(video, 0, 0, canvas.width, canvas.height);
            frames.push({ time, rgba: context.getImageData(0, 0, canvas.width, canvas.height).data });
            onProgress(frames.length, times.length);
        }
        return summarizeStudy(duration, videoWidth, videoHeight, frames);
    } finally {
        video.pause(); video.removeAttribute('src'); video.load(); URL.revokeObjectURL(url);
    }
}

/** Prepare stills locally for optional explicit cloud analysis. No playback and no audio extraction. */
export async function captureStudyAiFrames(file: File, signal: AbortSignal): Promise<Array<{ time: number; base64: string }>> {
    if (!/\.(mp4|webm|mov)$/i.test(file.name) || !file.size || file.size > 500 * 1024 * 1024) throw new Error('Chọn video MP4, WebM hoặc MOV (tối đa 500 MB).');
    const video = document.createElement('video');
    video.muted = true; video.preload = 'auto'; video.playsInline = true;
    const url = URL.createObjectURL(file);
    try {
        await waitForVideo(video, 'loadeddata', () => { video.src = url; video.load(); }, signal);
        const { duration, videoWidth, videoHeight } = video;
        const times = studyAiTimes(duration);
        if (!videoWidth || !videoHeight) throw new Error('Video không có hình ảnh.');
        const canvas = document.createElement('canvas');
        const scale = Math.min(1, 512 / Math.max(videoWidth, videoHeight));
        canvas.width = Math.max(1, Math.round(videoWidth * scale));
        canvas.height = Math.max(1, Math.round(videoHeight * scale));
        const context = canvas.getContext('2d');
        if (!context) throw new Error('Không khởi tạo được bộ lấy khung hình.');
        const frames: Array<{ time: number; base64: string }> = [];
        for (const time of times) {
            if (signal.aborted) throw new Error('Đã hủy chuẩn bị ảnh.');
            if (Math.abs(video.currentTime - time) > 0.0001) await waitForVideo(video, 'seeked', () => { video.currentTime = time; }, signal);
            context.drawImage(video, 0, 0, canvas.width, canvas.height);
            const data = canvas.toDataURL('image/jpeg', 0.72);
            if (!data.startsWith('data:image/jpeg;base64,')) throw new Error('Không thể mã hóa ảnh JPEG.');
            const base64 = data.slice('data:image/jpeg;base64,'.length);
            if (base64.length > MAX_STUDY_AI_FRAME_BASE64) throw new Error('Ảnh chuẩn bị vượt giới hạn dung lượng.');
            frames.push({ time, base64 });
        }
        return frames;
    } finally { video.pause(); video.removeAttribute('src'); video.load(); URL.revokeObjectURL(url); }
}
