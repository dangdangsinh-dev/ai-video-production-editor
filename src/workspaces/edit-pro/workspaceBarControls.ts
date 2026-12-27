/** Keyboard navigation for the workspace panel menu; no DOM side effects. */
export function nextWorkspaceMenuIndex(index: number, count: number, key: string): number | undefined {
    if (!Number.isInteger(count) || count <= 0) return undefined;
    const valid = Number.isInteger(index) && index >= 0 && index < count;
    if (key === 'Home') return 0;
    if (key === 'End') return count - 1;
    if (key === 'ArrowDown') return valid ? (index + 1) % count : 0;
    if (key === 'ArrowUp') return valid ? (index - 1 + count) % count : count - 1;
    return undefined;
}

/** A viewport-clamped menu rectangle, independent of dock overflow. */
export type PanelMenuPlacement = { left: number; top: number; width: number; maxHeight: number };
export function placePanelMenu(
    anchor: { left: number; top: number; bottom: number },
    contentHeight: number,
    viewportWidth: number,
    viewportHeight: number,
    preferredWidth = 252,
): PanelMenuPlacement {
    const vw = Number.isFinite(viewportWidth) ? Math.max(0, viewportWidth) : 0;
    const vh = Number.isFinite(viewportHeight) ? Math.max(0, viewportHeight) : 0;
    const margin = Math.min(8, vw / 2, vh / 2);
    const gap = 4;
    const width = Math.min(Math.max(0, Number.isFinite(preferredWidth) ? preferredWidth : 252), vw - 2 * margin);
    const height = Math.max(1, Number.isFinite(contentHeight) ? contentHeight : 1);
    const clampX = (value: number) => Math.max(margin, Math.min(vw - margin - width, Number.isFinite(value) ? value : margin));
    const topEdge = Math.max(margin, Math.min(vh - margin, Number.isFinite(anchor.top) ? anchor.top : margin));
    const bottomEdge = Math.max(margin, Math.min(vh - margin, Number.isFinite(anchor.bottom) ? anchor.bottom : topEdge));
    const below = Math.max(0, vh - margin - bottomEdge - gap);
    const above = Math.max(0, topEdge - margin - gap);
    // If neither side has room for a usable item, allow a viewport overlay.
    if (Math.max(above, below) < Math.min(40, height)) {
        return { left: clampX(anchor.left), top: margin, width, maxHeight: Math.max(0, vh - 2 * margin) };
    }
    const showAbove = below < height && above > below;
    const maxHeight = showAbove ? above : below;
    const top = showAbove ? topEdge - gap - Math.min(height, maxHeight) : bottomEdge + gap;
    return { left: clampX(anchor.left), top, width, maxHeight };
}
