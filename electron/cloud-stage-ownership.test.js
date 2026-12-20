const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const os = require('node:os');
const path = require('node:path');
const { randomUUID, createHash } = require('node:crypto');
const { createCloudStageOwnership, PREFIX } = require('./cloud-stage-ownership');
const { createCloudRestoreStaging } = require('./cloud-restore-staging');

async function fixture(t) {
  const base = await fs.mkdtemp(path.join(os.tmpdir(), 'creative-stage-owner-'));
  t.after(() => fs.rm(base, { force: true, recursive: true }));
  const root = path.join(base, 'project'), registryDir = path.join(base, 'private');
  await fs.mkdir(root);
  const old = createCloudStageOwnership({ fs, registryDir, hostname: 'device-A', pid: 12345 });
  const restarted = (options = {}) => createCloudStageOwnership({
    fs, registryDir, hostname: 'device-A', pid: 67890, isProcessAlive: () => false, ...options,
  });
  const stage = async (ownership = old, folder = root) => {
    const id = randomUUID(), target = path.join(folder, PREFIX + id);
    await fs.writeFile(target, 'partial download');
    await ownership.register(folder, id, await fs.lstat(target));
    return { id, target };
  };
  return { base, root, registryDir, old, restarted, stage };
}

test('restart removes only registered staging files belonging to stopped local processes', async t => {
  const { root, registryDir, stage, restarted } = await fixture(t);
  const orphan = await stage();
  const unknown = path.join(root, PREFIX + randomUUID());
  await fs.writeFile(unknown, 'unknown owner');
  const normal = path.join(root, 'video.mp4');
  await fs.writeFile(normal, 'user data');
  const result = await restarted().reapOwned(root, new Set());
  assert.equal(result.removed, 1);
  assert.deepEqual((await fs.readdir(root)).sort(), [path.basename(unknown), 'video.mp4'].sort());
  assert.deepEqual(await fs.readdir(registryDir), []);
  await assert.rejects(fs.stat(orphan.target), { code: 'ENOENT' });
});

test('preserves active, live-process, foreign-device, and other-root stages', async t => {
  const { base, root, registryDir, stage, restarted } = await fixture(t);
  const active = await stage();
  const liveOwner = createCloudStageOwnership({ fs, registryDir, hostname: 'device-A', pid: 888 });
  const live = await stage(liveOwner);
  const foreignOwner = createCloudStageOwnership({ fs, registryDir, hostname: 'device-B', pid: 123 });
  const foreign = await stage(foreignOwner);
  const otherRoot = path.join(base, 'other');
  await fs.mkdir(otherRoot);
  const other = await stage(undefined, otherRoot);
  const result = await restarted({ isProcessAlive: pid => pid === 888 }).reapOwned(root, new Set([active.id]));
  assert.equal(result.removed, 0);
  for (const entry of [active, live, foreign, other]) assert.equal(await fs.readFile(entry.target, 'utf8'), 'partial download');
});

test('replaced file and malformed ownership record are preserved', async t => {
  const { root, registryDir, stage, restarted } = await fixture(t);
  const candidate = await stage();
  await fs.rename(candidate.target, candidate.target + '.original');
  await fs.writeFile(candidate.target, 'replacement');
  const malformedId = randomUUID(), malformedTarget = path.join(root, PREFIX + malformedId);
  await fs.writeFile(malformedTarget, 'not ours');
  await fs.writeFile(path.join(registryDir, malformedId + '.json'), '{broken');
  const result = await restarted().reapOwned(root, new Set());
  assert.equal(result.removed, 0);
  assert.equal(result.retained, 1);
  assert.equal(result.errors, 1);
  assert.equal(await fs.readFile(candidate.target, 'utf8'), 'replacement');
  assert.equal(await fs.readFile(malformedTarget, 'utf8'), 'not ours');
});

test('normal staging lifecycle registers, preserves active session, then removes ownership', async t => {
  const { root, registryDir, old } = await fixture(t);
  const staging = createCloudRestoreStaging({ fs, ownership: old });
  const data = Buffer.from('abc');
  const id = await staging.begin(root, data.length, createHash('sha256').update(data).digest('hex'));
  assert.deepEqual(await fs.readdir(registryDir), [id + '.json']);
  assert.equal((await staging.reapOwned(root)).removed, 0);
  await staging.append(root, id, 0, data);
  await staging.finish(root, id);
  await staging.discard(root, id);
  assert.deepEqual(await fs.readdir(root), []);
  assert.deepEqual(await fs.readdir(registryDir), []);
});
