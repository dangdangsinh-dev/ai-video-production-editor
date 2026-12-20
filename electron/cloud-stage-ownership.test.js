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

const digest = data => createHash('sha256').update(data).digest('hex');
async function completedStage(root, ownership, data) {
  const stage = createCloudRestoreStaging({ fs, ownership });
  const id = await stage.begin(root, data.length, digest(data));
  if (data.length) await stage.append(root, id, 0, data);
  await stage.finish(root, id);
  return id;
}

test('restart retains completed stage, rehashes and claims it exactly once, then discards', async t => {
  const { root, registryDir, old, restarted } = await fixture(t);
  const bytes = Buffer.alloc(512 * 1024 + 19, 113);
  const id = await completedStage(root, old, bytes);
  const staging = createCloudRestoreStaging({ fs, ownership: restarted() });
  assert.equal((await staging.reapOwned(root)).retained, 1);
  assert.equal(await staging.claimReady(root, bytes.length, digest(Buffer.from('other'))), null);
  const result = await staging.claimReady(root, bytes.length, digest(bytes));
  assert.deepEqual(result, { id, sourceRelativePath: PREFIX + id, sourceSize: bytes.length, sourceSha256: digest(bytes) });
  assert.equal(await staging.claimReady(root, bytes.length, digest(bytes)), null);
  assert.deepEqual(await fs.readFile(await staging.resolve(root, result.sourceRelativePath)), bytes);
  await staging.discard(root, id);
  assert.deepEqual(await fs.readdir(registryDir), []);
  assert.deepEqual(await fs.readdir(root), []);
});

test('rejects completed stage modified in place even with identical size', async t => {
  const { root, old, restarted } = await fixture(t);
  const id = await completedStage(root, old, Buffer.from('abc'));
  await fs.writeFile(path.join(root, PREFIX + id), 'xyz');
  const staging = createCloudRestoreStaging({ fs, ownership: restarted() });
  assert.equal(await staging.claimReady(root, 3, digest(Buffer.from('abc'))), null);
  assert.equal(await fs.readFile(path.join(root, PREFIX + id), 'utf8'), 'xyz');
});

test('completed stages expire after 24 hours, and uncheckpointed partial stages are removed', async t => {
  const { root, registryDir, restarted } = await fixture(t);
  const completedAt = 100000;
  const old = createCloudStageOwnership({ fs, registryDir, hostname: 'device-A', pid: 12345, now: () => completedAt });
  const id = await completedStage(root, old, Buffer.from('abc'));
  const partial = createCloudRestoreStaging({ fs, ownership: old });
  const partialId = await partial.begin(root, 3, digest(Buffer.from('abc')));
  await partial.append(root, partialId, 0, Buffer.from('a'));
  const staging = createCloudRestoreStaging({ fs, ownership: restarted({ now: () => completedAt + 24 * 60 * 60 * 1000 }) });
  assert.equal(await staging.claimReady(root, 3, digest(Buffer.from('abc'))), null);
  assert.equal((await staging.reapOwned(root)).removed, 2);
  assert.deepEqual(await fs.readdir(root), []);
  // Close the simulated crashed process's handle; the unlinked file is already gone.
  await partial.discard(root, partialId);
  await assert.rejects(fs.stat(path.join(root, PREFIX + id)), { code: 'ENOENT' });
});

test('never claims completed stages from another live process or device', async t => {
  const { root, registryDir, old, restarted } = await fixture(t);
  const bytes = Buffer.from('abc');
  await completedStage(root, old, bytes);
  const foreign = createCloudStageOwnership({ fs, registryDir, hostname: 'device-B', pid: 111 });
  await completedStage(root, foreign, bytes);
  const staging = createCloudRestoreStaging({ fs, ownership: restarted({ isProcessAlive: p => p === 12345 }) });
  assert.equal(await staging.claimReady(root, bytes.length, digest(bytes)), null);
  assert.equal((await staging.reapOwned(root)).retained, 2);
});

