/** Planning guard for the external filming handoff, not a provider billing meter. */
export type ProductionCostMode = 'free' | 'mixed' | 'paid';
export type ProductionCostPreferences = { mode: ProductionCostMode; budget: string };
export const COST_PREFERENCES_KEY = 'creative-studio.external-filming.cost.v1';

export function normalizeCostPreferences(value: unknown): ProductionCostPreferences {
    if (!value || typeof value !== 'object') return {mode:'free', budget:''};
    const input = value as Record<string, unknown>;
    return {
        mode: input.mode === 'mixed' || input.mode === 'paid' ? input.mode : 'free',
        budget: typeof input.budget === 'string' && euroCents(input.budget) !== null ? input.budget : '',
    };
}

export function euroCents(value: string): number | null {
    const clean = value.trim().replace(',', '.');
    if (!/^\d{1,6}(?:\.\d{1,2})?$/.test(clean)) return null;
    const [whole, fraction = ''] = clean.split('.');
    return Number(whole) * 100 + Number(fraction.padEnd(2, '0'));
}

export function assessProductionCost(mode: ProductionCostMode, kind: 'free' | 'paid', budget: string, estimate: string, jobs: number) {
    if (!Number.isSafeInteger(jobs) || jobs < 1 || jobs > 10000) return {allowed:false, reason:'Số lượt tạo không hợp lệ.', total:null};
    if (kind === 'free') return mode === 'paid'
        ? {allowed:false, reason:'Chế độ này yêu cầu chọn phương án trả phí.', total:null}
        : {allowed:true, reason:'Chỉ tiếp tục nếu tài khoản vẫn còn lượt không mất phí.', total:0};
    if (mode === 'free') return {allowed:false, reason:'Chế độ miễn phí không cho phép phương án trả phí.', total:null};
    const limit = euroCents(budget), unit = euroCents(estimate);
    if (limit === null || limit <= 0 || unit === null || unit <= 0) return {allowed:false, reason:'Nhập ngân sách và giá dự kiến mỗi lượt từ nhà cung cấp.', total:null};
    const total = unit * jobs;
    return total > limit
        ? {allowed:false, reason:'Chi phí dự kiến vượt ngân sách đã nhập.', total}
        : {allowed:true, reason:'Chi phí dự kiến nằm trong ngân sách. Cần xác nhận trước khi tạo.', total};
}

export const euroLabel = (cents: number) => (cents / 100).toFixed(2) + ' €';
