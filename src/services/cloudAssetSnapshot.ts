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

export function withCloudAssetGeneration(project: Record<string, unknown>, generation: string): string {
  if (!UUID.test(generation)) throw new Error('Invalid cloud asset snapshot generation.');
  return JSON.stringify({ ...project, [FIELD]: { version: 1, generation } });
}

export function withoutCloudAssetGeneration(project: Record<string, unknown>): string {
  const local = { ...project };
  delete local[FIELD];
  return JSON.stringify(local);
}
