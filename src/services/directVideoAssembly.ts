import { externalClipMime } from './externalFilming.ts';

/** Direct import does not require a storyboard or a cloud provider. */
export function orderDirectVideos<T extends Pick<File, 'name' | 'type' | 'size'>>(files: readonly T[]): T[] {
    if (!files.length || files.length > 30) throw new Error('Chọn từ 1 đến 30 video.');
    const seen = new Set<string>();
    let bytes = 0;
    for (const file of files) {
        externalClipMime(file);
        const key = file.name.normalize('NFC').toLowerCase();
        if (seen.has(key)) throw new Error('Tên video bị trùng: ' + file.name + '. Hãy đổi tên để xác định thứ tự.');
        seen.add(key);
        bytes += file.size;
    }
    if (bytes > 500 * 1024 * 1024) throw new Error('Tổng dung lượng tối đa 500 MiB mỗi đợt.');
    const collator = new Intl.Collator('vi', { numeric: true, sensitivity: 'base' });
    return [...files].sort((a,b) => collator.compare(a.name,b.name) || (a.name < b.name ? -1 : a.name > b.name ? 1 : 0));
}
