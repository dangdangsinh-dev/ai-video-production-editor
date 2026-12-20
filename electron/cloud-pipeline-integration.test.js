const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const os = require('node:os');
const path = require('node:path');
const { createHash } = require('node:crypto');
const { createCloudUploadCheckpoint } = require('./cloud-upload-checkpoint');
const { createCloudRestoreStaging, PREFIX } = require('./cloud-restore-staging');
const { createProjectTransactionJournal } = require('./project-transaction-journal');
const { prepareProjectAssetWrites } = require('./project-asset-batch');
const { resolveProjectPath } = require('./project-path-security');
const { hashProjectAssetFile, readProjectAssetRange } = require('./project-asset-digest');
const { assertProjectManifestUnchanged, assertProjectAssetsUnchanged, assertProjectAssetDigestsUnchanged, assertProjectAssetStatsUnchanged } = require('./project-save-preflight');
const sha = data => createHash('sha256').update(data).digest('hex');
const paths = ['media/a.bin', 'media/b.bin'];
const collect = raw => JSON.parse(raw).assets;
const merge = (raw, sync) => JSON.stringify({ ...JSON.parse(raw), sync });

async function fixture(t) {
  const base = await fs.mkdtemp(path.join(os.tmpdir(), 'creative-pipeline-e2e-'));
  t.after(() => fs.rm(base, { recursive: true, force: true }));
  const root = path.join(base, 'source'), dest = path.join(base, 'destination');
  for (const dir of [root, dest]) await fs.mkdir(path.join(dir, 'media'), { recursive: true });
  const a = Buffer.alloc(8 * 1024 * 1024 + 19, 51), b = Buffer.from('second asset');
  const old = Buffer.from('old local media');
  const manifest = JSON.stringify({ title: 'Source', assets: paths });
  const oldManifest = JSON.stringify({ title: 'Destination', assets: paths });
  await fs.writeFile(path.join(root, paths[0]), a);
  await fs.writeFile(path.join(root, paths[1]), b);
  await fs.writeFile(path.join(root, 'project.json'), manifest);
  await fs.writeFile(path.join(dest, paths[0]), old);
  await fs.writeFile(path.join(dest, 'project.json'), oldManifest);
  const remote = new Map(), writes = [];
  let remoteManifest = null;
  let interrupt = true;
  const { publishCloudProject } = await import('../src/services/cloudProjectUpload.ts');
  const { prepareCloudProjectRestore } = await import('../src/services/cloudProjectRestore.ts');
  const { streamCloudAssetToStage } = await import('../src/services/cloudStageDownload.ts');
  const resolve = (dir, relativePath, createParents = false) => resolveProjectPath(dir, relativePath, { fs, createParents });
  const stat = async (dir, relativePath) => {
    try { const info = await fs.lstat(await resolve(dir, relativePath)); return { exists: true, isFile: info.isFile(), size: info.size, mtimeMs: info.mtimeMs, ctimeMs: info.ctimeMs }; }
    catch (error) { if (error.code === 'ENOENT') return { exists: false }; throw error; }
  };
  const hash = async (dir, snapshot) => ({ relativePath: snapshot.relativePath,
    ...await hashProjectAssetFile({ fs, targetPath: await resolve(dir, snapshot.relativePath), expected: snapshot }) });
  async function push() {
    // Recreate the registry to simulate a process restart between invocations.
    const registry = createCloudUploadCheckpoint({ fs, directory: path.join(base, 'private') });
    let lease;
    return publishCloudProject({
      sync: { revision: 1 },
      readManifest: () => fs.readFile(path.join(root, 'project.json'), 'utf8'),
      collectAssetPaths: collect,
      statAsset: p => stat(root, p),
      hashAsset: snapshot => hash(root, snapshot),
      readAsset: p => fs.readFile(path.join(root, p)),
      uploadAssetChunked: async (remotePath, snapshot, digest, sync) => {
        const chunks = [];
        for (let offset = 0; offset < snapshot.size; offset += 4 * 1024 * 1024) {
          chunks.push(await readProjectAssetRange({ fs, targetPath: await resolve(root, snapshot.relativePath), expected: snapshot,
            offset, length: Math.min(4 * 1024 * 1024, snapshot.size - offset) }));
        }
        const data = Buffer.concat(chunks);
        assert.equal(sha(data), digest.sha256);
        assert.ok(!remote.has(remotePath));
        remote.set(remotePath, data); writes.push(remotePath); return sync;
      },
      uploadAsset: async (remotePath, data, sync) => {
        if (interrupt) throw new Error('injected upload interruption');
        assert.ok(!remote.has(remotePath));
        remote.set(remotePath, Buffer.from(data)); writes.push(remotePath); return sync;
      },
      checkpoint: {
        begin: async fingerprint => { const result = await registry.begin(root, 'mock-cloud', fingerprint); lease = result.lease; return result; },
        clear: generation => registry.clear(root, 'mock-cloud', generation, lease),
        probe: async (remotePath, digest, sync) => ({ sync, state: remote.has(remotePath) ?
          sha(remote.get(remotePath)) === digest.sha256 ? 'match' : 'mismatch' : 'missing' }),
      },
      uploadManifest: async (raw, sync) => { remoteManifest = raw; return { sync }; },
      mergeSync: merge,
      saveManifest: async (project, expectedManifest, expectedAssetStats) => {
        await assertProjectManifestUnchanged({ fs, targetPath: path.join(root, 'project.json'), expectedManifest });
        await assertProjectAssetStatsUnchanged({ fs, expectedAssetStats, resolveTargetPath: p => resolve(root, p) });
        await fs.writeFile(path.join(root, 'project.json'), JSON.stringify(project));
        return { ok: true };
      },
    }).finally(async () => { if (lease) await registry.release(root, 'mock-cloud', lease); });
  }
  async function pull(mode) {
    const staging = createCloudRestoreStaging({ fs });
    const ids = [];
    let saveCalls = 0;
    try {
      await prepareCloudProjectRestore({
        content: remoteManifest, sync: { revision: 1 }, localManifest: oldManifest, mergeSync: merge,
        collectAssetPaths: collect,
        statLocalAsset: p => stat(dest, p),
        hashLocalAsset: snapshot => hash(dest, snapshot),
        readLocalAsset: () => { throw new Error('unexpected full local buffer'); },
        downloadAsset: () => { throw new Error('unexpected full remote buffer'); },
        downloadStagedAsset: async (remotePath, sync, expected) => {
          const id = await staging.begin(dest, expected.size, expected.sha256); ids.push(id);
          const data = Buffer.from(remote.get(remotePath));
          if (mode === 'corrupt' && remotePath.endsWith('/media/b.bin')) data[0] ^= 255;
          await streamCloudAssetToStage(new Response(data), expected.size, (offset, chunk) => staging.append(dest, id, offset, chunk));
          const descriptor = await staging.finish(dest, id);
          if (mode === 'local-edit' && remotePath.endsWith('/media/b.bin')) await fs.writeFile(path.join(dest, paths[0]), 'concurrent edit');
          return { ...descriptor, sync };
        },
        maxBufferedBytes: 1024,
        saveProject: async (project, assets, expectedAssets, expectedAssetDigests) => {
          saveCalls++;
          await assertProjectManifestUnchanged({ fs, targetPath: path.join(dest, 'project.json'), expectedManifest: oldManifest });
          await assertProjectAssetsUnchanged({ fs, expectedAssets, resolveTargetPath: p => resolve(dest, p) });
          await assertProjectAssetDigestsUnchanged({ fs, expectedAssetDigests, resolveTargetPath: p => resolve(dest, p) });
          const writes = await prepareProjectAssetWrites({
            assets, resolveTargetPath: p => resolve(dest, p, true),
            resolveSourcePath: p => p.startsWith(PREFIX) ? staging.resolve(dest, p) : resolve(dest, p),
          });
          writes.push({ targetPath: path.join(dest, 'project.json'), data: JSON.stringify(project), encoding: 'utf8' });
          const result = await createProjectTransactionJournal({ fs, rootPath: dest }).write(writes);
          assert.equal(result.committed, true);
          return { ok: true };
        },
      });
      return saveCalls;
    } finally { for (const id of ids) await staging.discard(dest, id); }
  }
  return { root, dest, a, b, old, oldManifest, remote, writes, push, pull, remoteManifest: () => remoteManifest, continueUpload: () => { interrupt = false; } };
}

