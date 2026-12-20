const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const os = require('node:os');
const path = require('node:path');
const { writeProjectAssetAtomic } = require('./project-asset-store');

test('atomically writes binary and text assets without leaving temporary files', async () => {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'creative-studio-assets-'));
  const binaryPath = path.join(root, 'media', 'clip.bin');
  const textPath = path.join(root, 'metadata', 'caption.txt');
  try {
    await writeProjectAssetAtomic({ fs, targetPath: binaryPath, data: Buffer.from([0, 1, 2, 255]) });
    await writeProjectAssetAtomic({ fs, targetPath: textPath, data: 'hello', encoding: 'utf8' });
    assert.deepEqual(await fs.readFile(binaryPath), Buffer.from([0, 1, 2, 255]));
    assert.equal(await fs.readFile(textPath, 'utf8'), 'hello');
    assert.deepEqual(await fs.readdir(path.dirname(binaryPath)), ['clip.bin']);
    assert.deepEqual(await fs.readdir(path.dirname(textPath)), ['caption.txt']);
  } finally {
    await fs.rm(root, { recursive: true, force: true });
  }
});

test('preserves an existing asset when replacement fails before rename', async () => {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'creative-studio-assets-failure-'));
  const targetPath = path.join(root, 'existing.bin');
  try {
    await fs.writeFile(targetPath, Buffer.from('original'));
    const failingFs = new Proxy(fs, {
      get(target, property) {
        if (property === 'rename') {
          return async () => {
            const error = new Error('simulated asset commit failure');
            error.code = 'EIO';
            throw error;
          };
        }
        const value = Reflect.get(target, property);
        return typeof value === 'function' ? value.bind(target) : value;
      },
    });

    await assert.rejects(
      writeProjectAssetAtomic({ fs: failingFs, targetPath, data: Buffer.from('replacement') }),
      /simulated asset commit failure/,
    );
    assert.equal(await fs.readFile(targetPath, 'utf8'), 'original');
    assert.deepEqual(await fs.readdir(root), ['existing.bin']);
  } finally {
    await fs.rm(root, { recursive: true, force: true });
  }
});
