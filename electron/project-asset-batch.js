const path = require('node:path');

const RESERVED_PROJECT_FILES = new Set([
  'project.json',
  'project.backup.json',
  'project.json.tmp',
]);

const prepareProjectAssetWrites = async ({ assets, resolveTargetPath, resolveSourcePath = resolveTargetPath, platform = process.platform }) => {
  if (assets === undefined) return [];
  if (!Array.isArray(assets)) {
    throw new Error('Project assets must be provided as an array.');
  }
  if (typeof resolveTargetPath !== 'function') {
    throw new Error('A project asset path resolver is required.');
  }

  const seen = new Set();
  const resolvedTargets = [];
  const writes = [];

  for (const [index, asset] of assets.entries()) {
    if (!asset || typeof asset !== 'object' || Array.isArray(asset)) {
      throw new Error(`Invalid project asset at index ${index}.`);
    }
    if (typeof asset.relativePath !== 'string' || !asset.relativePath.trim()) {
      throw new Error(`Project asset at index ${index} is missing a relative path.`);
    }
    if (asset.relativePath.includes('\0')) {
      throw new Error(`Project asset at index ${index} contains an invalid path.`);
    }
    const fileBacked = asset.sourceRelativePath !== undefined;
    if (fileBacked ? (asset.data !== undefined || typeof asset.sourceRelativePath !== 'string' || !asset.sourceRelativePath.trim() ||
        !Number.isSafeInteger(asset.sourceSize) || asset.sourceSize < 0 || typeof asset.sourceSha256 !== 'string' || !/^[0-9a-f]{64}$/.test(asset.sourceSha256))
        : (typeof asset.data !== 'string' && !Buffer.isBuffer(asset.data) && !ArrayBuffer.isView(asset.data) && !(asset.data instanceof ArrayBuffer))) {
      throw new Error(`Project asset at index ${index} has an unsupported data payload.`);
    }

    const portableRelativePath = asset.relativePath.replace(/\\/g, '/');
    const basename = path.posix.basename(portableRelativePath).toLowerCase();
    if (RESERVED_PROJECT_FILES.has(basename)) {
      throw new Error(`Project asset path is reserved: ${asset.relativePath}`);
    }

    const targetPath = await resolveTargetPath(asset.relativePath);
    const normalizedPath = path.resolve(targetPath).replace(/\\/g, '/');
    const duplicateKey = platform === 'win32' || platform === 'darwin'
      ? normalizedPath.toLowerCase()
      : normalizedPath;
    const isPathWithin = (parent, child) => child.startsWith(parent.endsWith('/') ? parent : `${parent}/`);
    if (seen.has(duplicateKey)) {
      throw new Error(`Duplicate project asset path: ${asset.relativePath}`);
    }
    for (const previousPath of resolvedTargets) {
      if (isPathWithin(previousPath, duplicateKey) || isPathWithin(duplicateKey, previousPath)) {
        throw new Error(`Conflicting project asset paths: ${asset.relativePath}`);
      }
    }
    seen.add(duplicateKey);
    resolvedTargets.push(duplicateKey);

    if (fileBacked) {
      const sourceBase = path.posix.basename(asset.sourceRelativePath.replace(/\\/g, '/')).toLowerCase();
      if (RESERVED_PROJECT_FILES.has(sourceBase)) throw new Error('Project asset source is reserved.');
      const sourcePath = await resolveSourcePath(asset.sourceRelativePath);
      const sourceNormalized = path.resolve(sourcePath).replace(/\\/g, '/');
      if ((platform === 'win32' || platform === 'darwin' ? sourceNormalized.toLowerCase() : sourceNormalized) === duplicateKey) {
        throw new Error('Project asset source equals its target.');
      }
      writes.push({ targetPath, sourcePath, sourceSize: asset.sourceSize, sourceSha256: asset.sourceSha256 });
      continue;
    }

    const data = typeof asset.data === 'string'
      ? asset.data
      : Buffer.from(asset.data.buffer || asset.data, asset.data.byteOffset || 0, asset.data.byteLength);
    writes.push({
      targetPath,
      data,
      encoding: typeof asset.data === 'string' ? (asset.encoding || 'utf8') : undefined,
    });
  }

  return writes;
};

module.exports = { prepareProjectAssetWrites };
