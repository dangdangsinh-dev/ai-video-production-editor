const FIELD = 'cloudAssetSnapshot';
const ROOT = '__creative_studio_cloud_assets_v1';
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;

/** Snapshot IDs are created locally, never derived from user-controlled names. */
export function createCloudAssetGeneration(): string {
  return globalThis.crypto.randomUUID();
}

/** A missing descriptor denotes a legacy manifest; malformed ones fail closed. */
export function getCloudAssetGeneration(project: Record<string, unknown>): string | null {
  if (!Object.hasOwn(project, FIELD)) return null;
  const descriptor = project[FIELD];
  if (!descriptor || typeof descriptor !== 'object' || Array.isArray(descriptor)) {
    throw new Error('Invalid cloud asset snapshot descriptor.');
  }
  const { version, generation } = descriptor as Record<string, unknown>;
  if (version !== 1 || typeof generation !== 'string' || !UUID.test(generation)) {
    throw new Error('Unsupported or invalid cloud asset snapshot descriptor.');
  }
  return generation;
}

export function cloudAssetPath(relativePath: string, generation: string | null): string {
  if (generation === null) return relativePath;
  if (!UUID.test(generation)) throw new Error('Invalid cloud asset snapshot generation.');
  if (!relativePath || /[\\:\u0000]/.test(relativePath) ||
      relativePath.split('/').some(part => !part || part === '.' || part === '..')) {
    throw new Error('Invalid cloud asset relative path.');
  }
  return `${ROOT}_${generation}/${relativePath}`;
}

export type CloudAssetDigest = { relativePath: string; size: number; sha256: string };

export async function digestCloudAsset(relativePath: string, data: ArrayBuffer | Uint8Array): Promise<CloudAssetDigest> {
  const bytes = data instanceof ArrayBuffer ? data : data.buffer instanceof ArrayBuffer
    ? new Uint8Array(data.buffer, data.byteOffset, data.byteLength)
    : new Uint8Array(data);
  const digest = new Uint8Array(await globalThis.crypto.subtle.digest('SHA-256', bytes));
  return { relativePath, size: data.byteLength, sha256: Array.from(digest, byte => byte.toString(16).padStart(2, '0')).join('') };
}

/** Optional digest index preserves compatibility with earlier v1 snapshots. */
export function getCloudAssetDigests(project: Record<string, unknown>): Map<string, CloudAssetDigest> | null {
  const generation = getCloudAssetGeneration(project);
  if (!generation) return null;
  const descriptor = project[FIELD] as Record<string, unknown>;
  if (!Object.hasOwn(descriptor, 'assets')) return null;
  if (!Array.isArray(descriptor.assets)) throw new Error('Invalid cloud asset digest index.');
  const result = new Map<string, CloudAssetDigest>();
  for (const entry of descriptor.assets) {
    if (!entry || typeof entry !== 'object') throw new Error('Invalid cloud asset digest index.');
    const { relativePath, size, sha256 } = entry;
    if (typeof relativePath !== 'string' || typeof size !== 'number' || !Number.isSafeInteger(size) || size < 0 ||
        typeof sha256 !== 'string' || !/^[0-9a-f]{64}$/.test(sha256) || result.has(relativePath)) {
      throw new Error('Invalid cloud asset digest index.');
    }
    cloudAssetPath(relativePath, generation);
    result.set(relativePath, { relativePath, size, sha256 });
  }
  return result;
}

export function sameCloudAssetDigest(a: CloudAssetDigest, b: CloudAssetDigest | undefined): boolean {
  return !!b && a.relativePath === b.relativePath && a.size === b.size && a.sha256 === b.sha256;
}

export function withCloudAssetGeneration(project: Record<string, unknown>, generation: string, assets?: CloudAssetDigest[]): string {
  if (!UUID.test(generation)) throw new Error('Invalid cloud asset snapshot generation.');
  return JSON.stringify({ ...project, [FIELD]: { version: 1, generation, ...(assets ? { assets } : {}) } });
}

export function withoutCloudAssetGeneration(project: Record<string, unknown>): string {
  const local = { ...project };
  delete local[FIELD];
  return JSON.stringify(local);
}