test('claimed file remains a journal-verified source for transactional restore', async t => {
  const { root, old, restarted } = await fixture(t);
  const bytes = Buffer.from('restored asset');
  await completedStage(root, old, bytes);
  const staging = createCloudRestoreStaging({ fs, ownership: restarted() });
  const { id, ...descriptor } = await staging.claimReady(root, bytes.length, digest(bytes));
  const { prepareProjectAssetWrites } = require('./project-asset-batch');
  const { createProjectTransactionJournal } = require('./project-transaction-journal');
  const writes = await prepareProjectAssetWrites({
    assets: [{ relativePath: 'video.bin', ...descriptor }],
    resolveTargetPath: async p => path.resolve(root, p),
    resolveSourcePath: p => staging.resolve(root, p),
  });
  const result = await createProjectTransactionJournal({ fs, rootPath: root }).write(writes);
  assert.equal(result.committed, true);
  await staging.discard(root, id);
  assert.deepEqual(await fs.readFile(path.join(root, 'video.bin')), bytes);
});

test('restart resumes only durable verified prefix, truncates uncheckpointed tail, and finalizes exact digest', async t => {
  const { root, old, restarted } = await fixture(t);
  const { MAX_CHUNK } = require('./cloud-restore-staging');
  const bytes = Buffer.alloc(MAX_CHUNK + 100, 91);
  let oldHandle;
  const trackedFs = { ...fs, open: async (...args) => {
    const handle = await fs.open(...args);
    if (args[1] === 'wx') oldHandle = handle;
    return handle;
  } };
  const writer = createCloudRestoreStaging({ fs: trackedFs, ownership: old });
  const id = await writer.begin(root, bytes.length, digest(bytes));
  await writer.append(root, id, 0, bytes.subarray(0, MAX_CHUNK));
  await writer.append(root, id, MAX_CHUNK, bytes.subarray(MAX_CHUNK, MAX_CHUNK + 10));
  await oldHandle.close(); // Simulated process termination.
  const resumed = createCloudRestoreStaging({ fs, ownership: restarted() });
  assert.equal((await resumed.reapOwned(root)).retained, 1);
  assert.equal(await resumed.claimPartial(root, bytes.length, digest(Buffer.from('other'))), null);
  assert.deepEqual(await resumed.claimPartial(root, bytes.length, digest(bytes)), { id, offset: MAX_CHUNK });
  assert.equal((await fs.stat(path.join(root, PREFIX + id))).size, MAX_CHUNK);
  assert.equal(await resumed.claimPartial(root, bytes.length, digest(bytes)), null);
  await resumed.append(root, id, MAX_CHUNK, bytes.subarray(MAX_CHUNK));
  const result = await resumed.finish(root, id);
  assert.deepEqual(await fs.readFile(await resumed.resolve(root, result.sourceRelativePath)), bytes);
  await resumed.discard(root, id);
});
test('checkpoint rejects modified prefix and cannot finalize a mixed remote version', async t => {
  const { root, old, restarted } = await fixture(t);
  const { MAX_CHUNK } = require('./cloud-restore-staging');
  const bytes = Buffer.alloc(MAX_CHUNK + 1, 21);
  const makePartial = async () => {
    let oldHandle;
    const trackedFs = { ...fs, open: async (...args) => {
      const handle = await fs.open(...args);
      if (args[1] === 'wx') oldHandle = handle;
      return handle;
    } };
    const writer = createCloudRestoreStaging({ fs: trackedFs, ownership: old });
    const id = await writer.begin(root, bytes.length, digest(bytes));
    await writer.append(root, id, 0, bytes.subarray(0, MAX_CHUNK));
    await oldHandle.close();
    return id;
  };
  const damaged = await makePartial();
  const handle = await fs.open(path.join(root, PREFIX + damaged), 'r+');
  await handle.write(Buffer.from([0]), 0, 1, 0);
  await handle.close();
  const resumed = createCloudRestoreStaging({ fs, ownership: restarted() });
  assert.equal(await resumed.claimPartial(root, bytes.length, digest(bytes)), null);
  const valid = await makePartial();
  assert.deepEqual(await resumed.claimPartial(root, bytes.length, digest(bytes)), { id: valid, offset: MAX_CHUNK });
  await resumed.append(root, valid, MAX_CHUNK, Buffer.from([22]));
  await assert.rejects(resumed.finish(root, valid), /integrity/);
  await resumed.discard(root, valid);
});
