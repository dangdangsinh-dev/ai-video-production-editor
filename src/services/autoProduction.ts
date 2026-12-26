/** Free-first assembly: no provider calls, no remote generation and no replacement of a timeline. */
export type ProductionShot = { shot: number; sceneNumber?: number; sceneShotNumber?: number; description?: string; imageUrl?: string; startFrameUrl?: string; videoUrl?: string };
export function productionReadiness(shots: readonly ProductionShot[], timelineCount: number) {
    const total = shots.length;
    const frameCount = shots.filter(shot => !!(shot.imageUrl?.trim() || shot.startFrameUrl?.trim())).length;
    const missing = shots.filter(shot => !shot.videoUrl?.trim()).map(shot => shot.shot);
    const duplicate = new Set(shots.map(shot => shot.shot)).size !== total;
    const state = timelineCount > 0 ? 'existing-timeline' : duplicate ? 'invalid-shots' : !total ? 'needs-storyboard' : missing.length ? 'needs-video' : 'ready';
    return { total, frameCount, videoCount: total - missing.length, missing, state };
}
export function productionShotSignature(shots: readonly ProductionShot[]) {
    return JSON.stringify(shots.map(shot => [shot.shot, shot.sceneNumber, shot.sceneShotNumber, shot.videoUrl]));
}
export async function inspectProductionVideos<T extends ProductionShot, M>(
    shots: readonly T[], read: (url: string) => Promise<M>, current: () => boolean, progress: (done: number, total: number) => void,
): Promise<Array<{ shot: T; metadata: M }>> {
    if (productionReadiness(shots, 0).state !== 'ready') throw new Error('Dữ liệu cảnh chưa đầy đủ hoặc bị trùng.');
    const ordered = [...shots].sort((a,b) => {
        const scene = (s: T) => Number.isFinite(s.sceneNumber) ? Number(s.sceneNumber) : Infinity;
        const order = (s: T) => Number.isFinite(s.sceneShotNumber) ? Number(s.sceneShotNumber) : s.shot;
        return scene(a)-scene(b) || order(a)-order(b) || a.shot-b.shot;
    });
    const output: Array<{ shot: T; metadata: M }> = [];
    for (const shot of ordered) {
        if (!current()) throw new Error('Đã dừng kiểm tra; Timeline chưa thay đổi.');
        let metadata: M;
        try { metadata = await read(shot.videoUrl!); }
        catch (error) { throw new Error('Cảnh ' + shot.shot + ': ' + (error instanceof Error ? error.message : String(error))); }
        if (!current()) throw new Error('Dữ liệu đã thay đổi hoặc đã dừng; Timeline chưa thay đổi.');
        output.push({ shot, metadata });
        progress(output.length, ordered.length);
    }
    return output;
}
