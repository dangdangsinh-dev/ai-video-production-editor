import { cloudAssetPath, digestCloudAsset, getCloudAssetDigests, getCloudAssetGeneration, sameCloudAssetDigest, withoutCloudAssetGeneration } from './cloudAssetSnapshot.ts';

export type CloudRestoreAsset =
  | { relativePath: string; data: Uint8Array; encoding?: 'utf8' }
  | { relativePath: string; sourceRelativePath: string; sourceSize: number; sourceSha256: string };

export type CloudRestoreAssetPrecondition = {
  relativePath: string;
  expectedData: Uint8Array | null;
};

export type CloudRestoreAssetDigestPrecondition = {
  relativePath: string; size: number; mtimeMs: number; ctimeMs: number; sha256: string;
};
type AssetStat = { exists?: boolean; isFile?: boolean; size?: number; mtimeMs?: number; ctimeMs?: number };

export const CLOUD_RESTORE_BUFFER_BUDGET = 256 * 1024 * 1024;
type CloudRestoreOptions<TSync> = {
  content: string;
  sync: TSync;
  localManifest: string | null;
  mergeSync: (raw: string, sync: TSync) => string;
  collectAssetPaths: (raw: string) => string[];
  downloadAsset: (path: string, sync: TSync, maxBytes?: number) => Promise<{ sync: TSync; data: Uint8Array | ArrayBuffer }>;
  downloadStagedAsset?: (path: string, sync: TSync, expected: { size: number; sha256: string }) => Promise<{ sync: TSync; sourceRelativePath: string; sourceSize: number; sourceSha256: string }>;
  statLocalAsset: (path: string) => Promise<AssetStat | null | undefined>;
  hashLocalAsset?: (snapshot: Omit<CloudRestoreAssetDigestPrecondition, 'sha256'>) => Promise<{ relativePath: string; size: number; sha256: string }>;
  maxBufferedBytes?: number;
  readLocalAsset: (path: string) => Promise<Uint8Array | ArrayBuffer | null>;
  saveProject: (project: Record<string, unknown>, assets: CloudRestoreAsset[], expectedAssets: CloudRestoreAssetPrecondition[], expectedAssetDigests: CloudRestoreAssetDigestPrecondition[]) => Promise<{ ok?: boolean } | null | undefined>;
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
    statLocalAsset, readLocalAsset, saveProject, onProgress, hashLocalAsset, maxBufferedBytes, downloadStagedAsset,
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
  if (maxBufferedBytes !== undefined && (!Number.isSafeInteger(maxBufferedBytes) || maxBufferedBytes < 0)) throw new Error('Invalid cloud restore memory budget.');
  const limit = maxBufferedBytes ?? Number.POSITIVE_INFINITY;
  let buffered = 0;
  const assertBudget = (bytes: number) => {
    if (!Number.isSafeInteger(bytes) || bytes < 0 || bytes > limit) {
      throw new Error('Cloud restore exceeds the safe in-memory buffer budget. No local restore was committed; disk-backed restore is required for these assets.');
    }
  };
  if (localManifest) {
    const data = new TextEncoder().encode(localManifest);
    buffered += data.byteLength;
    assertBudget(buffered);
    transactionAssets.push({ relativePath: `conflicts/project_conflict_${conflictStamp}.json`, data });
  }

  // Determine which local files can be retained before allocating any large buffers.
  const expectedAssets: CloudRestoreAssetPrecondition[] = [];
  const expectedAssetDigests: CloudRestoreAssetDigestPrecondition[] = [];
  const changed: Array<{ index: number; stat: AssetStat; backupDigest?: CloudRestoreAssetDigestPrecondition }> = [];
  let estimated = buffered;
  for (let index = 0; index < assetPaths.length; index++) {
    const path = assetPaths[index];
    const stat = await statLocalAsset(path);
    if (typeof stat?.exists !== 'boolean') {
      throw new Error(`Cannot safely replace local asset because its status could not be verified: ${path}`);
    }
    const remoteDigest = digests?.get(path);
    let backupDigest: CloudRestoreAssetDigestPrecondition | undefined;
    if (hashLocalAsset && stat.exists && stat.isFile === true &&
        typeof stat.size === 'number' && Number.isSafeInteger(stat.size) && stat.size >= 0 &&
        typeof stat.mtimeMs === 'number' && Number.isFinite(stat.mtimeMs) &&
        typeof stat.ctimeMs === 'number' && Number.isFinite(stat.ctimeMs)) {
      const expected = { relativePath: path, size: stat.size, mtimeMs: stat.mtimeMs, ctimeMs: stat.ctimeMs };
      const actual = await hashLocalAsset(expected);
      if (!actual || actual.relativePath !== path || actual.size !== stat.size ||
          typeof actual.sha256 !== 'string' || !/^[0-9a-f]{64}$/.test(actual.sha256)) {
        throw new Error(`Invalid local asset digest: ${path}`);
      }
      const verified = { ...expected, sha256: actual.sha256 };
      if (sameCloudAssetDigest(actual, remoteDigest)) {
        expectedAssetDigests.push(verified);
        continue;
      }
      backupDigest = verified;
    }
    if (stat.exists && !backupDigest && maxBufferedBytes !== undefined) {
      if (stat.isFile !== true || typeof stat.size !== 'number' || !Number.isSafeInteger(stat.size) || stat.size < 0) {
        throw new Error(`Cannot verify local backup size: ${path}`);
      }
      estimated += stat.size;
    }
    if (remoteDigest && !downloadStagedAsset) estimated += remoteDigest.size;
    assertBudget(estimated);
    changed.push({ index, stat, backupDigest });
  }

  // Capture backups only for files that must actually be replaced.
  for (const { index, stat, backupDigest } of changed) {
    const path = assetPaths[index];
    if (backupDigest) {
      expectedAssetDigests.push(backupDigest);
      transactionAssets.push({
        relativePath: `conflicts/assets_${conflictStamp}/${path}`,
        sourceRelativePath: path, sourceSize: backupDigest.size, sourceSha256: backupDigest.sha256,
      });
    } else if (stat.exists) {
      const localData = await readLocalAsset(path);
      if (!localData) throw new Error(`Cannot safely replace local asset because its backup could not be read: ${path}`);
      buffered += localData.byteLength;
      assertBudget(buffered);
      const snapshot = localData instanceof Uint8Array ? new Uint8Array(localData) : new Uint8Array(localData.slice(0));
      expectedAssets.push({ relativePath: path, expectedData: snapshot });
      transactionAssets.push({ relativePath: `conflicts/assets_${conflictStamp}/${path}`, data: snapshot });
    } else {
      expectedAssets.push({ relativePath: path, expectedData: null });
    }
  }

  let nextSync = sync;
  for (let changedIndex = 0; changedIndex < changed.length; changedIndex++) {
    const { index } = changed[changedIndex];
    const path = assetPaths[index];
    onProgress?.(changedIndex + 1, changed.length);
    const expected = digests?.get(path);
    if (expected && downloadStagedAsset) {
      const staged = await downloadStagedAsset(remotePaths[index], nextSync, expected);
      if (!staged.sourceRelativePath || staged.sourceSize !== expected.size || staged.sourceSha256 !== expected.sha256) {
        throw new Error(`Cloud staging descriptor did not match asset: ${path}`);
      }
      nextSync = staged.sync;
      transactionAssets.push({
        relativePath: path, sourceRelativePath: staged.sourceRelativePath,
        sourceSize: staged.sourceSize, sourceSha256: staged.sourceSha256,
      });
      continue;
    }
    const remoteAsset = await downloadAsset(remotePaths[index], nextSync, maxBufferedBytes === undefined ? undefined : limit - buffered);
    nextSync = remoteAsset.sync;
    buffered += remoteAsset.data.byteLength;
    assertBudget(buffered);
    const data = new Uint8Array(remoteAsset.data);
    if (digests && !sameCloudAssetDigest(await digestCloudAsset(path, data), digests.get(path))) {
      throw new Error(`Cloud asset integrity check failed: ${path}. Local project was not changed.`);
    }
    transactionAssets.push({ relativePath: path, data });
  }

  const result = await saveProject(project, transactionAssets, expectedAssets, expectedAssetDigests);
  if (!result?.ok) {
    throw new Error('Cloud project restore was not confirmed by desktop storage.');
  }
  return { sync: nextSync, project, assetCount: assetPaths.length };
}
