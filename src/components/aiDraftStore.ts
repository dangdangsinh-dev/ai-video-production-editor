/** Session-only drafts. No disk, network, or project mutations. */
export type AiDraftField = 'agent-objective' | 'autocut-script' | 'autocut-name' | 'autocut-mode';

export function aiDraftKey(scope: string | null | undefined, field: AiDraftField): string | null {
    return typeof scope === 'string' && scope.trim() ? JSON.stringify([scope, field]) : null;
}

export function createAiDraftStore(maxEntries = 24, maxCharacters = 2_000_000) {
    const drafts = new Map<string, string>();
    let used = 0;
    const remove = (key: string) => {
        const previous = drafts.get(key);
        if (previous !== undefined) used -= previous.length;
        drafts.delete(key);
    };
    return {
        read(scope: string | null | undefined, field: AiDraftField): string | undefined {
            const key = aiDraftKey(scope, field);
            return key === null ? undefined : drafts.get(key);
        },
        write(scope: string | null | undefined, field: AiDraftField, value: string): void {
            const key = aiDraftKey(scope, field);
            if (key === null) return;
            remove(key);
            // Never silently truncate a user's text. Oversize drafts stay in the mounted editor.
            if (maxEntries < 1 || value.length > maxCharacters) return;
            drafts.set(key, value);
            used += value.length;
            while (drafts.size > maxEntries || used > maxCharacters) {
                const oldest = drafts.keys().next().value;
                if (oldest === undefined) break;
                remove(oldest);
            }
        },
    };
}

export const sessionAiDrafts = createAiDraftStore();
