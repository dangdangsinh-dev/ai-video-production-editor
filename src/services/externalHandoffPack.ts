import { buildExternalShotPrompt, externalClipMime, type ExternalShot } from './externalFilming.ts';

export type ShotHandoffImage = { url: string; label: string; kind: 'character'|'outfit'|'environment'|'prop'|'context'|'end-frame' };
export type ShotHandoff = ExternalShot & { aspect: string; label: string; frameUrl?: string; references: ShotHandoffImage[]; dialogue?: string; continuity?: string };
type ImageData = { bytes: Uint8Array; mimeType: string };
export type HandoffEntry = { name: string; data: Uint8Array };
export type HandoffPack = { entries: HandoffEntry[]; warnings: string[]; shotCount: number };
const MAX_BYTES = 150 * 1024 * 1024;
const MAX_IMAGE_BYTES = 20 * 1024 * 1024;
const encoder = new TextEncoder();
const extensions: Record<string, string> = { 'image/png': 'png', 'image/jpeg': 'jpg', 'image/webp': 'webp' };

function shotId(shot: number): string {
    if (!Number.isSafeInteger(shot) || shot <= 0) throw new Error('Số cảnh không hợp lệ.');
    return `shot-${String(shot).padStart(3, '0')}`;
}
function assertUniqueShots(shots: readonly { shot: number }[]) {
    const seen = new Set<number>();
    for (const shot of shots) {
        shotId(shot.shot);
        if (seen.has(shot.shot)) throw new Error(`Trùng số cảnh ${shot.shot}. Hãy sửa storyboard trước.`);
        seen.add(shot.shot);
    }
}
export function buildPackPrompt(shot: ShotHandoff): string {
    return [
        buildExternalShotPrompt(shot, shot.aspect, Boolean(shot.frameUrl)),
        shot.dialogue?.trim() ? `Dialogue (preserve exact words): ${shot.dialogue.trim()}` : '',
        shot.continuity?.trim() ? `Continuity: ${shot.continuity.trim()}` : '',
    ].filter(Boolean).join('\n\n');
}