test('interrupted upload, durable generation restart, streaming restore, journal and conflict backup round-trip', async t => {
  const f = await fixture(t);
  await assert.rejects(f.push(), /injected upload interruption/);
  assert.equal(f.remoteManifest(), null);
  assert.equal(f.writes.length, 1);
  f.continueUpload();
  await f.push();
  assert.equal(f.writes.length, 2);
  assert.equal(await f.pull(), 1);
  assert.deepEqual(await fs.readFile(path.join(f.dest, paths[0])), f.a);
  assert.deepEqual(await fs.readFile(path.join(f.dest, paths[1])), f.b);
  const manifest = JSON.parse(await fs.readFile(path.join(f.dest, 'project.json'), 'utf8'));
  assert.equal(manifest.title, 'Source');
  assert.equal(manifest.cloudAssetSnapshot, undefined);
  const conflicts = await fs.readdir(path.join(f.dest, 'conflicts'));
  const assetBackup = conflicts.find(name => name.startsWith('assets_'));
  const manifestBackup = conflicts.find(name => name.startsWith('project_conflict_'));
  assert.deepEqual(await fs.readFile(path.join(f.dest, 'conflicts', assetBackup, paths[0])), f.old);
  assert.equal(await fs.readFile(path.join(f.dest, 'conflicts', manifestBackup), 'utf8'), f.oldManifest);
  assert.ok(!(await fs.readdir(f.dest)).some(name => name.startsWith('.creative-studio')));
});

for (const mode of ['corrupt', 'local-edit']) {
  test('round-trip refuses atomic restore after ' + mode, async t => {
    const f = await fixture(t);
    f.continueUpload();
    await f.push();
    await assert.rejects(f.pull(mode), mode === 'corrupt' ? /integrity/ : /changed/);
    assert.deepEqual(await fs.readFile(path.join(f.dest, paths[0])), mode === 'corrupt' ? f.old : Buffer.from('concurrent edit'));
    assert.equal(await fs.readFile(path.join(f.dest, 'project.json'), 'utf8'), f.oldManifest);
    await assert.rejects(fs.stat(path.join(f.dest, paths[1])), { code: 'ENOENT' });
    assert.ok(!(await fs.readdir(f.dest)).some(name => name.startsWith('.creative-studio')));
  });
}
