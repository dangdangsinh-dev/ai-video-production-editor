const path = require('node:path');
const { createHash, randomUUID } = require('node:crypto');
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const DIGEST = /^[0-9a-f]{64}$/;
const TTL = 24 * 60 * 60 * 1000;

/** Private, per-project/destination generation registry. Caller holds the approved-root lock. */
function createCloudUploadCheckpoint({ fs, directory, now = Date.now, encryption }) {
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
      if (!stat.isFile() || stat.isSymbolicLink() || stat.size > 32768) throw new Error('Invalid upload checkpoint file.');
      try { return JSON.parse(await fs.readFile(file, 'utf8')); } catch { return null; }
    } catch (error) { if (error?.code === 'ENOENT') return null; throw error; }
  }
  async function syncDir() {
    if (process.platform === 'win32') return;
    const handle = await fs.open(directory, 'r');
    try { await handle.sync(); } finally { await handle.close(); }
  }
  async function write(file, record) {
    const temp = file + '.' + randomUUID() + '.tmp';
    const handle = await fs.open(temp, 'wx', 0o600);
    try {
      try { await handle.writeFile(JSON.stringify(record)); await handle.sync(); }
      finally { await handle.close(); }
      await fs.rename(temp, file);
      await syncDir();
    } finally { await fs.unlink(temp).catch(error => { if (error?.code !== 'ENOENT') throw error; }); }
  }
  const encrypted = () => encryption?.isAvailable() === true;
  function validateBinding(binding) {
    if (typeof binding !== 'string' || !binding || binding.length > 4096) throw new Error('Invalid Drive session binding.');
    return createHash('sha256').update(binding).digest('hex');
  }
  function validateUri(uri) {
    let candidate;
    try { candidate = new URL(uri); } catch { throw new Error('Invalid Drive session URI.'); }
    if (typeof uri !== 'string' || uri.length > 4096 || candidate.protocol !== 'https:' ||
        !['www.googleapis.com', 'upload.googleapis.com'].includes(candidate.hostname) ||
        candidate.port || candidate.username || candidate.password || candidate.hash ||
        candidate.pathname !== '/upload/drive/v3/files' || !candidate.searchParams.get('upload_id')) {
      throw new Error('Invalid Drive session URI.');
    }
    return candidate.href;
  }
  async function owned(root, scope, lease) {
    const file = await location(root, scope);
    const owner = active.get(file);
    if (!owner || owner.lease !== lease) throw new Error('Upload checkpoint lease changed.');
    const record = await read(file);
    if (!record || record.generation !== owner.generation) throw new Error('Upload checkpoint changed.');
    return { file, record };
  }
  async function loadDriveSession(root, scope, lease, binding) {
    const { record } = await owned(root, scope, lease);
    const key = validateBinding(binding);
    if (record.driveSession?.binding !== key) return null;
    if (!encrypted()) throw new Error('Stored Drive session requires the operating system encryption store.');
    let protectedRecord;
    try { protectedRecord = JSON.parse(encryption.decrypt(Buffer.from(record.driveSession.ciphertext, 'base64'))); }
    catch { throw new Error('Stored Drive session could not be decrypted.'); }
    if (protectedRecord?.generation !== record.generation || protectedRecord.binding !== key) throw new Error('Drive session binding changed.');
    return validateUri(protectedRecord.uri);
  }
  async function saveDriveSession(root, scope, lease, binding, uri) {
    const { file, record } = await owned(root, scope, lease);
    const key = validateBinding(binding);
    if (uri === null) {
      if (record.driveSession?.binding !== key) return;
      delete record.driveSession;
      await write(file, record);
      return;
    }
    const normalized = validateUri(uri);
    if (!encrypted()) return; // Never persist a bearer-equivalent URI in plaintext.
    const ciphertext = encryption.encrypt(JSON.stringify({ generation: record.generation, binding: key, uri: normalized })).toString('base64');
    record.driveSession = { binding: key, ciphertext };
    await write(file, record);
  }
  function validateDropboxState(value) {
    if (!value || typeof value.sessionId !== 'string' || !value.sessionId || value.sessionId.length > 4096 ||
        !Number.isSafeInteger(value.offset) || value.offset < 0 || value.offset > 2 ** 41 ||
        typeof value.finishing !== 'boolean') throw new Error('Invalid Dropbox upload session state.');
    return { sessionId: value.sessionId, offset: value.offset, finishing: value.finishing };
  }
  async function loadDropboxSession(root, scope, lease, binding) {
    const { record } = await owned(root, scope, lease);
    const key = validateBinding(binding);
    if (record.dropboxSession?.binding !== key) return null;
    if (!encrypted()) throw new Error('Stored Dropbox session requires the operating system encryption store.');
    let protectedRecord;
    try { protectedRecord = JSON.parse(encryption.decrypt(Buffer.from(record.dropboxSession.ciphertext, 'base64'))); }
    catch { throw new Error('Stored Dropbox session could not be decrypted.'); }
    if (protectedRecord?.generation !== record.generation || protectedRecord.binding !== key) throw new Error('Dropbox session binding changed.');
    return validateDropboxState(protectedRecord.state);
  }
  async function saveDropboxSession(root, scope, lease, binding, value) {
    const { file, record } = await owned(root, scope, lease);
    const key = validateBinding(binding);
    if (value === null) {
      if (record.dropboxSession?.binding !== key) return;
      delete record.dropboxSession;
      await write(file, record);
      return;
    }
    const state = validateDropboxState(value);
    if (!encrypted()) return;
    const ciphertext = encryption.encrypt(JSON.stringify({ generation: record.generation, binding: key, state })).toString('base64');
    record.dropboxSession = { binding: key, ciphertext };
    await write(file, record);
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
    const generation = randomUUID();
    await write(file, { version: 1, generation, fingerprint, createdAt: time });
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
  return { begin, clear, release, loadDriveSession, saveDriveSession, loadDropboxSession, saveDropboxSession };
}
module.exports = { createCloudUploadCheckpoint };
