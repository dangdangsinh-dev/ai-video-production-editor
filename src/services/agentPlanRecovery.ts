import type { EditPlan } from '../types';

export type AgentFailure = 'unavailable' | 'rate-limit' | 'network' | 'server' | 'auth' | 'invalid-response';

export class InvalidAgentResponseError extends Error {
    constructor() {
        super('Invalid editor agent response');
        this.name = 'InvalidAgentResponseError';
    }
}

export function parseAgentPlanResponse(text: unknown): Record<string, unknown> {
    if (typeof text !== 'string' || !text.trim()) throw new InvalidAgentResponseError();
    const trimmed = text.trim();
    const json = trimmed.startsWith('```')
        ? trimmed.replace(/^```(?:json)?/i, '').replace(/```$/i, '').trim()
        : trimmed;
    let value: unknown;
    try {
        value = JSON.parse(json);
    } catch {
        throw new InvalidAgentResponseError();
    }
    if (!value || typeof value !== 'object' || Array.isArray(value)) throw new InvalidAgentResponseError();
    const plan = value as Record<string, unknown>;
    if (typeof plan.summary !== 'string' || !plan.summary.trim()
        || !Array.isArray(plan.findings) || !Array.isArray(plan.operations)) {
        throw new InvalidAgentResponseError();
    }
    return plan;
}

export function classifyAgentFailure(error: unknown): AgentFailure | undefined {
    if (error instanceof InvalidAgentResponseError) return 'invalid-response';
    const value = error && typeof error === 'object' ? error as Record<string, unknown> : {};
    const nested = value.error && typeof value.error === 'object' ? value.error as Record<string, unknown> : {};
    const status = Number(value.status ?? value.statusCode ?? nested.code ?? nested.status);
    const message = [typeof error === 'string' ? error : value.message, value.code, value.name, nested.status, nested.message]
        .filter((entry): entry is string => typeof entry === 'string').join(' ').toLowerCase();
    if (status === 429 || /\b(resource_exhausted|rate.limit(?:ed)?|quota exceeded|too many requests)\b/.test(message)) return 'rate-limit';
    if (status === 401 || status === 403 || /\b(unauthenticated|permission_denied|api.key.invalid|invalid.api.key)\b/.test(message)) return 'auth';
    if (status === 408 || status === 504 || /\b(failed to fetch|fetch failed|networkerror|network error|could not reach|did not answer in time|econnrefused|econnreset|enotfound|etimedout|timed? ?out|timeouterror|deadline_exceeded)\b/.test(message)) return 'network';
    if (status >= 500 && status <= 599 || /\b(service unavailable|internal server error|bad gateway)\b/.test(message)) return 'server';
    return undefined;
}

const warning: Record<AgentFailure, string> = {
    unavailable: 'Chưa cấu hình dịch vụ AI.',
    'rate-limit': 'Dịch vụ AI đã hết hạn mức hoặc đang giới hạn yêu cầu.',
    network: 'Không thể kết nối dịch vụ AI hoặc yêu cầu đã hết thời gian chờ.',
    server: 'Dịch vụ AI đang gặp sự cố.',
    auth: 'Dịch vụ AI từ chối xác thực hoặc quyền truy cập.',
    'invalid-response': 'Dịch vụ AI trả về kế hoạch không hợp lệ.',
};

export function labelLocalPlan(plan: EditPlan, reason: AgentFailure): EditPlan {
    return {
        ...plan,
        source: 'heuristic',
        risks: [
            `${warning[reason]} Đây là đề xuất dự phòng theo cấu trúc timeline, không phải kết quả phân tích nội dung của AI. Hãy xem lại trước khi áp dụng.`,
            ...(plan.risks ?? []),
        ],
    };
}

export async function recoverAgentPlan(
    request: () => Promise<EditPlan | null>,
    fallback: () => EditPlan,
): Promise<EditPlan> {
    let reason: AgentFailure;
    try {
        const result = await request();
        if (result !== null) return result;
        reason = 'unavailable';
    } catch (error) {
        const classified = classifyAgentFailure(error);
        if (!classified) throw error;
        reason = classified;
    }
    // Never retry the provider here: its existing fallback chain owns retries.
    // Unknown/programming errors remain visible instead of being silently hidden.
    return labelLocalPlan(fallback(), reason);
}
