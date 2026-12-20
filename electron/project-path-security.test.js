const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const os = require('node:os');
const path = require('node:path');
const { normalizeProjectRelativePath, resolveProjectPath, resolveProjectPathSync } = require('./project-path-security');

test('normalizes safe relative project paths and rejects traversal or absolute paths', () => {
  assert.deepEqual(normalizeProjectRelativePath('media/images/ref.png'), ['media', 'images', 'ref.png']);
  for (const internalPath of [
    '.creative-studio-operation.lock/owner.json',
    '.creative-studio-transaction.json',
    '..creative-studio-transaction.json.123.550e8400-e29b-41d4-a716-446655440000.tmp',
    '.creative-studio-operation.lock.pending.123.token/owner.json',
    '.creative-studio-stale-lock.123.token/owner.json',
    '.CREATIVE-STUDIO-OPERATION.LOCK/owner.json',
    'media/.CREATIVE-STUDIO-TRANSACTION.JSON',
    'exports/.creative-studio-operation.lock/owner.json',
  ]) {
    assert.throws(() => normalizeProjectRelativePath(internalPath), /internal files/);
  }
  for (const value of ['../outside.txt', 'media/../../outside', '/etc/passwd', 'C:\\secret.txt', '\\\\server\\share', 'a//b', './a', '', null]) {
    assert.throws(() => normalizeProjectRelativePath(value));
  }
});

test('resolves files under a real project root and optionally creates parents', async () => {
  const temp = await fs.mkdtemp(path.join(os.tmpdir(), 'creative-studio-path-'));
  try {
    const target = await resolveProjectPath(temp, 'media/images/ref.png', { fs, createParents: true });
    assert.equal(target, path.join(temp, 'media', 'images', 'ref.png'));
    await fs.writeFile(target, 'fixture');
    assert.equal(await fs.readFile(target, 'utf8'), 'fixture');
  } finally {
    await fs.rm(temp, { recursive: true, force: true });
  }
});

test('rejects symlinked directories and files inside the project', async (t) => {
  const temp = await fs.mkdtemp(path.join(os.tmpdir(), 'creative-studio-link-'));
  const root = path.join(temp, 'project');
  const outside = path.join(temp, 'outside');
  await fs.mkdir(root);
  await fs.mkdir(outside);
  await fs.writeFile(path.join(outside, 'secret.txt'), 'secret');
  try {
    try {
      await fs.symlink(outside, path.join(root, 'linked'), process.platform === 'win32' ? 'junction' : 'dir');
    } catch (error) {
      if (process.platform === 'win32' && ['EPERM', 'EACCES'].includes(error.code)) {
        t.skip('Symlink creation is not permitted in this Windows runner.');
        return;
      }
      throw error;
    }
    await assert.rejects(resolveProjectPath(root, 'linked/secret.txt', { fs }), /Symbolic links/);
  } finally {
    await fs.rm(temp, { recursive: true, force: true });
  }
});

test('rejects project roots that are not absolute directories', async () => {
  await assert.rejects(resolveProjectPath('relative/project', 'file.txt', { fs }), /absolute/);
});
test('synchronous media resolver rejects paths outside the project and symlinks', async (t) => {
  const temp = await fs.mkdtemp(path.join(os.tmpdir(), 'creative-studio-sync-path-'));
  const root = path.join(temp, 'project');
  const outside = path.join(temp, 'secret.txt');
  await fs.mkdir(root);
  await fs.writeFile(outside, 'secret');
  await fs.writeFile(path.join(root, 'clip.mp4'), 'media');
  try {
    assert.equal(resolveProjectPathSync(root, 'clip.mp4', { fs: require('node:fs') }), path.join(root, 'clip.mp4'));
    assert.throws(() => resolveProjectPathSync(root, '../secret.txt', { fs: require('node:fs') }));
    try {
      await fs.symlink(outside, path.join(root, 'linked.txt'), process.platform === 'win32' ? 'file' : 'file');
    } catch (error) {
      if (process.platform === 'win32' && ['EPERM', 'EACCES'].includes(error.code)) {
        t.skip('Symlink creation is not permitted in this Windows runner.');
        return;
      }
      throw error;
    }
    assert.throws(() => resolveProjectPathSync(root, 'linked.txt', { fs: require('node:fs') }), /Symbolic links/);
  } finally {
    await fs.rm(temp, { recursive: true, force: true });
  }
});
