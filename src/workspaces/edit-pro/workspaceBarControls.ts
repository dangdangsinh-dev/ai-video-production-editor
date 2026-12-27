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
