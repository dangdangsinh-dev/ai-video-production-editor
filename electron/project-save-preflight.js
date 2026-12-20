const { hashProjectAssetFile } = require('./project-asset-digest');

const prepareProjectSave = ({ project, assets, resolveTargetPath }) => {
  if (!project || typeof project !== 'object' || Array.isArray(project)) {
    throw new Error('Project data must be a JSON object.');
  }

  let serializedProject;
  try {
    serializedProject = JSON.stringify(project, null, 2);
  } catch (error) {
    const reason = error instanceof Error ? error.message : String(error);
    throw new Error(`Project data cannot be serialized as JSON: ${reason}`);
  }
  if (typeof serializedProject !== 'string') {
    throw new Error('Project data cannot be serialized as JSON.');
  }

  return { serializedProject, assets, resolveTargetPath };
};

// Optional optimistic concurrency check for cloud restoration. Call only while
// holding the project write lock, before preparing or persisting new assets.
const assertProjectManifestUnchanged = async ({ fs, targetPath, expectedManifest }) => {
  if (expectedManifest === undefined) return;
  if (expectedManifest !== null && typeof expectedManifest !== 'string') {
    throw new Error('Expected project manifest must be a string or null.');
  }
  let currentManifest = null;
  try {
    // Match the renderer's TextDecoder semantics (including UTF-8 BOM).
    currentManifest = new TextDecoder().decode(await fs.readFile(targetPath));
  } catch (error) {
    if (error?.code !== 'ENOENT') throw error;
  }
  if (currentManifest !== expectedManifest) {
    throw new Error('Local project changed during cloud restore. No restore was committed; retry after reviewing local changes.');
  }
};

// Use a fixed-size buffer rather than loading another complete copy of a
// potentially huge video into the main process. Compare every byte, not just
// timestamps or file size. The caller must hold the project write lock.
const ASSET_COMPARE_CHUNK_BYTES = 256 * 1024;
const matchesAssetSnapshot = async ({ fs, targetPath, expectedData }) => {
  let info;
  try {
    info = await fs.lstat(targetPath);
  } catch (error) {
    if (error?.code === 'ENOENT') return expectedData === null;
    throw error;
  }
  if (expectedData === null || !info.isFile() || info.isSymbolicLink()) return false;
  if (info.size !== expectedData.byteLength) return false;

  let handle;
  try {
    handle = await fs.open(targetPath, 'r');
  } catch (error) {
    if (error?.code === 'ENOENT') return false;
    throw error;
  }
  try {
    const openedInfo = await handle.stat();
    if (!openedInfo.isFile() || openedInfo.size !== expectedData.byteLength) return false;
    const buffer = Buffer.allocUnsafe(Math.min(ASSET_COMPARE_CHUNK_BYTES, expectedData.byteLength));
    let offset = 0;
    while (offset < expectedData.byteLength) {
      const length = Math.min(buffer.length, expectedData.byteLength - offset);
      const { bytesRead } = await handle.read(buffer, 0, length, offset);
      if (bytesRead <= 0 ||
          !buffer.subarray(0, bytesRead).equals(expectedData.subarray(offset, offset + bytesRead))) {
        return false;
      }
      offset += bytesRead;
    }
    const finalInfo = await handle.stat();
    return finalInfo.size === expectedData.byteLength &&
      finalInfo.mtimeMs === openedInfo.mtimeMs && finalInfo.ctimeMs === openedInfo.ctimeMs;
  } finally {
    await handle.close();
  }
};

const assertProjectAssetsUnchanged = async ({ fs, expectedAssets, resolveTargetPath }) => {
  if (expectedAssets === undefined) return;
  if (!Array.isArray(expectedAssets)) throw new Error('Expected project assets must be an array.');
  for (const asset of expectedAssets) {
    if (!asset || typeof asset.relativePath !== 'string' ||
      (asset.expectedData !== null && !(asset.expectedData instanceof Uint8Array))) {
      throw new Error('Invalid expected project asset snapshot.');
    }
    const targetPath = await resolveTargetPath(asset.relativePath);
    if (!await matchesAssetSnapshot({ fs, targetPath, expectedData: asset.expectedData })) {
      throw new Error(`Local project asset changed during cloud restore: ${asset.relativePath}. No restore was committed; retry after reviewing local changes.`);
    }
  }
};

// Lightweight upload precondition: no asset bytes are retained in the renderer.
// The project write lock serializes this check with normal desktop writes.
const assertProjectAssetStatsUnchanged = async ({ fs, expectedAssetStats, resolveTargetPath }) => {
  if (expectedAssetStats === undefined) return;
  if (!Array.isArray(expectedAssetStats)) throw new Error('Expected asset stats must be an array.');
  for (const asset of expectedAssetStats) {
    if (!asset || typeof asset.relativePath !== 'string' || !Number.isSafeInteger(asset.size) ||
      asset.size < 0 || !Number.isFinite(asset.mtimeMs) || !Number.isFinite(asset.ctimeMs)) {
      throw new Error('Invalid expected project asset stats.');
    }
    const targetPath = await resolveTargetPath(asset.relativePath);
    let stat;
    try {
      stat = await fs.lstat(targetPath);
    } catch (error) {
      if (error?.code !== 'ENOENT') throw error;
    }
    if (!stat || !stat.isFile() || stat.isSymbolicLink() || stat.size !== asset.size ||
      stat.mtimeMs !== asset.mtimeMs || stat.ctimeMs !== asset.ctimeMs) {
      throw new Error(`Local project asset changed during cloud upload: ${asset.relativePath}; sync metadata was not saved.`);
    }
  }
};

// Re-hash retained local assets under the lock: no copied video buffers or local overwrite.
const assertProjectAssetDigestsUnchanged = async ({ fs, expectedAssetDigests, resolveTargetPath }) => {
  if (expectedAssetDigests === undefined) return;
  if (!Array.isArray(expectedAssetDigests)) throw new Error('Expected asset digests must be an array.');
  for (const expected of expectedAssetDigests) {
    if (!expected || typeof expected.relativePath !== 'string' ||
        typeof expected.sha256 !== 'string' || !/^[0-9a-f]{64}$/.test(expected.sha256)) {
      throw new Error('Invalid expected project asset digest.');
    }
    const targetPath = await resolveTargetPath(expected.relativePath);
    const actual = await hashProjectAssetFile({ fs, targetPath, expected });
    if (actual.sha256 !== expected.sha256) {
      throw new Error(`Local project asset changed during cloud restore: ${expected.relativePath}.`);
    }
  }
};

module.exports = { prepareProjectSave, assertProjectManifestUnchanged, assertProjectAssetsUnchanged, assertProjectAssetStatsUnchanged, assertProjectAssetDigestsUnchanged };
