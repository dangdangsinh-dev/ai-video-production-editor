const path = require('node:path');

const RESERVED_PROJECT_FILES = new Set([
  'project.json',
  'project.backup.json',
  'project.json.tmp',
]);

const prepareProjectAssetWrites = async ({ assets, resolveTargetPath, platform = process.platform }) => {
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
    if (typeof asset.data !== 'string' && !Buffer.isBuffer(asset.data) && !ArrayBuffer.isView(asset.data) && !(asset.data instanceof ArrayBuffer)) {
      throw new Error(`Project asset at index ${index} has an unsupported data payload.`);
    }

    const portableRelativePath = asset.relativePath.replace(/\\/g, '/');
    const basename = path.posix.basename(portableRelativePath).toLowerCase();
    if (RESERVED_PROJECT_FILES.has(basename)) {
      throw new Error(`Project asset path is reserved: ${asset.relativePath}`);
    }

    const targetPath = await resolveTargetPath(asset.relativePath);
    const normalizedPath = path.resolve(targetPath);
    const duplicateKey = platform === 'win32' || platform === 'darwin'
      ? normalizedPath.toLowerCase()
      : normalizedPath;
    if (seen.has(duplicateKey)) {
      throw new Error(`Duplicate project asset path: ${asset.relativePath}`);
    }
    for (const previousPath of resolvedTargets) {
      const relativeFromPrevious = path.relative(previousPath, duplicateKey);
      const relativeFromCurrent = path.relative(duplicateKey, previousPath);
      const previousIsParent = relativeFromPrevious !== '' && relativeFromPrevious !== '..'
        && !relativeFromPrevious.startsWith('..' + path.sep) && !path.isAbsolute(relativeFromPrevious);
      const currentIsParent = relativeFromCurrent !== '' && relativeFromCurrent !== '..'
        && !relativeFromCurrent.startsWith('..' + path.sep) && !path.isAbsolute(relativeFromCurrent);
      if (previousIsParent || currentIsParent) {
        throw new Error(`Conflicting project asset paths: ${asset.relativePath}`);
      }
    }
    seen.add(duplicateKey);
    resolvedTargets.push(duplicateKey);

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
