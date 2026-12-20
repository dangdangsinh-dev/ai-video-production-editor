const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const os = require('node:os');
const path = require('node:path');
const { createProjectRootRegistry } = require('./project-root-registry');

test('persists user-approved project folders across registry restarts', async () => {
  const temp = await fs.mkdtemp(path.join(os.tmpdir(), 'creative-studio-roots-'));
  const root = path.join(temp, 'project');
  const registryFile = path.join(temp, 'state', 'approved-project-roots.json');
  await fs.mkdir(root);
  try {
    const first = createProjectRootRegistry({ fs, registryFile });
    await first.load();
    await assert.rejects(first.requireApproved(root), /not been approved/);
    assert.equal(await first.approve(root), root);

    const second = createProjectRootRegistry({ fs, registryFile });
    await second.load();
    assert.equal(await second.requireApproved(root), root);
    await assert.rejects(second.requireApproved(temp), /not been approved/);
  } finally {
    await fs.rm(temp, { recursive: true, force: true });
  }
});

test('ignores stale paths from the persisted registry', async () => {
  const temp = await fs.mkdtemp(path.join(os.tmpdir(), 'creative-studio-roots-stale-'));
  const registryFile = path.join(temp, 'approved.json');
  await fs.writeFile(registryFile, JSON.stringify([path.join(temp, 'missing')]));
  try {
    const registry = createProjectRootRegistry({ fs, registryFile });
    await registry.load();
    await assert.rejects(registry.requireApproved(temp), /not been approved/);
  } finally {
    await fs.rm(temp, { recursive: true, force: true });
  }
});

test('limits absolute file access to files beneath approved project folders', async () => {
  const temp = await fs.mkdtemp(path.join(os.tmpdir(), 'creative-studio-file-'));
  const root = path.join(temp, 'project');
  const outside = path.join(temp, 'outside.txt');
  await fs.mkdir(root);
  await fs.writeFile(path.join(root, 'inside.txt'), 'inside');
  await fs.writeFile(outside, 'outside');
  try {
    const registry = createProjectRootRegistry({ fs, registryFile: path.join(temp, 'approved.json') });
    await registry.approve(root);
    assert.equal(await registry.requireApprovedFile(path.join(root, 'inside.txt')), path.join(root, 'inside.txt'));
    await assert.rejects(registry.requireApprovedFile(outside), /outside all approved/);
  } finally {
    await fs.rm(temp, { recursive: true, force: true });
  }
});

test('fails closed without crashing when the persisted approval registry is malformed', async () => {
  const temp = await fs.mkdtemp(path.join(os.tmpdir(), 'creative-studio-roots-corrupt-'));
  const root = path.join(temp, 'project');
  const registryFile = path.join(temp, 'approved.json');
  await fs.mkdir(root);
  await fs.writeFile(registryFile, '{not valid json');
  try {
    const registry = createProjectRootRegistry({ fs, registryFile });
    await assert.doesNotReject(registry.load());
    await assert.rejects(registry.requireApproved(root), /not been approved/);
    assert.equal(await registry.approve(root), root);
  } finally {
    await fs.rm(temp, { recursive: true, force: true });
  }
});

test('serializes concurrent approvals and persists every approved root', async () => {
  const temp = await fs.mkdtemp(path.join(os.tmpdir(), 'creative-studio-roots-concurrent-'));
  const first = path.join(temp, 'first');
  const second = path.join(temp, 'second');
  const registryFile = path.join(temp, 'approved.json');
  await fs.mkdir(first);
  await fs.mkdir(second);
  try {
    const registry = createProjectRootRegistry({ fs, registryFile });
    await Promise.all([registry.approve(first), registry.approve(second)]);
    assert.deepEqual(new Set(registry.listApprovedRoots()), new Set([first, second]));
    const persisted = JSON.parse(await fs.readFile(registryFile, 'utf8'));
    assert.deepEqual(new Set(persisted), new Set([first, second]));
    assert.equal((await fs.readdir(temp)).filter((name) => name.endsWith('.tmp')).length, 0);
  } finally {
    await fs.rm(temp, { recursive: true, force: true });
  }
});

test('does not grant in-memory approval when persistence fails', async () => {
  const temp = await fs.mkdtemp(path.join(os.tmpdir(), 'creative-studio-roots-failure-'));
  const root = path.join(temp, 'project');
  await fs.mkdir(root);
  const failingFs = {
    ...fs,
    mkdir: fs.mkdir.bind(fs),
    realpath: fs.realpath.bind(fs),
    lstat: fs.lstat.bind(fs),
    writeFile: async () => { throw new Error('simulated registry write failure'); },
    unlink: fs.unlink.bind(fs),
  };
  try {
    const registry = createProjectRootRegistry({
      fs: failingFs,
      registryFile: path.join(temp, 'approved.json'),
    });
    await assert.rejects(registry.approve(root), /simulated registry write failure/);
    await assert.rejects(registry.requireApproved(root), /not been approved/);
    assert.deepEqual(registry.listApprovedRoots(), []);
  } finally {
    await fs.rm(temp, { recursive: true, force: true });
  }
});
