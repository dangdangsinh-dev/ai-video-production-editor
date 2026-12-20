const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const os = require('node:os');
const path = require('node:path');
const { createProjectJsonStore } = require('./project-json-store');

test('writes primary and backup project JSON through separate atomic temp files', async () => {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'creative-studio-project-json-'));
  const primaryPath = path.join(root, 'project.json');
  const backupPath = path.join(root, 'project.backup.json');
  const project = { version: 2, name: 'Continuity test', mediaItems: [{ path: 'media/video.mp4' }] };
  try {
    await fs.writeFile(primaryPath, '{"old":true}', 'utf8');
    await fs.writeFile(backupPath, '{"older":true}', 'utf8');
    const store = createProjectJsonStore({ fs, primaryPath, backupPath });
    const payload = await store.write(project);

    assert.equal(await fs.readFile(primaryPath, 'utf8'), payload);
    assert.equal(await fs.readFile(backupPath, 'utf8'), payload);
    assert.deepEqual(JSON.parse(await fs.readFile(primaryPath, 'utf8')), project);
    assert.deepEqual((await fs.readdir(root)).sort(), ['project.backup.json', 'project.json']);
  } finally {
    await fs.rm(root, { recursive: true, force: true });
  }
});

test('does not replace the primary project when serialization fails', async () => {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'creative-studio-project-json-invalid-'));
  const primaryPath = path.join(root, 'project.json');
  const backupPath = path.join(root, 'project.backup.json');
  try {
    await fs.writeFile(primaryPath, '{"preserved":true}', 'utf8');
    const store = createProjectJsonStore({ fs, primaryPath, backupPath });
    await assert.rejects(store.write({ invalid: 1n }), /BigInt/);
    assert.equal(await fs.readFile(primaryPath, 'utf8'), '{"preserved":true}');
    assert.deepEqual(await fs.readdir(root), ['project.json']);
  } finally {
    await fs.rm(root, { recursive: true, force: true });
  }
});

test('serializes overlapping writes so primary and backup contain the same latest project', async () => {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'creative-studio-project-json-concurrent-'));
  const primaryPath = path.join(root, 'project.json');
  const backupPath = path.join(root, 'project.backup.json');
  try {
    const store = createProjectJsonStore({ fs, primaryPath, backupPath });
    const projects = Array.from({ length: 12 }, (_, index) => ({
      version: 2,
      name: `Concurrent project ${index}`,
    }));
    const payloads = await Promise.all(projects.map((project) => store.write(project)));
    const primary = await fs.readFile(primaryPath, 'utf8');
    const backup = await fs.readFile(backupPath, 'utf8');

    assert.equal(primary, backup);
    assert.ok(payloads.includes(primary));
    assert.deepEqual(JSON.parse(primary), projects[projects.length - 1]);
    assert.deepEqual((await fs.readdir(root)).sort(), ['project.backup.json', 'project.json']);
  } finally {
    await fs.rm(root, { recursive: true, force: true });
  }
});

test('preserves the previous backup when an atomic backup replacement fails', async () => {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'creative-studio-project-json-backup-failure-'));
  const primaryPath = path.join(root, 'project.json');
  const backupPath = path.join(root, 'project.backup.json');
  const previousBackup = '{"previousBackup":true}';
  try {
    await fs.writeFile(primaryPath, '{"previousPrimary":true}', 'utf8');
    await fs.writeFile(backupPath, previousBackup, 'utf8');
    const failingFs = new Proxy(fs, {
      get(target, property) {
        if (property === 'rename') {
          return async (source, destination) => {
            if (destination === backupPath) {
              const error = new Error('simulated backup replacement failure');
              error.code = 'EIO';
              throw error;
            }
            return target.rename(source, destination);
          };
        }
        const value = Reflect.get(target, property);
        return typeof value === 'function' ? value.bind(target) : value;
      },
    });
    const store = createProjectJsonStore({ fs: failingFs, primaryPath, backupPath });

    await assert.rejects(store.write({ version: 2, name: 'New project' }), /simulated backup replacement failure/);
    assert.deepEqual(JSON.parse(await fs.readFile(primaryPath, 'utf8')), { version: 2, name: 'New project' });
    assert.equal(await fs.readFile(backupPath, 'utf8'), previousBackup);
    assert.deepEqual((await fs.readdir(root)).sort(), ['project.backup.json', 'project.json']);
  } finally {
    await fs.rm(root, { recursive: true, force: true });
  }
});

test('writes the exact preflighted JSON payload without serializing the project again', async () => {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'creative-studio-project-json-preflight-'));
  const primaryPath = path.join(root, 'project.json');
  const backupPath = path.join(root, 'project.backup.json');
  let calls = 0;
  const payload = '{\n  "version": 2,\n  "name": "Preflight snapshot"\n}';
  try {
    const store = createProjectJsonStore({ fs, primaryPath, backupPath });
    const result = await store.writeSerialized(payload);
    assert.equal(result, payload);
    assert.equal(await fs.readFile(primaryPath, 'utf8'), payload);
    assert.equal(await fs.readFile(backupPath, 'utf8'), payload);
    const project = { toJSON: () => { calls += 1; return { name: 'changed' }; } };
    assert.equal(calls, 0);
    assert.equal(await store.writeSerialized(payload), payload);
    assert.equal(calls, 0);
    void project;
  } finally {
    await fs.rm(root, { recursive: true, force: true });
  }
});
