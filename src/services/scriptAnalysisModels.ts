import type { GoogleGenAI, GenerateContentConfig } from '@google/genai';

/** Use only Gemini text Flash models returned by the account's model catalog. */
export function scriptAnalysisCandidates(available: Iterable<string> | null, preferred: string): string[] {
  const known = [preferred, 'gemini-3-flash-preview', 'gemini-2.5-flash-lite', 'gemini-2.5-flash'];
  const names = available === null ? known : Array.from(available, name => name.replace(/^models\//, ''));
  const eligible = Array.from(new Set(names.filter(name =>
    /^gemini-\d+(?:\.\d+)?-flash(?:-lite)?(?:-(?:preview|latest|\d[\d-]*))*$/i.test(name)
  )));
  const rank = (name: string) => name === preferred ? 0 : /-lite(?:-|$)/.test(name) ? 1 : 2;
  return eligible.sort((a,b) => rank(a) - rank(b) ||
    Number(a.includes('preview')) - Number(b.includes('preview')) ||
    b.localeCompare(a, 'en', { numeric: true })).slice(0, 5);
}

export async function discoverScriptAnalysisModels(ai: GoogleGenAI, preferred: string, discover = true): Promise<string[]> {
  if (!discover) return scriptAnalysisCandidates(null, preferred);
  try {
    const pager = await ai.models.list({ config: { pageSize: 200 } });
    const names: string[] = [];
    for await (const model of pager) {
      const actions = (model as { supportedActions?: string[] }).supportedActions;
      if (model.name && (!actions || actions.includes('generateContent'))) names.push(model.name);
    }
    return scriptAnalysisCandidates(names, preferred);
  } catch {
    // Older SDKs or a key with no catalog access can still try known models.
    return scriptAnalysisCandidates(null, preferred);
  }
}

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : String(error ?? '');
}
export function isZeroQuotaError(error: unknown): boolean {
  const message = errorMessage(error);
  return /429|RESOURCE_EXHAUSTED/i.test(message) && /\blimit\s*[:=]\s*0\b|["'](?:quotaLimit|quotaValue|limit)["']\s*:\s*["']?0\b/i.test(message);
}
/** Only change models for unavailable/zero-entitlement models, not ordinary
 * rate limits. No paid provider switching or repeated calls for exhausted quota. */
export async function runScriptAnalysisModels<T>(candidates: string[], run: (model: string) => Promise<T>): Promise<T> {
  let last: unknown;
  for (const model of candidates) {
    try { return await run(model); }
    catch (error) {
      last = error;
      const message = errorMessage(error);
      if (isZeroQuotaError(error) || /404|NOT_FOUND|not supported for generateContent|503|UNAVAILABLE|overloaded/i.test(message)) continue;
      if (/429|RESOURCE_EXHAUSTED/i.test(message)) {
        throw new Error('Gemini: đã đạt hạn mức API (429). Kiểm tra hạn mức trong Google AI Studio và thử lại sau khi hạn mức được cấp lại.');
      }
      throw error;
    }
  }
  if (last && isZeroQuotaError(last)) throw new Error('Gemini: các mô hình phân tích hiện có hạn mức API bằng 0 (429). Kiểm tra hạn mức trong Google AI Studio.');
  if (last) throw last;
  throw new Error('Gemini: không tìm thấy mô hình Flash hỗ trợ phân tích văn bản. Kiểm tra quyền truy cập mô hình trong Google AI Studio.');
}

/** The first operation in Analyze Script uses the same quota-aware Flash
 * catalog as the reference and scene-wall operations. Keep Gemini Pro out of
 * this path, since a missing Pro entitlement must not block script analysis. */
export async function generateProductionGuidelinesText(ai: GoogleGenAI, preferred: string, content: string, discover = true): Promise<string> {
  const candidates = await discoverScriptAnalysisModels(ai, preferred, discover);
  return runScriptAnalysisModels(candidates, async model => {
    const response = await ai.models.generateContent({ model, contents: content });
    const text = response.text?.trim();
    if (!text) throw new Error('Gemini: không nhận được hướng dẫn sản xuất. Hãy thử lại.');
    return text;
  });
}


/** Storyboard shot planning and reference matching are text/JSON operations.
 * Keep image generation selection and paid-provider routing independent. */
export async function generateStoryboardContent(
  ai: GoogleGenAI, preferred: string, content: string, config: GenerateContentConfig, discover = true
) {
  const candidates = await discoverScriptAnalysisModels(ai, preferred, discover);
  return runScriptAnalysisModels(candidates, model =>
    ai.models.generateContent({ model, contents: content, config })
  );
}
