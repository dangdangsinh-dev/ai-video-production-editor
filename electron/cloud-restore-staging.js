const { createHash, randomUUID } = require('node:crypto');
const path = require('node:path');
const { PREFIX } = require('./cloud-stage-ownership');
const MAX_CHUNK = 4 * 1024 * 1024;

/** The caller serializes operations per approved project root. */
function createCloudRestoreStaging({ fs, ownership }) {
  const sessions = new Map();
  const lookup = (root, id) => {
    const entry = sessions.get(id);
    if (!entry || entry.root !== root) throw new Error('Unknown cloud staging session.');
    return entry;
  };
  const same = (stat, entry) => stat.isFile() && !stat.isSymbolicLink() &&
    stat.dev === entry.identity.dev && stat.ino === entry.identity.ino && stat.birthtimeMs === entry.identity.birthtimeMs;

  function validate(size, sha256) {
    if (!Number.isSafeInteger(size) || size < 0 || typeof sha256 !== 'string' || !/^[0-9a-f]{64}$/.test(sha256)) {
      throw new Error('Invalid cloud staging size or digest.');
    }
  }
  async function claimReady(root, size, sha256) {
    validate(size, sha256);
    const claimed = await ownership?.claimReady(root, size, sha256, new Set(sessions.keys()));
    if (!claimed) return null;
    const { id, identity } = claimed, relative = PREFIX + id;
    sessions.set(id, { root, relative, target: path.join(root, relative), handle: null, identity, size, sha256, offset: size, ready: true });
    return { id, sourceRelativePath: relative, sourceSize: size, sourceSha256: sha256 };
  }
  async function claimPartial(root, size, sha256) {
    validate(size, sha256);
    const claimed = await ownership?.claimPartial(root, size, sha256, new Set(sessions.keys()));
    if (!claimed) return null;
    const { id, identity, hash, offset } = claimed, relative = PREFIX + id, target = path.join(root, relative);
    const handle = await fs.open(target, 'r+');
    const entry = { root, relative, target, handle, identity, size, sha256, offset, hash, checkpointOffset: offset, ready: false };
    try {
      const unchanged = stat => same(stat, entry) && stat.size === identity.size &&
        stat.mtimeMs === identity.mtimeMs && stat.ctimeMs === identity.ctimeMs;
      if (!unchanged(await handle.stat()) || !unchanged(await fs.lstat(target))) throw new Error('Cloud checkpoint changed.');
      await handle.truncate(offset);
      await handle.sync();
    } catch (error) { await handle.close(); throw error; }
    sessions.set(id, entry);
    return { id, offset };
  }
  async function begin(root, size, sha256) {
    validate(size, sha256);
    const id = randomUUID(), relative = PREFIX + id, target = path.join(root, relative);
    const handle = await fs.open(target, 'wx', 0o600);
    let identity;
    try { identity = await handle.stat(); }
    catch (error) { await handle.close(); await fs.unlink(target).catch(() => {}); throw error; }
    try { await ownership?.register(root, id, identity); }
    catch (error) {
      await handle.close();
      const current = await fs.lstat(target).catch(() => null);
      if (current && same(current, { identity })) await fs.unlink(target).catch(() => {});
      throw error;
    }
    sessions.set(id, { root, relative, target, handle, identity, size, sha256, offset: 0, checkpointOffset: 0, hash: createHash('sha256'), ready: false });
    return id;
  }

  async function append(root, id, offset, data) {
    const entry = lookup(root, id);
    if (entry.ready || !entry.handle || !Number.isSafeInteger(offset) || offset !== entry.offset ||
        !(data instanceof Uint8Array) || !data.byteLength || data.byteLength > MAX_CHUNK ||
        data.byteLength > entry.size - entry.offset) throw new Error('Invalid cloud staging chunk or offset.');
    let written = 0;
    while (written < data.byteLength) {
      const { bytesWritten } = await entry.handle.write(data, written, data.byteLength - written, offset + written);
      if (!Number.isInteger(bytesWritten) || bytesWritten <= 0 || bytesWritten > data.byteLength - written) {
        throw new Error('Cloud staging write failed.');
      }
      written += bytesWritten;
    }
    entry.hash.update(data);
    entry.offset += data.byteLength;
    if (ownership && entry.offset < entry.size && entry.offset - entry.checkpointOffset >= MAX_CHUNK) {
      await entry.handle.sync();
      await ownership.checkpointPartial(root, id, entry.size, entry.sha256, entry.offset, entry.hash.copy().digest('hex'));
      entry.checkpointOffset = entry.offset;
    }
  }

  async function finish(root, id) {
    const entry = lookup(root, id);
    if (entry.ready || !entry.handle || entry.offset !== entry.size) throw new Error('Cloud staging file is incomplete.');
    await entry.handle.sync();
    const info = await entry.handle.stat();
    const current = await fs.lstat(entry.target);
    if (!same(info, entry) || !same(current, entry) || info.size !== entry.size || current.size !== entry.size ||
        entry.hash.digest('hex') !== entry.sha256) throw new Error('Cloud staging file integrity check failed.');
    await entry.handle.close();
    entry.handle = null;
    await ownership?.markReady(root, id, entry.size, entry.sha256);
    entry.ready = true;
    return { sourceRelativePath: entry.relative, sourceSize: entry.size, sourceSha256: entry.sha256 };
  }

  async function resolve(root, relative) {
    if (typeof relative !== 'string' || !relative.startsWith(PREFIX)) throw new Error('Invalid staging source.');
    const entry = lookup(root, relative.slice(PREFIX.length));
    if (!entry.ready || entry.relative !== relative) throw new Error('Cloud staging source is not finalized.');
    const stat = await fs.lstat(entry.target);
    if (!same(stat, entry) || stat.size !== entry.size) throw new Error('Cloud staging source changed.');
    return entry.target;
  }

  async function discard(root, id) {
    const entry = lookup(root, id);
    if (entry.handle) { await entry.handle.close(); entry.handle = null; }
    try {
      const stat = await fs.lstat(entry.target);
      if (!same(stat, entry)) throw new Error('Cloud staging path was replaced; preserving it.');
      await fs.unlink(entry.target);
    } catch (error) {
      if (error?.code !== 'ENOENT') throw error;
    } finally { sessions.delete(id); }
    await ownership?.remove(id);
  }
  const reapOwned = root => ownership?.reapOwned(root, new Set(sessions.keys())) ?? Promise.resolve({ removed: 0, retained: 0, errors: 0 });
  return { begin, append, finish, claimReady, claimPartial, resolve, discard, reapOwned };
}
module.exports = { createCloudRestoreStaging, PREFIX, MAX_CHUNK };
