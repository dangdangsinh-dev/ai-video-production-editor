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
