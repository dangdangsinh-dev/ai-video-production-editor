const { createHash } = require('node:crypto');

const CHUNK_BYTES = 256 * 1024;
const ASSET_RANGE_MAX = 4 * 1024 * 1024;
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
    const dropboxHash = createHash('sha256');
    let blockHash = createHash('sha256');
    const buffer = Buffer.allocUnsafe(Math.min(CHUNK_BYTES, expected.size));
    let offset = 0;
    while (offset < expected.size) {
      const length = Math.min(buffer.length, expected.size - offset, ASSET_RANGE_MAX - (offset % ASSET_RANGE_MAX));
      const { bytesRead } = await handle.read(buffer, 0, length, offset);
      if (!Number.isInteger(bytesRead) || bytesRead <= 0 || bytesRead > length) throw changed();
      const bytes = buffer.subarray(0, bytesRead);
      hash.update(bytes);
      blockHash.update(bytes);
      offset += bytesRead;
      if (offset % ASSET_RANGE_MAX === 0 || offset === expected.size) {
        dropboxHash.update(blockHash.digest());
        blockHash = createHash('sha256');
      }
    }
    const final = await handle.stat();
    const currentPath = await fs.lstat(targetPath);
    if (!matches(final, expected) || !matches(currentPath, expected) ||
        currentPath.dev !== initial.dev || currentPath.ino !== initial.ino) throw changed();
    return { size: expected.size, sha256: hash.digest('hex'), dropboxContentHash: dropboxHash.digest('hex') };
  } finally {
    await handle.close();
  }
}

/** Read exactly one bounded range, refusing changes to the captured file. */
async function readProjectAssetRange({ fs, targetPath, expected, offset, length }) {
  if (!expected || !Number.isSafeInteger(expected.size) || expected.size < 0 ||
      !Number.isFinite(expected.mtimeMs) || !Number.isFinite(expected.ctimeMs) ||
      !Number.isSafeInteger(offset) || offset < 0 || !Number.isSafeInteger(length) ||
      length <= 0 || length > ASSET_RANGE_MAX || offset > expected.size - length) {
    throw new Error('Invalid project asset range or precondition.');
  }
  const changed = () => new Error('Project asset changed while reading range.');
  const before = await fs.lstat(targetPath);
  if (!matches(before, expected)) throw changed();
  const handle = await fs.open(targetPath, 'r');
  try {
    const initial = await handle.stat();
    if (!matches(initial, expected) || initial.dev !== before.dev || initial.ino !== before.ino) throw changed();
    const data = Buffer.allocUnsafe(length);
    let read = 0;
    while (read < length) {
      const { bytesRead } = await handle.read(data, read, length - read, offset + read);
      if (!Number.isInteger(bytesRead) || bytesRead <= 0 || bytesRead > length - read) throw changed();
      read += bytesRead;
    }
    const final = await handle.stat();
    const current = await fs.lstat(targetPath);
    if (!matches(final, expected) || !matches(current, expected) ||
        current.dev !== initial.dev || current.ino !== initial.ino) throw changed();
    return data;
  } finally { await handle.close(); }
}

module.exports = { hashProjectAssetFile, readProjectAssetRange, CHUNK_BYTES, ASSET_RANGE_MAX };
