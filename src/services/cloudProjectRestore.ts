import { cloudAssetPath, digestCloudAsset, getCloudAssetDigests, getCloudAssetGeneration, sameCloudAssetDigest, withoutCloudAssetGeneration } from './cloudAssetSnapshot.ts';

export type CloudRestoreAsset = {
  relativePath: string;
  data: Uint8Array;
  encoding?: 'utf8';
};

export type CloudRestoreAssetPrecondition = {
  relativePath: string;
  expectedData: Uint8Array | null;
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
  saveProject: (project: Record<string, unknown>, assets: CloudRestoreAsset[], expectedAssets: CloudRestoreAssetPrecondition[]) => Promise<{ ok?: boolean } | null | undefined>;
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
  const parseManifest = (raw: string): Record<string, unknown> => {
    let parsed: unknown;
    try {
      parsed = JSON.parse(raw);
    } catch {
      throw new Error('Cloud project manifest is not valid JSON; local project was not changed.');
    }
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
      throw new Error('Cloud project manifest must be a JSON object; local project was not changed.');
    }
    return parsed as Record<string, unknown>;
  };

  // Validate both the remote input and the metadata merger's output. A merger
  // must not accidentally turn a malformed manifest into a valid-looking one.
  const remoteProject = parseManifest(content);
  const generation = getCloudAssetGeneration(remoteProject);
  const localContent = generation === null ? content : withoutCloudAssetGeneration(remoteProject);
  const mergedContent = mergeSync(localContent, sync);
  const project = parseManifest(mergedContent);
  const assetPaths = collectAssetPaths(mergedContent);
  const remotePaths = assetPaths.map(path => cloudAssetPath(path, generation));
  const digests = getCloudAssetDigests(remoteProject);
  if (digests && (digests.size !== assetPaths.length || assetPaths.some(path => !digests.has(path)))) {
    throw new Error('Cloud asset digest index does not match the project manifest. Local project was not changed.');
  }
  const transactionAssets: CloudRestoreAsset[] = [];
  if (localManifest) {
    transactionAssets.push({
      relativePath: `conflicts/project_conflict_${conflictStamp}.json`,
      data: new TextEncoder().encode(localManifest),
    });
  }

  // Snapshot every overwrite target before any asset download starts. The
  // desktop checks these exact bytes (or absence) again under its write lock.
  const expectedAssets: CloudRestoreAssetPrecondition[] = [];
  for (const path of assetPaths) {
    const stat = await statLocalAsset(path);
    if (typeof stat?.exists !== 'boolean') {
      throw new Error(`Cannot safely replace local asset because its status could not be verified: ${path}`);
    }
    if (stat.exists) {
      const localData = await readLocalAsset(path);
      if (!localData) {
        throw new Error(`Cannot safely replace local asset because its backup could not be read: ${path}`);
      }
      const snapshot = localData instanceof Uint8Array
        ? new Uint8Array(localData)
        : new Uint8Array(localData.slice(0));
      expectedAssets.push({ relativePath: path, expectedData: snapshot });
      transactionAssets.push({
        relativePath: `conflicts/assets_${conflictStamp}/${path}`,
        data: snapshot,
      });
    } else {
      expectedAssets.push({ relativePath: path, expectedData: null });
    }
  }

  let nextSync = sync;
  for (let index = 0; index < assetPaths.length; index += 1) {
    const path = assetPaths[index];
    onProgress?.(index + 1, assetPaths.length);
    const remoteAsset = await downloadAsset(remotePaths[index], nextSync);
    nextSync = remoteAsset.sync;
    const data = new Uint8Array(remoteAsset.data);
    if (digests && !sameCloudAssetDigest(await digestCloudAsset(path, data), digests.get(path))) {
      throw new Error(`Cloud asset integrity check failed: ${path}. Local project was not changed.`);
    }
    transactionAssets.push({ relativePath: path, data });
  }

  const result = await saveProject(project, transactionAssets, expectedAssets);
  if (!result?.ok) {
    throw new Error('Cloud project restore was not confirmed by desktop storage.');
  }
  return { sync: nextSync, project, assetCount: assetPaths.length };
}
