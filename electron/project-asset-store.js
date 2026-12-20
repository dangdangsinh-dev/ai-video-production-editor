const { randomUUID } = require('node:crypto');
const path = require('node:path');

const writeProjectAssetAtomic = async ({ fs, targetPath, data, encoding }) => {
  if (!fs || !targetPath) {
    throw new Error('Filesystem and project asset path are required.');
  }
  const directory = path.dirname(targetPath);
  await fs.mkdir(directory, { recursive: true });
  const tempPath = path.join(
    directory,
    `.${path.basename(targetPath)}.${process.pid}.${randomUUID()}.tmp`,
  );

  try {
    if (typeof data === 'string') {
      await fs.writeFile(tempPath, data, { encoding: encoding || 'utf8', flag: 'wx' });
    } else {
      await fs.writeFile(tempPath, data, { flag: 'wx' });
    }
    await fs.rename(tempPath, targetPath);
  } finally {
    await fs.unlink(tempPath).catch((error) => {
      if (!error || error.code !== 'ENOENT') throw error;
    });
  }
};

module.exports = { writeProjectAssetAtomic };
