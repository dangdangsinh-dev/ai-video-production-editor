const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const os = require('node:os');
const path = require('node:path');
const { pathToFileURL } = require('node:url');
const { resolveSourcePath } = require('./ffmpeg-handler');

test('render source resolver accepts project assets but rejects external paths', async (t) => {
  const temp = await fs.mkdtemp(path.join(os.tmpdir(), 'creative-studio-render-source-'));
  const root = path.join(temp, 'project');
  const outside = path.join(temp, 'private.mp4');
  await fs.mkdir(root);
  await fs.writeFile(path.join(root, 'clip.mp4'), 'media');
  await fs.writeFile(outside, 'private');
  try {
    assert.equal(resolveSourcePath(root, { path: 'clip.mp4' }), path.join(root, 'clip.mp4'));
    assert.equal(resolveSourcePath(root, { url: pathToFileURL(path.join(root, 'clip.mp4')).toString() }), path.join(root, 'clip.mp4'));
    assert.equal(resolveSourcePath(root, { path: '../private.mp4' }), null);
    assert.equal(resolveSourcePath(root, { sourceUrl: pathToFileURL(outside).toString() }), null);
    assert.equal(resolveSourcePath(root, { sourceUrl: 'file://%E0%A4%A' }), null);
  } finally {
    await fs.rm(temp, { recursive: true, force: true });
  }
});

test('render source resolver rejects symlinked project media', async (t) => {
  const temp = await fs.mkdtemp(path.join(os.tmpdir(), 'creative-studio-render-link-'));
  const root = path.join(temp, 'project');
  const outside = path.join(temp, 'outside.mp4');
  await fs.mkdir(root);
  await fs.writeFile(outside, 'private');
  try {
    try {
      await fs.symlink(outside, path.join(root, 'linked.mp4'), 'file');
    } catch (error) {
      if (process.platform === 'win32' && ['EPERM', 'EACCES'].includes(error.code)) {
        t.skip('Symlink creation is not permitted in this Windows runner.');
        return;
      }
      throw error;
    }
    assert.equal(resolveSourcePath(root, { path: 'linked.mp4' }), null);
  } finally {
    await fs.rm(temp, { recursive: true, force: true });
  }
});
