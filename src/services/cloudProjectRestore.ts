export type CloudRestoreAsset = {
  relativePath: string;
  data: Uint8Array;
  encoding?: 'utf8';
};

type CloudRestoreOptions<TSync> = {
  content: string;
  sync: TSync;
  localManifest: string | null;
  mergeSync: (raw: string, sync: TSync) => string;
  collectAssetPaths: (raw: string) => string[];
  downloadAsset: (path: string, sync: TSync) => Promise<{ sync: TSync; data: Uint8Array | ArrayBuffer }>;
  statLocalAsset: (path: string) => Promise<{ exists?: boolean } | null | undefined>;
  readLocalAsset: (path: string) => Promise<Uint8Array | ArrayBuffer | null>;
  saveProject: (project: Record<string, unknown>, assets: CloudRestoreAsset[]) => Promise<{ ok?: boolean } | null | undefined>;
  onProgress?: (completed: number, total: number) => void;
};

/**
 * Prepares a complete cloud restore before committing it through the desktop's
 * journalled project-save transaction. No local write is attempted until every
 * remote asset has downloaded and every overwritten local asset has been backed up.
 */
export async function prepareCloudProjectRestore<TSync>(options: CloudRestoreOptions<TSync>) {
  const {
    content, sync, localManifest, mergeSync, collectAssetPaths, downloadAsset,
    statLocalAsset, readLocalAsset, saveProject, onProgress,
  } = options;
  const conflictStamp = new Date().toISOString().replace(/[:.]/g, '-');
  let mergedContent: string;
  let parsed: unknown;
  try {
    // The sync metadata merger may parse the manifest itself; keep that parse
    // inside the same validation boundary so malformed remote JSON is reported
    // consistently and cannot escape as an implementation-specific SyntaxError.
    mergedContent = mergeSync(content, sync);
    parsed = JSON.parse(mergedContent);
  } catch {
    throw new Error('Cloud project manifest is not valid JSON; local project was not changed.');
  }
  if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
    throw new Error('Cloud project manifest must be a JSON object; local project was not changed.');
  }

  const project = parsed as Record<string, unknown>;
  const assetPaths = collectAssetPaths(mergedContent);
  const transactionAssets: CloudRestoreAsset[] = [];
  if (localManifest) {
    transactionAssets.push({
      relativePath: `conflicts/project_conflict_${conflictStamp}.json`,
      data: new TextEncoder().encode(localManifest),
    });
  }

  let nextSync = sync;
  for (let index = 0; index < assetPaths.length; index += 1) {
    const path = assetPaths[index];
    onProgress?.(index + 1, assetPaths.length);
    const remoteAsset = await downloadAsset(path, nextSync);
    nextSync = remoteAsset.sync;

    const stat = await statLocalAsset(path);
    if (stat?.exists) {
      const localData = await readLocalAsset(path);
      if (!localData) {
        throw new Error(`Cannot safely replace local asset because its backup could not be read: ${path}`);
      }
      transactionAssets.push({
        relativePath: `conflicts/assets_${conflictStamp}/${path}`,
        data: new Uint8Array(localData),
      });
    }
    transactionAssets.push({
      relativePath: path,
      data: new Uint8Array(remoteAsset.data),
    });
  }

  const result = await saveProject(project, transactionAssets);
  if (!result?.ok) {
    throw new Error('Cloud project restore was not confirmed by desktop storage.');
  }
  return { sync: nextSync, project, assetCount: assetPaths.length };
}
