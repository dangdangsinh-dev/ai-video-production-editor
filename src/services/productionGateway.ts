/** Selected-model media gateway. Catalog membership is not a quota guarantee. */
export type MediaAction = 'generateContent' | 'predict' | 'predictLongRunning';
export type CatalogModel = { name?: string; supportedActions?: readonly string[] };
export type ModelCatalog = () => Promise<AsyncIterable<CatalogModel>>;

export function mediaFailure(error: unknown): 'unavailable' | 'zero-quota' | 'rate-limit' | 'permission' | 'other' {
    const message = error instanceof Error ? error.message : String(error ?? '');
    if (/429|RESOURCE_EXHAUSTED/i.test(message)) {
        return /\blimit\s*[:=]\s*0\b|["'](?:quotaLimit|quotaValue|limit)["']\s*:\s*["']?0\b/i.test(message) ? 'zero-quota' : 'rate-limit';
    }
    if (/404|NOT_FOUND|not supported for/i.test(message)) return 'unavailable';
    if (/403|401|PERMISSION_DENIED|UNAUTHENTICATED/i.test(message)) return 'permission';
    return 'other';
}

export async function inspectMediaModel(catalog: ModelCatalog, model: string, action: MediaAction): Promise<'listed' | 'unavailable' | 'unknown'> {
    try {
        const models = await catalog();
        const normalized = model.replace(/^models\//, '');
        for await (const entry of models) {
            if (entry.name?.replace(/^models\//, '') !== normalized) continue;
            return !entry.supportedActions?.length || entry.supportedActions.includes(action) ? 'listed' : 'unavailable';
        }
        return 'unavailable';
    } catch {
        // A catalog outage or missing list permission does not prove a generation model is unavailable.
        return 'unknown';
    }
}

export function mediaFailureMessage(model: string, failure: ReturnType<typeof mediaFailure>): string {
    const hint = 'Chọn mô hình khác có quyền truy cập, hoặc nhập ảnh/video đã tạo bên ngoài. Không tự chuyển sang nhà cung cấp khác.';
    switch (failure) {
        case 'unavailable': return `Gemini (${model}): mô hình hoặc phương thức API không khả dụng (404). ${hint}`;
        case 'zero-quota': return `Gemini (${model}): hạn mức API bằng 0 (429). Chờ không khắc phục được hạn mức bằng 0. ${hint}`;
        case 'rate-limit': return `Gemini (${model}): đã đạt hạn mức (429). Kiểm tra hạn mức rồi thử lại, hoặc nhập tệp bên ngoài.`;
        case 'permission': return `Gemini (${model}): không có quyền truy cập API. Kiểm tra cài đặt khóa API; không gửi khóa vào chat. ${hint}`;
        default: return `Gemini (${model}): yêu cầu tạo nội dung thất bại. Kiểm tra kết nối hoặc nhập tệp bên ngoài.`;
    }
}

/** No automatic retries of potentially billable media generation and no implicit provider/model changes. */
export async function runSelectedMedia<T>(catalog: ModelCatalog, model: string, action: MediaAction, generate: () => Promise<T>): Promise<T> {
    const status = await inspectMediaModel(catalog, model, action);
    if (status === 'unavailable') throw new Error(mediaFailureMessage(model, 'unavailable'));
    try {
        return await generate();
    } catch (error) {
        throw new Error(mediaFailureMessage(model, mediaFailure(error)));
    }
}
