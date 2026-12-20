const { randomUUID } = require('node:crypto');
const path = require('node:path');

// Serialize writes per project so overlapping saves cannot leave the backup
// older than the primary (or vice versa).
const writeQueues = new Map();

const enqueueProjectWrite = async (key, operation) => {
  const previous = writeQueues.get(key) || Promise.resolve();
  const current = previous.catch(() => {}).then(operation);
  writeQueues.set(key, current);
  try {
    return await current;
  } finally {
    if (writeQueues.get(key) === current) {
      writeQueues.delete(key);
    }
  }
};

const createProjectJsonStore = ({ fs, primaryPath, backupPath }) => {
  if (!fs || !primaryPath || !backupPath) {
    throw new Error('Filesystem and project JSON paths are required.');
  }

  const writeAtomic = async (targetPath, payload) => {
    const tempPath = path.join(
      path.dirname(targetPath),
      `.${path.basename(targetPath)}.${process.pid}.${randomUUID()}.tmp`,
    );
    try {
      await fs.writeFile(tempPath, payload, { encoding: 'utf8', flag: 'wx' });
      await fs.rename(tempPath, targetPath);
    } finally {
      await fs.unlink(tempPath).catch((error) => {
        if (!error || error.code !== 'ENOENT') throw error;
      });
    }
  };

  const writeSerialized = async (payload) => {
    if (typeof payload !== 'string') {
      throw new Error('Serialized project JSON must be a string.');
    }
    return enqueueProjectWrite(primaryPath, async () => {
      await writeAtomic(primaryPath, payload);
      await writeAtomic(backupPath, payload);
      return payload;
    });
  };

  const write = async (project) => {
    const payload = JSON.stringify(project, null, 2);
    return writeSerialized(payload);
  };

  return { write, writeSerialized };
};

module.exports = { createProjectJsonStore };
