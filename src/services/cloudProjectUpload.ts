import { cloudAssetPath, createCloudAssetGeneration, digestCloudAsset, getCloudAssetDigests, getCloudAssetGeneration, sameCloudAssetDigest, withCloudAssetGeneration, type CloudAssetDigest } from './cloudAssetSnapshot.ts';

export type CloudUploadAssetSnapshot = {
  relativePath: string;
  size: number;
  mtimeMs: number;
  ctimeMs: number;
};

type AssetStat = { exists?: boolean; isFile?: boolean; size?: number; mtimeMs?: number; ctimeMs?: number };

type CloudUploadOptions<TSync> = {
  sync: TSync;
  readManifest: () => Promise<string | null>;
  collectAssetPaths: (raw: string) => string[];
  // Must return only a manifest whose remote revision matches the local baseline.
  readPreviousManifest?: () => Promise<string | null>;
  statAsset: (path: string) => Promise<AssetStat | null | undefined>;
  readAsset: (path: string) => Promise<ArrayBuffer | Uint8Array | null>;
  hashAsset?: (snapshot: CloudUploadAssetSnapshot) => Promise<CloudAssetDigest & { dropboxContentHash?: string }>;
  uploadAssetChunked?: (path: string, snapshot: CloudUploadAssetSnapshot, digest: CloudAssetDigest & { dropboxContentHash?: string }, sync: TSync) => Promise<TSync>;
  uploadAsset: (path: string, data: ArrayBuffer | Uint8Array, sync: TSync) => Promise<TSync>;
  checkpoint?: {
    begin: (fingerprint: string) => Promise<{ generation: string; resumed: boolean }>;
    clear: (generation: string) => Promise<void>;
    probe: (path: string, digest: CloudAssetDigest & { dropboxContentHash?: string }, sync: TSync) => Promise<{ state: 'match' | 'missing' | 'mismatch'; sync: TSync }>;
  };
  uploadManifest: (raw: string, sync: TSync) => Promise<{ sync: TSync }>;
  mergeSync: (raw: string, sync: TSync) => string;
  saveManifest: (project: Record<string, unknown>, expectedManifest: string, expectedAssetStats: CloudUploadAssetSnapshot[]) => Promise<{ ok?: boolean } | null | undefined>;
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
 * Stage assets in a fresh cloud namespace, then publish the captured manifest.
 * Previously published assets are never overwritten by this transfer. Persist the sync
 * metadata with an optimistic local write rather than overwriting a newer edit.
 */
export async function publishCloudProject<TSync>(options: CloudUploadOptions<TSync>) {
  const raw = await options.readManifest();
  if (!raw) throw new Error('Project file not found.');
  const project = parseManifest(raw);
  const assetPaths = options.collectAssetPaths(raw);
  let generation = createCloudAssetGeneration();
  // Validate all paths even if an existing generation is selected later.
  assetPaths.forEach(path => cloudAssetPath(path, generation));
  const snapshots: CloudUploadAssetSnapshot[] = [];
  for (const path of assetPaths) {
    const stat = await options.statAsset(path);
    if (stat?.exists !== true || stat.isFile !== true ||
      typeof stat.size !== 'number' || !Number.isSafeInteger(stat.size) || stat.size < 0 ||
      typeof stat.mtimeMs !== 'number' || !Number.isFinite(stat.mtimeMs) ||
      typeof stat.ctimeMs !== 'number' || !Number.isFinite(stat.ctimeMs)) {
      throw new Error(`Cannot sync project: referenced asset is missing or unavailable: ${path}`);
    }
    snapshots.push({ relativePath: path, size: stat.size, mtimeMs: stat.mtimeMs, ctimeMs: stat.ctimeMs });
  }
  const verifyAsset = async (snapshot: CloudUploadAssetSnapshot) => {
    const stat = await options.statAsset(snapshot.relativePath);
    if (stat?.exists !== true || stat.isFile !== true || stat.size !== snapshot.size ||
      stat.mtimeMs !== snapshot.mtimeMs || stat.ctimeMs !== snapshot.ctimeMs) {
      throw new Error(`Local project asset changed during upload: ${snapshot.relativePath}; the remote manifest was not published. Retry after reviewing changes.`);
    }
  };
  const readVerifiedAsset = async (snapshot: CloudUploadAssetSnapshot) => {
    const path = snapshot.relativePath;
    await verifyAsset(snapshot);
    const data = await options.readAsset(path);
    if (!data) throw new Error(`Cannot sync project: referenced asset became unavailable: ${path}`);
    if (data.byteLength !== snapshot.size) {
      throw new Error(`Local project asset changed during upload: ${path}; the remote manifest was not published.`);
    }
    await verifyAsset(snapshot);
    return data;
  };

  let nextSync = options.sync;
  let reused = false;
  let digests: CloudAssetDigest[] = [];
  const previousRaw = await options.readPreviousManifest?.();
  if (previousRaw) {
    const previous = parseManifest(previousRaw);
    const previousGeneration = getCloudAssetGeneration(previous);
    const previousDigests = getCloudAssetDigests(previous);
    if (previousGeneration && previousDigests && previousDigests.size === snapshots.length &&
        snapshots.every(snapshot => previousDigests.get(snapshot.relativePath)?.size === snapshot.size)) {
      for (const snapshot of snapshots) {
        let digest: CloudAssetDigest;
        if (options.hashAsset) {
          await verifyAsset(snapshot);
          digest = await options.hashAsset(snapshot);
          if (!digest || digest.relativePath !== snapshot.relativePath || digest.size !== snapshot.size ||
              typeof digest.sha256 !== 'string' || !/^[0-9a-f]{64}$/.test(digest.sha256)) {
            throw new Error(`Invalid desktop asset digest: ${snapshot.relativePath}`);
          }
          await verifyAsset(snapshot);
        } else {
          digest = await digestCloudAsset(snapshot.relativePath, await readVerifiedAsset(snapshot));
        }
        digests.push({ relativePath: digest.relativePath, size: digest.size, sha256: digest.sha256 });
        if (!sameCloudAssetDigest(digest, previousDigests.get(snapshot.relativePath))) break;
      }
      if (digests.length === snapshots.length &&
          digests.every(digest => sameCloudAssetDigest(digest, previousDigests.get(digest.relativePath)))) {
        generation = previousGeneration;
        reused = true;
      }
    }
  }

  let checkpointActive = false;
  if (!reused && options.checkpoint && options.hashAsset) {
    const checkpoint = options.checkpoint;
    const fingerprint = (await digestCloudAsset('checkpoint', new TextEncoder().encode(JSON.stringify([raw, snapshots])))).sha256;
    const selected = await checkpoint.begin(fingerprint);
    generation = selected.generation;
    checkpointActive = true;
    digests = [];
    for (let i = 0; i < snapshots.length; i++) {
      const snapshot = snapshots[i], remotePath = cloudAssetPath(snapshot.relativePath, generation);
      await verifyAsset(snapshot);
      const digest = await options.hashAsset(snapshot);
      if (!digest || digest.relativePath !== snapshot.relativePath || digest.size !== snapshot.size ||
          !/^[0-9a-f]{64}$/.test(digest.sha256) ||
          (digest.dropboxContentHash !== undefined && !/^[0-9a-f]{64}$/.test(digest.dropboxContentHash))) {
        throw new Error('Invalid desktop checkpoint asset digest.');
      }
      await verifyAsset(snapshot);
      options.onProgress?.(i + 1, snapshots.length);
      const rejectMismatch = async () => {
        await checkpoint.clear(generation);
        throw new Error('Cloud checkpoint asset mismatch; generation retired. Retry with a fresh snapshot.');
      };
      if (selected.resumed) {
        const existing = await checkpoint.probe(remotePath, digest, nextSync);
        nextSync = existing.sync;
        if (existing.state === 'mismatch') await rejectMismatch();
        if (existing.state === 'match') {
          digests.push({ relativePath: digest.relativePath, size: digest.size, sha256: digest.sha256 });
          continue;
        }
      }
      if (options.uploadAssetChunked && snapshot.size >= 8 * 1024 * 1024) {
        nextSync = await options.uploadAssetChunked(remotePath, snapshot, digest, nextSync);
      } else {
        const data = await readVerifiedAsset(snapshot);
        if (!sameCloudAssetDigest(await digestCloudAsset(snapshot.relativePath, data), digest)) throw new Error('Local asset changed after checkpoint hash.');
        nextSync = await options.uploadAsset(remotePath, data, nextSync);
      }
      const uploaded = await checkpoint.probe(remotePath, digest, nextSync);
      nextSync = uploaded.sync;
      if (uploaded.state === 'mismatch') await rejectMismatch();
      if (uploaded.state !== 'match') throw new Error('Cloud checkpoint asset upload not confirmed.');
      digests.push({ relativePath: digest.relativePath, size: digest.size, sha256: digest.sha256 });
    }
  } else if (!reused) {
    digests = [];
    for (let i = 0; i < assetPaths.length; i++) {
      const snapshot = snapshots[i];
      if (options.uploadAssetChunked && options.hashAsset && snapshot.size >= 8 * 1024 * 1024) {
        await verifyAsset(snapshot);
        const digest = await options.hashAsset(snapshot);
        if (!digest || digest.relativePath !== snapshot.relativePath || digest.size !== snapshot.size ||
            typeof digest.sha256 !== 'string' || !/^[0-9a-f]{64}$/.test(digest.sha256) ||
            (digest.dropboxContentHash !== undefined && !/^[0-9a-f]{64}$/.test(digest.dropboxContentHash))) {
          throw new Error(`Invalid desktop chunked asset digest: ${snapshot.relativePath}`);
        }
        await verifyAsset(snapshot);
        options.onProgress?.(i + 1, assetPaths.length);
        nextSync = await options.uploadAssetChunked(cloudAssetPath(assetPaths[i], generation), snapshot, digest, nextSync);
        digests.push({ relativePath: digest.relativePath, size: digest.size, sha256: digest.sha256 });
      } else {
        const data = await readVerifiedAsset(snapshot);
        digests.push(await digestCloudAsset(assetPaths[i], data));
        options.onProgress?.(i + 1, assetPaths.length);
        nextSync = await options.uploadAsset(cloudAssetPath(assetPaths[i], generation), data, nextSync);
      }
    }
  }
  const remoteManifest = withCloudAssetGeneration(project, generation, digests);
  for (const snapshot of snapshots) await verifyAsset(snapshot);
  // This is a pre-publication check, not a remote conditional write. The
  // atomic local precondition below also protects edits during publication.
  if (await options.readManifest() !== raw) {
    throw new Error('Local project changed during upload; the remote manifest was not published. Retry after reviewing changes.');
  }
  // Retire before publication: a later retry must never write into a potentially published generation.
  if (checkpointActive) await options.checkpoint!.clear(generation);
  const published = await options.uploadManifest(remoteManifest, nextSync);
  nextSync = published.sync;
  try {
    const merged = parseManifest(options.mergeSync(raw, nextSync));
    const saved = await options.saveManifest(merged, raw, snapshots);
    if (!saved?.ok) throw new Error('Desktop storage did not confirm the update.');
  } catch (error) {
    const reason = error instanceof Error ? error.message : String(error);
    throw new Error(`Cloud manifest was published, but local sync metadata was not saved: ${reason}`);
  }
  return { sync: nextSync, assetCount: assetPaths.length, reusedAssetSnapshot: reused };
}
