const { randomUUID } = require('node:crypto');
const path = require('node:path');
const { normalizeProjectRelativePath } = require('./project-path-security');

const createProjectRootRegistry = ({ fs, registryFile }) => {
  const roots = new Set();
  let persistenceQueue = Promise.resolve();

  const canonicalDirectory = async (directoryPath) => {
    if (typeof directoryPath !== 'string' || !path.isAbsolute(directoryPath)) {
      throw new Error('Project directory must be an absolute path.');
    }
    const canonical = await fs.realpath(directoryPath);
    const info = await fs.lstat(canonical);
    if (!info.isDirectory() || info.isSymbolicLink()) {
      throw new Error('Project directory must be a real directory.');
    }
    return canonical;
  };

  const syncDirectory = async (directory) => {
    // Node does not expose a portable directory-fsync API on Windows.
    // Atomic rename remains in place there, without a power-loss durability guarantee.
    if (process.platform === 'win32') return;
    const handle = await fs.open(directory, 'r');
    try {
      await handle.sync();
    } finally {
      await handle.close();
    }
  };

  const persist = async (nextRoots) => {
    await fs.mkdir(path.dirname(registryFile), { recursive: true });
    const temp = `${registryFile}.${process.pid}.${randomUUID()}.tmp`;
    try {
      const handle = await fs.open(temp, 'wx', 0o600);
      try {
        await handle.writeFile(JSON.stringify([...nextRoots].sort(), null, 2), { encoding: 'utf8' });
        await handle.sync();
      } finally {
        await handle.close();
      }
      await fs.rename(temp, registryFile);
      await syncDirectory(path.dirname(registryFile));
    } finally {
      await fs.unlink(temp).catch((error) => {
        if (!error || error.code !== 'ENOENT') throw error;
      });
    }
  };

  const enqueuePersistence = (operation) => {
    const current = persistenceQueue.catch(() => undefined).then(operation);
    persistenceQueue = current;
    return current;
  };

  const load = async () => {
    try {
      const parsed = JSON.parse(await fs.readFile(registryFile, 'utf8'));
      if (!Array.isArray(parsed)) return;
      for (const candidate of parsed) {
        try {
          roots.add(await canonicalDirectory(candidate));
        } catch (_error) {
          // Stale or inaccessible folders are ignored; they can be reselected.
        }
      }
    } catch (error) {
      if (error && error.code === 'ENOENT') return;
      if (error instanceof SyntaxError) {
        // A corrupt local approval file must never prevent the editor from starting.
        // Fail closed: no folders are trusted until the user selects them again.
        roots.clear();
        return;
      }
      throw error;
    }
  };

  const approve = async (directoryPath) => {
    const canonical = await canonicalDirectory(directoryPath);
    return enqueuePersistence(async () => {
      if (!roots.has(canonical)) {
        const nextRoots = new Set(roots);
        nextRoots.add(canonical);
        await persist(nextRoots);
        roots.clear();
        for (const root of nextRoots) roots.add(root);
      }
      return canonical;
    });
  };

  const requireApproved = async (directoryPath) => {
    const canonical = await canonicalDirectory(directoryPath);
    if (!roots.has(canonical)) {
      throw new Error('This project folder has not been approved. Select it using the project folder picker first.');
    }
    return canonical;
  };

  const requireApprovedFile = async (filePath) => {
    if (typeof filePath !== 'string' || !path.isAbsolute(filePath)) {
      throw new Error('File path must be absolute.');
    }
    const candidate = path.resolve(filePath);
    for (const root of roots) {
      const relative = path.relative(root, candidate);
      if (relative === '' || relative === '..' || relative.startsWith('..' + path.sep) || path.isAbsolute(relative)) {
        continue;
      }

      // Reuse the same reserved-name policy as project-relative IPC paths.
      // Walk the caller-supplied path with lstat rather than realpath first:
      // realpath would hide whether an intermediate component was a symlink.
      const segments = normalizeProjectRelativePath(relative.split(path.sep).join('/'));
      let current = root;
      for (let index = 0; index < segments.length; index += 1) {
        current = path.join(current, segments[index]);
        const info = await fs.lstat(current);
        if (info.isSymbolicLink()) {
          throw new Error('Symbolic links are not allowed in approved project file paths.');
        }
        const isLast = index === segments.length - 1;
        if (!isLast && !info.isDirectory()) {
          throw new Error('Approved project file parent is not a directory.');
        }
        if (isLast && !info.isFile()) {
          throw new Error('Only regular files are allowed.');
        }
      }
      return candidate;
    }
    throw new Error('File is outside all approved project folders.');
  };

  const listApprovedRoots = () => [...roots];

  return { load, approve, requireApproved, requireApprovedFile, listApprovedRoots };
};

module.exports = { createProjectRootRegistry };
