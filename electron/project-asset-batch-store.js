const { randomUUID } = require('node:crypto');
const path = require('node:path');

const missing = (error) => error && error.code === 'ENOENT';

const writeProjectAssetsBatch = async ({ fs, assets }) => {
  if (!fs || !Array.isArray(assets)) {
    throw new Error('Filesystem and prepared project assets are required.');
  }
  if (assets.length === 0) return { written: 0, rollback: 'not-needed' };

  const entries = [];
  for (const asset of assets) {
    const directory = path.dirname(asset.targetPath);
    await fs.mkdir(directory, { recursive: true });
    const suffix = `${process.pid}.${randomUUID()}`;
    const stagedPath = path.join(directory, `.${path.basename(asset.targetPath)}.${suffix}.stage`);
    const backupPath = path.join(directory, `.${path.basename(asset.targetPath)}.${suffix}.backup`);
    let previous = null;
    try {
      previous = await fs.lstat(asset.targetPath);
    } catch (error) {
      if (!missing(error)) throw error;
    }
    if (previous && (!previous.isFile() || previous.isSymbolicLink())) {
      throw new Error(`Project asset target is not a regular file: ${asset.targetPath}`);
    }
    entries.push({ ...asset, stagedPath, backupPath, hadOriginal: Boolean(previous), staged: false, backedUp: false, installed: false });
  }

  try {
    for (const entry of entries) {
      if (typeof entry.data === 'string') {
        await fs.writeFile(entry.stagedPath, entry.data, { encoding: entry.encoding || 'utf8', flag: 'wx' });
      } else {
        await fs.writeFile(entry.stagedPath, entry.data, { flag: 'wx' });
      }
      entry.staged = true;
    }

    try {
      for (const entry of entries) {
        if (entry.hadOriginal) {
          await fs.rename(entry.targetPath, entry.backupPath);
          entry.backedUp = true;
        }
        await fs.rename(entry.stagedPath, entry.targetPath);
        entry.staged = false;
        entry.installed = true;
      }
    } catch (commitError) {
      const rollbackErrors = [];
      for (const entry of [...entries].reverse()) {
        try {
          if (entry.installed) await fs.unlink(entry.targetPath);
          if (entry.backedUp) await fs.rename(entry.backupPath, entry.targetPath);
        } catch (error) {
          rollbackErrors.push(error);
        }
      }
      if (rollbackErrors.length) {
        throw new AggregateError([commitError, ...rollbackErrors], 'Project asset commit failed and rollback was incomplete.');
      }
      throw commitError;
    }

    const cleanupErrors = [];
    for (const entry of entries) {
      if (entry.hadOriginal) {
        try {
          await fs.unlink(entry.backupPath);
        } catch (error) {
          if (!missing(error)) cleanupErrors.push(error);
        }
      }
    }
    if (cleanupErrors.length) {
      return { written: entries.length, rollback: 'not-required', cleanupWarnings: cleanupErrors.map((error) => error.message) };
    }
    return { written: entries.length, rollback: 'not-required' };
  } finally {
    for (const entry of entries) {
      if (entry.staged) {
        await fs.unlink(entry.stagedPath).catch((error) => {
          if (!missing(error)) throw error;
        });
      }
    }
  }
};

module.exports = { writeProjectAssetsBatch };
