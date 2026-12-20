const { randomUUID } = require('node:crypto');
const path = require('node:path');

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

  const write = async (project) => {
    const payload = JSON.stringify(project, null, 2);
    await writeAtomic(primaryPath, payload);
    await writeAtomic(backupPath, payload);
    return payload;
  };

  return { write };
};

module.exports = { createProjectJsonStore };
