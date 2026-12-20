const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const os = require('os');
const path = require('path');

const { registerMediaBrowseIpc, kindFromName } = require('./media-browse');

const makeIpc = () => {
  const handlers = new Map();
  return {
    handle: (channel, fn) => handlers.set(channel, fn),
    invoke: (channel, payload) => handlers.get(channel)({}, payload),
  };
};

test('media:listDir lists files and folders read-only, skipping hidden entries', async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'media-browse-'));
  fs.writeFileSync(path.join(dir, 'clip.MOV'), 'x');
  fs.writeFileSync(path.join(dir, 'still.png'), 'xy');
  fs.writeFileSync(path.join(dir, '.hidden'), '');
  fs.mkdirSync(path.join(dir, '.creative-studio-operation.lock'));
  fs.writeFileSync(path.join(dir, '.creative-studio-operation.lock', 'owner.json'), '{}');
  fs.writeFileSync(path.join(dir, '.creative-studio-transaction.json'), '{}');
  fs.writeFileSync(path.join(dir, '..creative-studio-transaction.json.123.token.tmp'), '{}');
  fs.mkdirSync(path.join(dir, '.creative-studio-operation.lock.pending.123.token'));
  fs.mkdirSync(path.join(dir, '.creative-studio-stale-lock.123.token'));
  fs.mkdirSync(path.join(dir, 'Sub'));
  const ipc = makeIpc();
  registerMediaBrowseIpc(ipc, { getAllowedRoots: () => [dir] });
  const result = await ipc.invoke('media:listDir', { dirPath: dir });
  assert.equal(result.ok, true);
  const internalDirectory = await ipc.invoke('media:listDir', {
    dirPath: path.join(dir, '.creative-studio-operation.lock'),
    showHidden: true,
  });
  assert.equal(internalDirectory.ok, false);
  assert.match(internalDirectory.error, /internal project directories/);
  const byName = Object.fromEntries(result.entries.map((entry) => [entry.name, entry]));
  assert.deepEqual(Object.keys(byName).sort(), ['Sub', 'clip.MOV', 'still.png']);
  assert.equal(byName['clip.MOV'].kind, 'video');
  assert.equal(byName['still.png'].size, 2);
  assert.ok(byName['still.png'].url.startsWith('file://'));
  assert.equal(byName.Sub.isDir, true);
  assert.equal(byName.Sub.kind, 'folder');
  assert.equal(result.parent, null); // The approved root is the navigation boundary.
  const hidden = await ipc.invoke('media:listDir', { dirPath: dir, showHidden: true });
  assert.ok(hidden.entries.some((entry) => entry.name === '.hidden'));
  for (const internalName of [
    '.creative-studio-operation.lock',
    '.creative-studio-transaction.json',
    '..creative-studio-transaction.json.123.token.tmp',
    '.creative-studio-operation.lock.pending.123.token',
    '.creative-studio-stale-lock.123.token',
    '.CREATIVE-STUDIO-OPERATION.LOCK',
  ]) {
    assert.equal(hidden.entries.some((entry) => entry.name === internalName), false, internalName);
  }
  fs.rmSync(dir, { recursive: true, force: true });
});

test('media:listDir reports errors instead of throwing', async () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'media-browse-missing-'));
  const ipc = makeIpc();
  registerMediaBrowseIpc(ipc, { getAllowedRoots: () => [root] });
  const result = await ipc.invoke('media:listDir', { dirPath: path.join(root, 'does-not-exist') });
  assert.equal(result.ok, false);
  assert.ok(result.error);
  fs.rmSync(root, { recursive: true, force: true });
});

test('media:listDir rejects paths outside approved roots and skips symlinks', async () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'media-browse-root-'));
  const outside = fs.mkdtempSync(path.join(os.tmpdir(), 'media-browse-outside-'));
  fs.writeFileSync(path.join(outside, 'secret.mov'), 'secret');
  fs.symlinkSync(outside, path.join(root, 'outside-link'), 'dir');
  fs.mkdirSync(path.join(root, 'inside-target'));
  fs.writeFileSync(path.join(root, 'inside-target', 'safe.mov'), 'safe');
  fs.symlinkSync(path.join(root, 'inside-target'), path.join(root, 'inside-link'), 'dir');
  const ipc = makeIpc();
  registerMediaBrowseIpc(ipc, { getAllowedRoots: () => [root] });
  const escaped = await ipc.invoke('media:listDir', { dirPath: outside });
  assert.equal(escaped.ok, false);
  const linkedInside = await ipc.invoke('media:listDir', { dirPath: path.join(root, 'inside-link') });
  assert.equal(linkedInside.ok, false);
  assert.match(linkedInside.error, /Symbolic links are not allowed/);
  const result = await ipc.invoke('media:listDir', { dirPath: root });
  assert.equal(result.ok, true);
  assert.equal(result.entries.some((entry) => entry.name === 'outside-link'), false);
  fs.rmSync(root, { recursive: true, force: true });
  fs.rmSync(outside, { recursive: true, force: true });
});

test('media:places falls back to home-relative folders', async () => {
  const ipc = makeIpc();
  registerMediaBrowseIpc(ipc);
  const result = await ipc.invoke('media:places');
  assert.equal(result.ok, true);
  assert.equal(result.home, os.homedir());
  assert.equal(result.downloads, path.join(os.homedir(), 'Downloads'));
  assert.equal(kindFromName('a.WAV'), 'audio');
  assert.equal(kindFromName('readme'), 'other');
});