/** Offline manifest contains only relative paths and human labels, never provider keys, source URLs or file paths. */
export async function buildHandoffPack(
    projectTitle: string,
    shots: ShotHandoff[],
    readImage: (url: string) => Promise<ImageData>,
    progress?: (done: number, total: number) => void,
): Promise<HandoffPack> {
    if (!shots.length) throw new Error('Không có cảnh cần xuất.');
    assertUniqueShots(shots);
    const entries: HandoffEntry[] = [];
    const warnings: string[] = [];
    const cached = new Map<string, string | null>();
    const manifest: Array<{
        shot: number; label: string; aspect: string; promptPath: string; outputName: string;
        storyboard: string | null; references: Array<{ label: string; kind: string; path: string | null }>;
    }> = [];
    let total = 0;
    let assetCounter = 0;
    function put(name: string, data: Uint8Array) {
        total += data.byteLength;
        if (total > MAX_BYTES) throw new Error('Gói cảnh vượt quá 150 MiB. Hãy xuất ít cảnh hơn hoặc dùng ảnh nhỏ hơn.');
        entries.push({name, data});
    }
    const write = (name: string, value: string) => put(name, encoder.encode(value));
    const addImage = async (url: string, label: string, shot: number): Promise<string | null> => {
        if (cached.has(url)) {
            const path = cached.get(url) || null;
            if (!path) warnings.push(`Cảnh ${shot}: thiếu ảnh ${label}.`);
            return path;
        }
        let data: ImageData;
        try {
            data = await readImage(url);
            if (!extensions[data.mimeType] || !data.bytes.length || data.bytes.byteLength > MAX_IMAGE_BYTES) throw new Error('unsupported image');
        } catch {
            cached.set(url, null);
            warnings.push(`Cảnh ${shot}: không xuất được ảnh ${label} (định dạng hoặc dung lượng không phù hợp).`);
            return null;
        }
        const path = `references/ref-${String(++assetCounter).padStart(3, '0')}.${extensions[data.mimeType]}`;
        put(path, data.bytes);
        cached.set(url, path);
        return path;
    };
    for (const shot of shots) {
        const id = shotId(shot.shot);
        const promptPath = `prompts/${id}.txt`;
        const storyboard = shot.frameUrl ? await addImage(shot.frameUrl, 'storyboard', shot.shot) : null;
        if (!shot.frameUrl) warnings.push(`Cảnh ${shot.shot}: chưa có ảnh storyboard.`);
        const referenceFiles = [];
        for (const ref of shot.references) {
            referenceFiles.push({ label: ref.label, kind: ref.kind, path: await addImage(ref.url, ref.label, shot.shot) });
        }
        const instructions = [
            storyboard ? `Storyboard / ảnh mở đầu: ${storyboard}` : 'Chưa có ảnh storyboard trong gói; dùng mô tả văn bản hoặc bổ sung ảnh trước khi tạo.',
            ...referenceFiles.map(ref => `${ref.kind} · ${ref.label}: ${ref.path || 'THIẾU'}`),
        ];
        write(promptPath, [buildPackPrompt({...shot, frameUrl: storyboard || undefined}), '--- ẢNH ĐÍNH KÈM (chọn bằng tay trong công cụ AI) ---', ...instructions, `Lưu video thành: ${id}.mp4 hoặc ${id}.webm`].join('\n\n'));
        manifest.push({ shot: shot.shot, label: shot.label, aspect: shot.aspect, promptPath, outputName: `${id}.mp4`, storyboard, references: referenceFiles });
        progress?.(manifest.length, shots.length);
    }
    write('MANIFEST.json', JSON.stringify({ schema: 1, projectTitle, shots: manifest, warnings }, null, 2));
    write('HUONG-DAN.txt', [
        `DỰ ÁN: ${projectTitle}`, `Số cảnh: ${shots.length}`,
        '1. Mở Muse Free hoặc Flow Free (hoặc công cụ AI khác mà bạn đã có quyền sử dụng).',
        '2. Mở từng tệp trong thư mục prompts. Tải ảnh được liệt kê từ references và dán câu lệnh. Không cần khóa API của Creative Studio.',
        '3. Khi tải video về, đổi tên đúng tên được ghi trong prompt hoặc MANIFEST.json (ví dụ shot-001.mp4).',
        '4. Trong Filming của Creative Studio, chọn Nhập nhiều video và chọn các video đã tạo. Các cảnh đã có video được bỏ qua; nhập riêng từng cảnh nếu muốn thêm phiên bản.',
        'Không tự gửi ảnh hoặc prompt tới dịch vụ nào khi xuất gói. Dùng hạn mức miễn phí tùy tài khoản; không cam kết lượt miễn phí.',
        warnings.length ? 'CẦN KIỂM TRA:\n' + warnings.join('\n') : 'Đã xuất đủ các ảnh được chọn trong gói.',
    ].join('\n\n'));
    return { entries, warnings, shotCount: manifest.length };
}

type NamedFile = Pick<File, 'name'|'type'|'size'>;
export function planBatchVideoImport<T extends NamedFile>(files: T[], shots: readonly {shot: number; videoUrl?: string}[]): { ready: Array<{shot: number; file: T}>; skipped: string[] } {
    assertUniqueShots(shots);
    const byId = new Map(shots.map(s => [s.shot,s]));
    const seen = new Set<number>();
    const ready: Array<{shot: number; file: T}> = [];
    const skipped: string[] = [];
    for (const file of files) {
        const parsed = /^shot-(\d+)\.(mp4|webm)$/i.exec(file.name);
        if (!parsed) throw new Error(`Tên tệp không đúng mẫu shot-001.mp4 / shot-001.webm: ${file.name}`);
        const id = Number(parsed[1]);
        if (!byId.has(id)) throw new Error(`Không tìm thấy cảnh ${id} cho tệp ${file.name}.`);
        if (seen.has(id)) throw new Error(`Có nhiều video cho cảnh ${id}. Chỉ chọn một tệp cho mỗi cảnh.`);
        seen.add(id);
        externalClipMime(file);
        if (byId.get(id)?.videoUrl) skipped.push(`Cảnh ${id} đã có video.`);
        else ready.push({shot: id, file});
    }
    return { ready, skipped };
}
