'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('path');
const fs = require('node:fs/promises');
const os = require('node:os');
const {
  findApprovedProjectOutput,
  findApprovedProjectOutputDirectory,
  ensureApprovedProjectOutputDirectory,
} = require('./project-output-target');

test('routes output files beneath an approved project root', () => {
  const root = path.resolve('/workspace/project');
  const output = path.join(root, 'exports', 'storyboard.pdf');
  assert.deepEqual(findApprovedProjectOutput(output, [root]), {
    rootPath: root,
    relativePath: path.join('exports', 'storyboard.pdf'),
    outputPath: output,
  });
});

test('prefers the most specific approved root when project roots are nested', () => {
  const outer = path.resolve('/workspace');
  const inner = path.join(outer, 'project');
  const output = path.join(inner, 'exports', 'storyboard.pdf');
  assert.equal(findApprovedProjectOutput(output, [outer, inner]).rootPath, inner);
});

test('does not classify a project root itself or an outside file as a project output', () => {
  const root = path.resolve('/workspace/project');
  assert.equal(findApprovedProjectOutput(root, [root]), null);
  assert.equal(findApprovedProjectOutput(path.resolve('/workspace/other.pdf'), [root]), null);
});

test('requires an absolute output path and approved roots array', () => {
  assert.throws(() => findApprovedProjectOutput('relative.pdf', []), /absolute output/);
  assert.throws(() => findApprovedProjectOutput('/workspace/out.pdf', null), /must be an array/);
});


test('finds and safely creates nested output directories inside approved projects', async () => {
  const temp = await fs.mkdtemp(path.join(os.tmpdir(), 'creative-output-target-'));
  const root = path.join(temp, 'project');
  const output = path.join(root, 'exports', 'nested');
  await fs.mkdir(root);
  try {
    const match = await findApprovedProjectOutputDirectory({
      outputDirectory: output,
      approvedRoots: [root],
      fs,
    });
    assert.equal(match.rootPath, root);
    assert.equal(match.directory, output);
    await ensureApprovedProjectOutputDirectory({ outputDirectory: output, rootPath: root, fs });
    assert.equal((await fs.stat(output)).isDirectory(), true);
    assert.equal(await fs.access(path.join(output, '.creative-studio-output-probe')).then(() => true, () => false), false);
  } finally {
    await fs.rm(temp, { recursive: true, force: true });
  }
});

test('does not claim an external output directory', async () => {
  const temp = await fs.mkdtemp(path.join(os.tmpdir(), 'creative-output-external-'));
  const root = path.join(temp, 'project');
  const output = path.join(temp, 'external');
  await fs.mkdir(root);
  try {
    const match = await findApprovedProjectOutputDirectory({
      outputDirectory: output,
      approvedRoots: [root],
      fs,
    });
    assert.equal(match, null);
    assert.equal(await fs.access(output).then(() => true, () => false), false);
  } finally {
    await fs.rm(temp, { recursive: true, force: true });
  }
});

test('rejects symlinked output directories inside an approved project', async (t) => {
  const temp = await fs.mkdtemp(path.join(os.tmpdir(), 'creative-output-symlink-'));
  const root = path.join(temp, 'project');
  const outside = path.join(temp, 'outside');
  await fs.mkdir(root);
  await fs.mkdir(outside);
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
    await assert.rejects(findApprovedProjectOutputDirectory({
      outputDirectory: path.join(root, 'linked'),
      approvedRoots: [root],
      fs,
    }), /Symbolic links/);
  } finally {
    await fs.rm(temp, { recursive: true, force: true });
  }
});

test('rejects external symlink aliases that resolve into an approved project', async (t) => {
  const temp = await fs.mkdtemp(path.join(os.tmpdir(), 'creative-output-alias-'));
  const root = path.join(temp, 'project');
  const alias = path.join(temp, 'alias');
  await fs.mkdir(root);
  try {
    try {
      await fs.symlink(root, alias, process.platform === 'win32' ? 'junction' : 'dir');
    } catch (error) {
      if (process.platform === 'win32' && ['EPERM', 'EACCES'].includes(error.code)) {
        t.skip('Symlink creation is not permitted in this Windows runner.');
        return;
      }
      throw error;
    }
    await assert.rejects(findApprovedProjectOutputDirectory({
      outputDirectory: alias,
      approvedRoots: [root],
      fs,
    }), /symbolic link into an approved project/);
  } finally {
    await fs.rm(temp, { recursive: true, force: true });
  }
});

test('revalidates output directory components after lock acquisition', async (t) => {
  const temp = await fs.mkdtemp(path.join(os.tmpdir(), 'creative-output-swap-'));
  const root = path.join(temp, 'project');
  const outside = path.join(temp, 'outside');
  const output = path.join(root, 'exports', 'nested');
  await fs.mkdir(root);
  await fs.mkdir(outside);
  try {
    const match = await findApprovedProjectOutputDirectory({
      outputDirectory: output,
      approvedRoots: [root],
      fs,
    });
    assert.equal(match.rootPath, root);

    // Simulate an external filesystem actor swapping a previously checked
    // parent directory before the locked write phase starts.
    await fs.symlink(outside, path.join(root, 'exports'), process.platform === 'win32' ? 'junction' : 'dir');
    await assert.rejects(
      ensureApprovedProjectOutputDirectory({ outputDirectory: output, rootPath: root, fs }),
      /Symbolic links/,
    );
  } catch (error) {
    if (process.platform === 'win32' && ['EPERM', 'EACCES'].includes(error.code)) {
      t.skip('Symlink creation is not permitted in this Windows runner.');
      return;
    }
    throw error;
  } finally {
    await fs.rm(temp, { recursive: true, force: true });
  }
});
