type CloudUploadOptions<TSync> = {
  sync: TSync;
  readManifest: () => Promise<string | null>;
  collectAssetPaths: (raw: string) => string[];
  statAsset: (path: string) => Promise<{ exists?: boolean } | null | undefined>;
  readAsset: (path: string) => Promise<ArrayBuffer | Uint8Array | null>;
  uploadAsset: (path: string, data: ArrayBuffer | Uint8Array, sync: TSync) => Promise<TSync>;
  uploadManifest: (raw: string, sync: TSync) => Promise<{ sync: TSync }>;
  mergeSync: (raw: string, sync: TSync) => string;
  saveManifest: (project: Record<string, unknown>, expectedManifest: string) => Promise<{ ok?: boolean } | null | undefined>;
  onProgress?: (index: number, total: number) => void;
};

const parseManifest = (raw: string): Record<string, unknown> => {
  const value: unknown = JSON.parse(raw);
  if (!value || typeof value !== 'object' || Array.isArray(value)) {
    throw new Error('Project manifest must be a JSON object.');
  }
  return value as Record<string, unknown>;
};

/**
 * Publish assets one at a time, then the captured manifest. Persist the sync
 * metadata with an optimistic local write rather than overwriting a newer edit.
 */
export async function publishCloudProject<TSync>(options: CloudUploadOptions<TSync>) {
  const raw = await options.readManifest();
  if (!raw) throw new Error('Project file not found.');
  parseManifest(raw);
  const assetPaths = options.collectAssetPaths(raw);
  for (const path of assetPaths) {
    const stat = await options.statAsset(path);
    if (stat?.exists !== true) throw new Error(`Cannot sync project: referenced asset is missing or unavailable: ${path}`);
  }
  let nextSync = options.sync;
  for (let i = 0; i < assetPaths.length; i++) {
    const path = assetPaths[i];
    const data = await options.readAsset(path);
    if (!data) throw new Error(`Cannot sync project: referenced asset became unavailable: ${path}`);
    options.onProgress?.(i + 1, assetPaths.length);
    nextSync = await options.uploadAsset(path, data, nextSync);
  }
  // This is a pre-publication check, not a remote conditional write. The
  // atomic local precondition below also protects edits during publication.
  if (await options.readManifest() !== raw) {
    throw new Error('Local project changed during upload; the remote manifest was not published. Retry after reviewing changes.');
  }
  const published = await options.uploadManifest(raw, nextSync);
  nextSync = published.sync;
  try {
    const merged = parseManifest(options.mergeSync(raw, nextSync));
    const saved = await options.saveManifest(merged, raw);
    if (!saved?.ok) throw new Error('Desktop storage did not confirm the update.');
  } catch (error) {
    const reason = error instanceof Error ? error.message : String(error);
    throw new Error(`Cloud manifest was published, but local sync metadata was not saved: ${reason}`);
  }
  return { sync: nextSync, assetCount: assetPaths.length };
}
