import React, { useEffect, useRef, useState } from 'react';
import { assessProductionCost, COST_PREFERENCES_KEY, euroLabel, normalizeCostPreferences, type ProductionCostMode } from '../services/productionCostPolicy';

function readPreferences() {
    try { return normalizeCostPreferences(JSON.parse(localStorage.getItem(COST_PREFERENCES_KEY) || 'null')); }
    catch { return normalizeCostPreferences(null); }
}
export function useProductionCostControls() {
    const [prefs, setPrefs] = useState(readPreferences);
    const sender = useRef<object>({});
    const [mixedKind, setMixedKind] = useState<'free' | 'paid'>('free');
    const [estimate, setEstimate] = useState('');
    useEffect(() => {
        const sync = (event: Event) => {
            const detail = (event as CustomEvent<{sender:object; modeChanged:boolean}>).detail;
            if (detail?.sender === sender.current) return;
            setPrefs(readPreferences());
            if (detail?.modeChanged !== false) { setMixedKind('free'); setEstimate(''); }
        };
        const storage = (event: StorageEvent) => { if (event.key === COST_PREFERENCES_KEY || event.key === null) sync(event); };
        window.addEventListener('creative-studio-cost-preferences', sync);
        window.addEventListener('storage', storage);
        return () => { window.removeEventListener('creative-studio-cost-preferences', sync); window.removeEventListener('storage', storage); };
    }, []);
    const change = (next: typeof prefs) => {
        try {
            localStorage.setItem(COST_PREFERENCES_KEY, JSON.stringify(next));
            window.dispatchEvent(new CustomEvent('creative-studio-cost-preferences', {detail:{sender:sender.current,modeChanged:true}}));
        } catch { /* The current session still works without storage. */ }
        setPrefs(next);
    };
    const mode = prefs.mode;
    const kind = mode === 'paid' ? 'paid' : mode === 'free' ? 'free' : mixedKind;
    return {
        mode, kind, budget: prefs.budget, estimate,
        setMode: (value: ProductionCostMode) => { change({...prefs, mode:value}); setMixedKind('free'); setEstimate(''); },
        setKind: (value: 'free' | 'paid') => { setMixedKind(value); setEstimate(''); },
        setBudget: (budget: string) => {
            // Keep partial input in memory; persist only valid values.
            setPrefs({...prefs,budget});
            try {
                localStorage.setItem(COST_PREFERENCES_KEY, JSON.stringify(normalizeCostPreferences({...prefs,budget})));
                window.dispatchEvent(new CustomEvent('creative-studio-cost-preferences', {detail:{sender:sender.current,modeChanged:false}}));
            } catch {}
        },
        setEstimate,
    };
}
export type CostControls = ReturnType<typeof useProductionCostControls>;

export function ProductionCostControls({cost, busy, jobs}: {cost:CostControls; busy:boolean; jobs:number}) {
    const result = assessProductionCost(cost.mode, cost.kind, cost.budget, cost.estimate, jobs);
    return <section className="space-y-2 border rounded-lg p-2">
        <label className="flex flex-wrap items-center gap-2">Chi phí AI tạo video
            <select className="app-input" value={cost.mode} disabled={busy} onChange={e=>cost.setMode(e.target.value as ProductionCostMode)}>
                <option value="free">Chỉ miễn phí</option><option value="mixed">Miễn phí + trả phí</option><option value="paid">Trả phí</option>
            </select>
        </label>
        {cost.mode === 'mixed' && <label className="flex flex-wrap items-center gap-2">Lượt tạo hiện tại
            <select className="app-input" value={cost.kind} disabled={busy} onChange={e=>cost.setKind(e.target.value as 'free'|'paid')}>
                <option value="free">Lượt miễn phí</option><option value="paid">Lượt trả phí</option>
            </select>
        </label>}
        {cost.kind === 'paid' && <div className="flex flex-wrap gap-2">
            <label>Ngân sách dự kiến (€) <input className="app-input w-24" inputMode="decimal" value={cost.budget} disabled={busy} onChange={e=>cost.setBudget(e.target.value)} placeholder="2,00"/></label>
            <label>Giá báo mỗi lượt (€) <input className="app-input w-24" inputMode="decimal" value={cost.estimate} disabled={busy} onChange={e=>cost.setEstimate(e.target.value)} placeholder="0,20"/></label>
        </div>}
        <p className="text-xs" role="status">{result.total !== null ? 'Dự kiến '+jobs+' lượt: '+euroLabel(result.total)+'. ' : ''}{result.reason}</p>
        <p className="text-xs">Dự toán do bạn nhập, chưa xác minh giá hoặc hạn mức. Không phải số dư hay giới hạn thanh toán của dịch vụ. Không tự chuyển sang trả phí; web bên ngoài có điều khoản riêng.</p>
    </section>;
}
export function confirmExternalCost(cost: CostControls, jobs: number): boolean {
    const result = assessProductionCost(cost.mode, cost.kind, cost.budget, cost.estimate, jobs);
    if (!result.allowed) return false;
    return window.confirm(cost.kind === 'free'
        ? 'Xác nhận chỉ sử dụng lượt miễn phí còn lại. Nếu dịch vụ yêu cầu thanh toán, hãy dừng.'
        : 'Dự kiến '+euroLabel(result.total!)+' cho '+jobs+' lượt theo báo giá bạn nhập. Đây không phải giới hạn thanh toán của nhà cung cấp. Bạn đồng ý tiếp tục?');
}
