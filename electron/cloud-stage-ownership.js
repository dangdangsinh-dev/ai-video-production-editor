const path = require('node:path');
const os = require('node:os');
const { randomUUID, createHash } = require('node:crypto');
const READY_TTL_MS = 24 * 60 * 60 * 1000;

const PREFIX = '.creative-studio-cloud-stage-';
const ID = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const missing = error => error?.code === 'ENOENT';
const processAlive = pid => {
  try { process.kill(pid, 0); return true; }
  catch (error) { return error?.code !== 'ESRCH'; }
};

/** Local private registry; never infer ownership from a filename in a shared project. */
function createCloudStageOwnership({
  fs, registryDir, hostname = os.hostname(), pid = process.pid,
  isProcessAlive = processAlive, runId = randomUUID(), now = Date.now,
}) {
  const recordPath = id => path.join(registryDir, id + '.json');
  const ensureDirectory = async () => {
    await fs.mkdir(registryDir, { recursive: true, mode: 0o700 });
    const stat = await fs.lstat(registryDir);
    if (!stat.isDirectory() || stat.isSymbolicLink()) throw new Error('Invalid cloud staging ownership directory.');
  };
  const syncDirectory = async () => {
    if (process.platform === 'win32') return;
    const handle = await fs.open(registryDir, 'r');
    try { await handle.sync(); } finally { await handle.close(); }
  };
  const remove = async id => {
    if (!ID.test(id)) throw new Error('Invalid cloud staging owner ID.');
    await fs.unlink(recordPath(id)).catch(error => { if (!missing(error)) throw error; });
  };
  async function register(root, id, identity) {
    if (!ID.test(id) || !path.isAbsolute(root)) throw new Error('Invalid cloud staging ownership.');
    await ensureDirectory();
    const record = {
      version: 1, root, id, hostname, pid, runId,
      dev: identity.dev, ino: identity.ino, birthtimeMs: identity.birthtimeMs,
    };
    const handle = await fs.open(recordPath(id), 'wx', 0o600);
    try {
      await handle.writeFile(JSON.stringify(record), 'utf8');
      await handle.sync();
    } finally { await handle.close(); }
    await syncDirectory();
  }

  const validRecord = (record, id) => record?.version === 1 && record.id === id &&
    typeof record.root === 'string' && path.isAbsolute(record.root) &&
    Number.isSafeInteger(record.pid) && record.pid > 0 &&
    typeof record.hostname === 'string' && typeof record.runId === 'string' &&
    Number.isFinite(record.dev) && Number.isFinite(record.ino) && record.ino > 0 &&
    Number.isFinite(record.birthtimeMs) && record.birthtimeMs > 0;
  const sameFile = (stat, record) => stat.isFile() && !stat.isSymbolicLink() &&
    stat.dev === record.dev && stat.ino === record.ino && stat.birthtimeMs === record.birthtimeMs;
  const eligible = (record, root, activeIds) => record.root === root &&
    record.hostname === hostname && !activeIds.has(record.id) &&
    (record.runId === runId || !isProcessAlive(record.pid));
  const freshReady = record => Number.isSafeInteger(record.ready?.size) && record.ready.size >= 0 &&
    typeof record.ready.sha256 === 'string' && /^[0-9a-f]{64}$/.test(record.ready.sha256) &&
    Number.isFinite(record.ready.at) && record.ready.at <= now() && now() - record.ready.at < READY_TTL_MS;
  async function readRecord(id) {
    const info = await fs.lstat(recordPath(id));
    if (!info.isFile() || info.isSymbolicLink() || info.size > 16384) return null;
    const record = JSON.parse(await fs.readFile(recordPath(id), 'utf8'));
    return validRecord(record, id) ? record : null;
  }
  async function replaceRecord(record) {
    const temp = path.join(registryDir, record.id + '.' + randomUUID() + '.tmp');
    const handle = await fs.open(temp, 'wx', 0o600);
    try {
      try { await handle.writeFile(JSON.stringify(record), 'utf8'); await handle.sync(); }
      finally { await handle.close(); }
      await fs.rename(temp, recordPath(record.id));
      await syncDirectory();
    } finally { await fs.unlink(temp).catch(error => { if (!missing(error)) throw error; }); }
  }
  async function markReady(root, id, size, sha256) {
    if (!ID.test(id)) throw new Error('Invalid cloud staging owner ID.');
    const record = await readRecord(id);
    if (!record || record.root !== root || record.hostname !== hostname ||
        record.runId !== runId || record.pid !== pid) throw new Error('Cloud stage ownership changed.');
    const stat = await fs.lstat(path.join(root, PREFIX + id));
    if (!sameFile(stat, record) || stat.size !== size) throw new Error('Cloud stage identity changed.');
    await replaceRecord({ ...record, ready: { size, sha256, at: now() } });
  }
  async function verifyReady(target, record) {
    const before = await fs.lstat(target);
    if (!sameFile(before, record) || before.size !== record.ready.size) return null;
    const handle = await fs.open(target, 'r');
    try {
      const initial = await handle.stat();
      const unchanged = stat => sameFile(stat, record) && stat.size === before.size &&
        stat.mtimeMs === before.mtimeMs && stat.ctimeMs === before.ctimeMs;
      if (!unchanged(initial)) return null;
      const hash = createHash('sha256'), buffer = Buffer.alloc(256 * 1024);
      let offset = 0;
      while (offset < before.size) {
        const { bytesRead } = await handle.read(buffer, 0, Math.min(buffer.length, before.size - offset), offset);
        if (!bytesRead) return null;
        hash.update(buffer.subarray(0, bytesRead));
        offset += bytesRead;
      }
      if (!unchanged(await handle.stat()) || !unchanged(await fs.lstat(target)) ||
          hash.digest('hex') !== record.ready.sha256) return null;
      return before;
    } finally { await handle.close(); }
  }
  async function claimReady(root, size, sha256, activeIds) {
    await ensureDirectory();
    for (const name of await fs.readdir(registryDir)) {
      const id = name.endsWith('.json') ? name.slice(0, -5) : '';
      if (!ID.test(id)) continue;
      let record, identity;
      try {
        record = await readRecord(id);
        if (!record || !eligible(record, root, activeIds) || !freshReady(record) ||
            record.ready.size !== size || record.ready.sha256 !== sha256) continue;
        identity = await verifyReady(path.join(root, PREFIX + id), record);
      } catch { continue; }
      if (!identity) continue;
      // Preserve the original completion timestamp so repeated claims cannot extend retention forever.
      await replaceRecord({ ...record, pid, runId });
      return { id, identity };
    }
    return null;
  }

  async function reapOwned(root, activeIds) {
    const report = { removed: 0, retained: 0, errors: 0 };
    await ensureDirectory();
    for (const name of await fs.readdir(registryDir)) {
      const id = name.endsWith('.json') ? name.slice(0, -5) : '';
      if (!ID.test(id)) continue;
      try {
        const record = await readRecord(id);
        if (!record) { report.retained++; continue; }
        if (record.root !== root) continue;
        if (!eligible(record, root, activeIds)) { report.retained++; continue; }
        const candidate = path.join(root, PREFIX + id);
        let stat;
        try { stat = await fs.lstat(candidate); }
        catch (error) {
          if (!missing(error)) throw error;
          await remove(id);
          continue;
        }
        if (!sameFile(stat, record)) {
          report.retained++; continue;
        }
        if (freshReady(record) && stat.size === record.ready.size) { report.retained++; continue; }
        await fs.unlink(candidate);
        report.removed++;
        await remove(id);
      } catch { report.errors++; }
    }
    return report;
  }

  return { register, remove, markReady, claimReady, reapOwned };
}
module.exports = { createCloudStageOwnership, PREFIX };
