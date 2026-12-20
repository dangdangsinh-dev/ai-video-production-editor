const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const os = require('node:os');
const path = require('node:path');
const { writeProjectAssetsBatch } = require('./project-asset-batch-store');

test('stages all assets before replacing any existing target', async () => {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'creative-studio-batch-stage-'));
  const first = path.join(root, 'first.bin');
  const second = path.join(root, 'second.bin');
  try {
    await fs.writeFile(first, 'old-first');
    await fs.writeFile(second, 'old-second');
    let writes = 0;
    const failingFs = new Proxy(fs, {
      get(target, property) {
        if (property === 'writeFile') return async (...args) => {
          writes += 1;
          if (writes === 2) throw new Error('simulated staging failure');
          return target.writeFile(...args);
        };
        const value = Reflect.get(target, property);
        return typeof value === 'function' ? value.bind(target) : value;
      },
    });
    await assert.rejects(writeProjectAssetsBatch({
      fs: failingFs,
      assets: [
        { targetPath: first, data: 'new-first' },
        { targetPath: second, data: 'new-second' },
      ],
    }), /simulated staging failure/);
    assert.equal(await fs.readFile(first, 'utf8'), 'old-first');
    assert.equal(await fs.readFile(second, 'utf8'), 'old-second');
    assert.deepEqual((await fs.readdir(root)).sort(), ['first.bin', 'second.bin']);
  } finally {
    await fs.rm(root, { recursive: true, force: true });
  }
});

test('rolls back earlier replacements when a later commit fails', async () => {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'creative-studio-batch-rollback-'));
  const first = path.join(root, 'first.bin');
  const second = path.join(root, 'second.bin');
  try {
    await fs.writeFile(first, 'old-first');
    await fs.writeFile(second, 'old-second');
    let targetInstallAttempts = 0;
    const failingFs = new Proxy(fs, {
      get(target, property) {
        if (property === 'rename') return async (from, to) => {
          if (to === second && String(from).endsWith('.stage')) {
            targetInstallAttempts += 1;
            throw new Error('simulated second install failure');
          }
          return target.rename(from, to);
        };
        const value = Reflect.get(target, property);
        return typeof value === 'function' ? value.bind(target) : value;
      },
    });
    await assert.rejects(writeProjectAssetsBatch({
      fs: failingFs,
      assets: [
        { targetPath: first, data: 'new-first' },
        { targetPath: second, data: 'new-second' },
      ],
    }), /simulated second install failure/);
    assert.equal(targetInstallAttempts, 1);
    assert.equal(await fs.readFile(first, 'utf8'), 'old-first');
    assert.equal(await fs.readFile(second, 'utf8'), 'old-second');
    assert.deepEqual((await fs.readdir(root)).sort(), ['first.bin', 'second.bin']);
  } finally {
    await fs.rm(root, { recursive: true, force: true });
  }
});

test('rejects a directory or symbolic link as an asset replacement target', async (t) => {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'creative-studio-batch-target-'));
  try {
    const directoryTarget = path.join(root, 'directory');
    await fs.mkdir(directoryTarget);
    await assert.rejects(writeProjectAssetsBatch({
      fs,
      assets: [{ targetPath: directoryTarget, data: 'replacement' }],
    }), /not a regular file/);
    const linkTarget = path.join(root, 'linked');
    const realTarget = path.join(root, 'real');
    await fs.writeFile(realTarget, 'safe');
    try {
      await fs.symlink(realTarget, linkTarget);
    } catch (error) {
      if (process.platform === 'win32' && ['EPERM', 'EACCES'].includes(error.code)) {
        t.skip('Symlink creation is not permitted in this Windows runner.');
        return;
      }
      throw error;
    }
    await assert.rejects(writeProjectAssetsBatch({
      fs,
      assets: [{ targetPath: linkTarget, data: 'replacement' }],
    }), /not a regular file/);
    assert.equal(await fs.readFile(realTarget, 'utf8'), 'safe');
  } finally {
    await fs.rm(root, { recursive: true, force: true });
  }
});
