const path = require('path');

const isReservedProjectPathSegment = (segment) => {
  const normalized = segment.toLowerCase();
  return normalized === '.creative-studio-operation.lock' ||
    normalized === '.creative-studio-transaction.json' ||
    normalized.startsWith('..creative-studio-transaction.json.') ||
    normalized.startsWith('.creative-studio-operation.lock.pending.') ||
    normalized.startsWith('.creative-studio-stale-lock') ||
    normalized.startsWith('.creative-studio-cloud-stage-');
};

const isWithinRoot = (root, target) => {
  const relative = path.relative(root, target);
  return relative === '' || (!relative.startsWith('..' + path.sep) && relative !== '..' && !path.isAbsolute(relative));
};

const normalizeProjectRelativePath = (value) => {
  if (typeof value !== 'string' || value.length === 0 || value.includes('\0')) {
    throw new Error('A non-empty project-relative path is required.');
  }
  const normalized = value.replace(/\\/g, '/');
  if (normalized.startsWith('/') || /^[a-zA-Z]:/.test(normalized) || normalized.startsWith('//')) {
    throw new Error('Absolute paths are not allowed inside a project.');
  }
  const segments = normalized.split('/');
  if (segments.some((segment) => !segment || segment === '.' || segment === '..')) {
    throw new Error('Project paths cannot contain empty, dot, or parent segments.');
  }
  if (segments.some(isReservedProjectPathSegment)) {
    throw new Error('Project paths cannot access Creative Studio internal files.');
  }
  return segments;
};

const resolveProjectPath = async (rootPath, relativePath, {
  fs,
  createParents = false,
  allowRoot = false,
} = {}) => {
  if (!fs) throw new Error('Filesystem adapter is required.');
  if (typeof rootPath !== 'string' || !path.isAbsolute(rootPath)) {
    throw new Error('Project root must be an absolute path.');
  }

  const root = await fs.realpath(rootPath);
  const rootInfo = await fs.lstat(root);
  if (!rootInfo.isDirectory() || rootInfo.isSymbolicLink()) {
    throw new Error('Project root must be a real directory.');
  }

  const segments = allowRoot && (relativePath === '' || relativePath === '.') ? [] : normalizeProjectRelativePath(relativePath);
  const target = path.resolve(root, ...segments);
  if (!isWithinRoot(root, target)) throw new Error('Project path escapes its root.');

  let current = root;
  for (let index = 0; index < segments.length; index += 1) {
    current = path.join(current, segments[index]);
    const isLast = index === segments.length - 1;
    try {
      const info = await fs.lstat(current);
      if (info.isSymbolicLink()) throw new Error('Symbolic links are not allowed in project paths.');
      if (!isLast && !info.isDirectory()) throw new Error('A project path parent is not a directory.');
    } catch (error) {
      if (!error || error.code !== 'ENOENT') throw error;
      if (createParents && !isLast) {
        await fs.mkdir(current);
        const createdInfo = await fs.lstat(current);
        if (createdInfo.isSymbolicLink() || !createdInfo.isDirectory()) {
          throw new Error('Could not safely create a project directory.');
        }
      }
    }
  }

  return target;
};


const resolveProjectPathSync = (rootPath, relativePath, { fs } = {}) => {
  if (!fs) throw new Error('Synchronous filesystem adapter is required.');
  if (typeof rootPath !== 'string' || !path.isAbsolute(rootPath)) {
    throw new Error('Project root must be an absolute path.');
  }
  const root = fs.realpathSync(rootPath);
  const rootInfo = fs.lstatSync(root);
  if (!rootInfo.isDirectory() || rootInfo.isSymbolicLink()) {
    throw new Error('Project root must be a real directory.');
  }
  const segments = normalizeProjectRelativePath(relativePath);
  const target = path.resolve(root, ...segments);
  if (!isWithinRoot(root, target)) throw new Error('Project path escapes its root.');
  let current = root;
  for (const segment of segments) {
    current = path.join(current, segment);
    let info;
    try {
      info = fs.lstatSync(current);
    } catch (error) {
      if (error && error.code === 'ENOENT') {
        throw new Error('Project media file does not exist.');
      }
      throw error;
    }
    if (info.isSymbolicLink()) throw new Error('Symbolic links are not allowed in project paths.');
  }
  if (!fs.statSync(target).isFile()) throw new Error('Project media path must be a regular file.');
  return target;
};

module.exports = { isWithinRoot, normalizeProjectRelativePath, resolveProjectPath, resolveProjectPathSync };
