const path = require('node:path');
const os = require('node:os');
const { randomUUID } = require('node:crypto');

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
  isProcessAlive = processAlive, runId = randomUUID(),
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

  async function reapOwned(root, activeIds) {
    const report = { removed: 0, retained: 0, errors: 0 };
    await ensureDirectory();
    for (const name of await fs.readdir(registryDir)) {
      const id = name.endsWith('.json') ? name.slice(0, -5) : '';
      if (!ID.test(id)) continue;
      try {
        const ownerPath = recordPath(id);
        const info = await fs.lstat(ownerPath);
        if (!info.isFile() || info.isSymbolicLink() || info.size > 16384) { report.retained++; continue; }
        const record = JSON.parse(await fs.readFile(ownerPath, 'utf8'));
        if (record?.version !== 1 || record.id !== id || !path.isAbsolute(record.root ?? '') ||
            !Number.isSafeInteger(record.pid) || record.pid <= 0 ||
            typeof record.hostname !== 'string' || typeof record.runId !== 'string' ||
            !Number.isFinite(record.dev) || !Number.isFinite(record.ino) || record.ino <= 0 ||
            !Number.isFinite(record.birthtimeMs) || record.birthtimeMs <= 0) {
          report.retained++; continue;
        }
        if (record.root !== root) continue;
        if (record.hostname !== hostname || activeIds.has(id) ||
            (record.runId !== runId && isProcessAlive(record.pid))) { report.retained++; continue; }
        const candidate = path.join(root, PREFIX + id);
        let stat;
        try { stat = await fs.lstat(candidate); }
        catch (error) {
          if (!missing(error)) throw error;
          await remove(id);
          continue;
        }
        if (!stat.isFile() || stat.isSymbolicLink() || stat.dev !== record.dev ||
            stat.ino !== record.ino || stat.birthtimeMs !== record.birthtimeMs) {
          report.retained++; continue;
        }
        await fs.unlink(candidate);
        report.removed++;
        await remove(id);
      } catch { report.errors++; }
    }
    return report;
  }

  return { register, remove, reapOwned };
}
module.exports = { createCloudStageOwnership, PREFIX };
