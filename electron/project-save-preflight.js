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

module.exports = { prepareProjectSave, assertProjectManifestUnchanged };
