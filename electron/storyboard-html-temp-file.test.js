'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const os = require('node:os');
const path = require('node:path');
const { createStoryboardHtmlTempFile } = require('./storyboard-html-temp-file');

test('allocates isolated, exclusive temporary HTML files for concurrent exports', async () => {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'creative-studio-pdf-test-'));
  try {
    const [first, second] = await Promise.all([
      createStoryboardHtmlTempFile({ fs, tempRoot: root, html: '<h1>first</h1>' }),
      createStoryboardHtmlTempFile({ fs, tempRoot: root, html: '<h1>second</h1>' }),
    ]);

    assert.notEqual(first.directory, second.directory);
    assert.notEqual(first.filePath, second.filePath);
    assert.equal(await fs.readFile(first.filePath, 'utf8'), '<h1>first</h1>');
    assert.equal(await fs.readFile(second.filePath, 'utf8'), '<h1>second</h1>');
    await Promise.all([first.cleanup(), second.cleanup()]);
    await assert.rejects(fs.access(first.directory), { code: 'ENOENT' });
    await assert.rejects(fs.access(second.directory), { code: 'ENOENT' });
  } finally {
    await fs.rm(root, { recursive: true, force: true });
  }
});

test('removes its allocated directory if exclusive document creation fails', async () => {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'creative-studio-pdf-failure-'));
  let allocatedDirectory;
  const failingFs = {
    mkdtemp: async (prefix) => {
      allocatedDirectory = await fs.mkdtemp(prefix);
      return allocatedDirectory;
    },
    writeFile: async () => { throw new Error('simulated write failure'); },
    rm: (...args) => fs.rm(...args),
  };

  try {
    await assert.rejects(
      createStoryboardHtmlTempFile({ fs: failingFs, tempRoot: root, html: '<p>test</p>' }),
      /simulated write failure/,
    );
    await assert.rejects(fs.access(allocatedDirectory), { code: 'ENOENT' });
  } finally {
    await fs.rm(root, { recursive: true, force: true });
  }
});

test('validates temporary directory and HTML input before allocating files', async () => {
  await assert.rejects(
    createStoryboardHtmlTempFile({ fs, tempRoot: 'relative', html: '<p>test</p>' }),
    /absolute temporary directory/,
  );
  await assert.rejects(
    createStoryboardHtmlTempFile({ fs, tempRoot: os.tmpdir(), html: '' }),
    /non-empty storyboard HTML/,
  );
});

test('retries temporary directory cleanup after a transient removal failure', async () => {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'creative-studio-pdf-cleanup-retry-'));
  let removalAttempts = 0;
  const retryingFs = {
    mkdtemp: (...args) => fs.mkdtemp(...args),
    writeFile: (...args) => fs.writeFile(...args),
    rm: async (...args) => {
      removalAttempts += 1;
      if (removalAttempts === 1) throw new Error('simulated transient cleanup failure');
      return fs.rm(...args);
    },
  };

  try {
    const temporary = await createStoryboardHtmlTempFile({
      fs: retryingFs,
      tempRoot: root,
      html: '<p>retry cleanup</p>',
    });
    await assert.rejects(temporary.cleanup(), /simulated transient cleanup failure/);
    await temporary.cleanup();
    await temporary.cleanup();
    assert.equal(removalAttempts, 2);
    await assert.rejects(fs.access(temporary.directory), { code: 'ENOENT' });
  } finally {
    await fs.rm(root, { recursive: true, force: true });
  }
});
