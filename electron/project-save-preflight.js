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

// Compare byte snapshots, including missing targets, under the write lock.
// A read error other than ENOENT is not permission to overwrite the asset.
const assertProjectAssetsUnchanged = async ({ fs, expectedAssets, resolveTargetPath }) => {
  if (expectedAssets === undefined) return;
  if (!Array.isArray(expectedAssets)) throw new Error('Expected project assets must be an array.');
  for (const asset of expectedAssets) {
    if (!asset || typeof asset.relativePath !== 'string' ||
      (asset.expectedData !== null && !(asset.expectedData instanceof Uint8Array))) {
      throw new Error('Invalid expected project asset snapshot.');
    }
    const targetPath = await resolveTargetPath(asset.relativePath);
    let currentData = null;
    try {
      currentData = await fs.readFile(targetPath);
    } catch (error) {
      if (error?.code !== 'ENOENT') throw error;
    }
    const unchanged = asset.expectedData === null
      ? currentData === null
      : currentData !== null && Buffer.from(currentData.buffer, currentData.byteOffset, currentData.byteLength).equals(asset.expectedData);
    if (!unchanged) {
      throw new Error(`Local project asset changed during cloud restore: ${asset.relativePath}. No restore was committed; retry after reviewing local changes.`);
    }
  }
};

module.exports = { prepareProjectSave, assertProjectManifestUnchanged, assertProjectAssetsUnchanged };
