const path = require('node:path');
const { createHash, randomUUID } = require('node:crypto');
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const DIGEST = /^[0-9a-f]{64}$/;
const TTL = 24 * 60 * 60 * 1000;

/** Private, per-project/destination generation registry. Caller holds the approved-root lock. */
function createCloudUploadCheckpoint({ fs, directory, now = Date.now }) {
  const active = new Map();
  async function location(root, scope) {
    if (!path.isAbsolute(root) || typeof scope !== 'string' || !scope || scope.length > 4096) throw new Error('Invalid upload checkpoint scope.');
    await fs.mkdir(directory, { recursive: true, mode: 0o700 });
    const stat = await fs.lstat(directory);
    if (!stat.isDirectory() || stat.isSymbolicLink()) throw new Error('Invalid upload checkpoint directory.');
    const key = createHash('sha256').update(JSON.stringify([root, scope])).digest('hex');
    return path.join(directory, key + '.json');
  }
  async function read(file) {
    try {
      const stat = await fs.lstat(file);
      if (!stat.isFile() || stat.isSymbolicLink() || stat.size > 4096) throw new Error('Invalid upload checkpoint file.');
      try { return JSON.parse(await fs.readFile(file, 'utf8')); } catch { return null; }
    } catch (error) { if (error?.code === 'ENOENT') return null; throw error; }
  }
  async function syncDir() {
    if (process.platform === 'win32') return;
    const handle = await fs.open(directory, 'r');
    try { await handle.sync(); } finally { await handle.close(); }
  }
  async function begin(root, scope, fingerprint) {
    if (typeof fingerprint !== 'string' || !DIGEST.test(fingerprint)) throw new Error('Invalid upload checkpoint fingerprint.');
    const file = await location(root, scope);
    if (active.has(file)) throw new Error('Cloud upload checkpoint already in use.');
    const previous = await read(file);
    const time = now();
    const lease = randomUUID();
    if (previous?.version === 1 && previous.fingerprint === fingerprint && UUID.test(previous.generation ?? '') &&
        Number.isFinite(previous.createdAt) && previous.createdAt <= time && time - previous.createdAt < TTL) {
      active.set(file, { generation: previous.generation, lease });
      return { generation: previous.generation, resumed: true, lease };
    }
    const generation = randomUUID(), temp = file + '.' + randomUUID() + '.tmp';
    const handle = await fs.open(temp, 'wx', 0o600);
    try {
      try { await handle.writeFile(JSON.stringify({ version: 1, generation, fingerprint, createdAt: time })); await handle.sync(); }
      finally { await handle.close(); }
      await fs.rename(temp, file);
      await syncDir();
    } finally { await fs.unlink(temp).catch(error => { if (error?.code !== 'ENOENT') throw error; }); }
    active.set(file, { generation, lease });
    return { generation, resumed: false, lease };
  }
  async function clear(root, scope, generation, lease) {
    if (typeof generation !== 'string' || !UUID.test(generation)) throw new Error('Invalid upload checkpoint generation.');
    const file = await location(root, scope);
    if (active.get(file)?.lease !== lease || active.get(file)?.generation !== generation) throw new Error('Upload checkpoint lease changed.');
    const previous = await read(file);
    if (!previous || previous.generation !== generation) throw new Error('Upload checkpoint changed; refusing publication.');
    await fs.unlink(file);
    await syncDir();
    active.delete(file);
  }
  async function release(root, scope, lease) {
    const file = await location(root, scope);
    if (active.get(file)?.lease === lease) active.delete(file);
  }
  return { begin, clear, release };
}
module.exports = { createCloudUploadCheckpoint };
