export type StudyFrame = { time: number; rgba: Uint8ClampedArray };
export type ReferenceVideoStudy = {
    duration: number; width: number; height: number; samples: number; interval: number;
    cuts: number[]; meanSegment: number; brightness: number; visualChange: number;
};

export function studySampleTimes(duration: number): number[] {
    if (!Number.isFinite(duration) || duration <= 0) throw new Error('Thời lượng video không hợp lệ.');
    const count = Math.min(240, Math.max(2, Math.ceil(duration * 2)));
    return Array.from({ length: count }, (_, i) => (i + 0.5) * duration / count);
}

function frameStats(rgba: Uint8ClampedArray) {
    if (rgba.length < 4 || rgba.length % 4) throw new Error('Khung hình không hợp lệ.');
    let light = 0;
    const histogram = Array<number>(48).fill(0);
    const count = rgba.length / 4;
    for (let i = 0; i < rgba.length; i += 4) {
        light += (0.2126 * rgba[i] + 0.7152 * rgba[i + 1] + 0.0722 * rgba[i + 2]) / 255;
        for (let c = 0; c < 3; c++) histogram[c * 16 + Math.floor(rgba[i + c] / 16)] += 1 / count;
    }
    return { light: light / count, histogram };
}

export function summarizeStudy(duration: number, width: number, height: number, frames: StudyFrame[]): ReferenceVideoStudy {
    if (!Number.isFinite(duration) || duration <= 0 || !Number.isFinite(width) || !Number.isFinite(height) ||
        width <= 0 || height <= 0 || frames.length < 2) throw new Error('Video không đủ dữ liệu để phân tích.');
    let brightness = 0, change = 0, nonCut = 0;
    const cuts: number[] = [];
    let prior = frameStats(frames[0].rgba);
    brightness += prior.light;
    if (!Number.isFinite(frames[0].time) || frames[0].time < 0 || frames[0].time >= duration) throw new Error('Mốc thời gian không hợp lệ.');
    for (let i = 1; i < frames.length; i++) {
        const a = frames[i - 1], b = frames[i];
        if (!Number.isFinite(b.time) || b.time <= a.time || b.time >= duration || a.rgba.length !== b.rgba.length) throw new Error('Chuỗi khung hình không hợp lệ.');
        const next = frameStats(b.rgba);
        let pixel = 0;
        for (let p = 0; p < a.rgba.length; p += 4) for (let c = 0; c < 3; c++) pixel += Math.abs(a.rgba[p + c] - b.rgba[p + c]);
        pixel /= (a.rgba.length / 4 * 3 * 255);
        const hist = next.histogram.reduce((sum, value, j) => sum + Math.abs(value - prior.histogram[j]), 0) / 6;
        if ((pixel >= 0.24 && hist >= 0.35) || pixel >= 0.48) cuts.push((a.time + b.time) / 2);
        else { change += pixel; nonCut++; }
        brightness += next.light;
        prior = next;
    }
    return { duration, width, height, samples: frames.length, interval: (frames[frames.length - 1].time - frames[0].time) / (frames.length - 1), cuts,
        meanSegment: duration / (cuts.length + 1), brightness: brightness / frames.length, visualChange: nonCut ? change / nonCut : 0 };
}

export function suggestStudyDirection(study: ReferenceVideoStudy): string {
    const pacing = study.cuts.length === 0 ? 'Consider sustained takes where the action benefits from them.' :
        study.meanSegment < 2.5 ? 'Favor concise shots and brisk editorial pacing where appropriate.' :
        study.meanSegment < 6 ? 'Favor balanced editorial pacing, allowing action and reactions to register.' :
        'Favor patient editorial pacing and longer holds when motivated by the story.';
    const lighting = study.brightness < 0.33 ? 'Consider restrained, low-key lighting while keeping important details readable.' :
        study.brightness > 0.66 ? 'Consider luminous, bright exposure while preserving highlight detail.' :
        'Consider balanced exposure with readable subjects and controlled highlights.';
    return [pacing, lighting, 'Use only general filmmaking techniques. Preserve the current project’s story, character identity, wardrobe, location, composition and chosen aspect ratio. Do not copy the source video’s scenes or audio.'].join(' ');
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
