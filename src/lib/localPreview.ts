type PreviewLocation = Pick<Location, 'protocol' | 'hostname' | 'port' | 'pathname'>;

/** Available only in an explicitly built preview package, in its dedicated loopback origin. */
export function isLocalPreviewRuntime(enabled: boolean, location?: PreviewLocation): boolean {
    return enabled && !!location && location.protocol === 'http:' &&
        (location.hostname === '127.0.0.1' || location.hostname === 'localhost') &&
        location.port === '8766' && location.pathname === '/local-preview.html';
}

export function isLocalPreview(): boolean {
    return isLocalPreviewRuntime(import.meta.env?.VITE_CREATIVE_LOCAL_PREVIEW === '1',
        typeof window === 'undefined' ? undefined : window.location);
}
