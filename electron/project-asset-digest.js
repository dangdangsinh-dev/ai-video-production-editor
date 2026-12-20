const { createHash } = require('node:crypto');

const CHUNK_BYTES = 256 * 1024;
const matches = (stat, expected) => stat.isFile() &&
  stat.size === expected.size && stat.mtimeMs === expected.mtimeMs && stat.ctimeMs === expected.ctimeMs;

/** Hash a validated project path with bounded memory and verify its original stat. */
async function hashProjectAssetFile({ fs, targetPath, expected }) {
  if (!expected || !Number.isSafeInteger(expected.size) || expected.size < 0 ||
      !Number.isFinite(expected.mtimeMs) || !Number.isFinite(expected.ctimeMs)) {
    throw new Error('Invalid project asset hash precondition.');
  }
  const changed = () => new Error('Project asset changed while hashing.');
  const beforeOpen = await fs.lstat(targetPath);
  if (!matches(beforeOpen, expected)) throw changed();
  const handle = await fs.open(targetPath, 'r');
  try {
    const initial = await handle.stat();
    if (!matches(initial, expected) || initial.dev !== beforeOpen.dev || initial.ino !== beforeOpen.ino) throw changed();
    const hash = createHash('sha256');
    const buffer = Buffer.allocUnsafe(Math.min(CHUNK_BYTES, expected.size));
    let offset = 0;
    while (offset < expected.size) {
      const length = Math.min(buffer.length, expected.size - offset);
      const { bytesRead } = await handle.read(buffer, 0, length, offset);
      if (!Number.isInteger(bytesRead) || bytesRead <= 0 || bytesRead > length) throw changed();
      hash.update(buffer.subarray(0, bytesRead));
      offset += bytesRead;
    }
    const final = await handle.stat();
    const currentPath = await fs.lstat(targetPath);
    if (!matches(final, expected) || !matches(currentPath, expected) ||
        currentPath.dev !== initial.dev || currentPath.ino !== initial.ino) throw changed();
    return { size: expected.size, sha256: hash.digest('hex') };
  } finally {
    await handle.close();
  }
}

module.exports = { hashProjectAssetFile, CHUNK_BYTES };
