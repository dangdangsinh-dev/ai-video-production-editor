const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const os = require('node:os');
const path = require('node:path');
const { randomUUID } = require('node:crypto');
const { createProjectTransactionJournal, JOURNAL_NAME } = require('./project-transaction-journal');

const fixture = async () => {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'creative-studio-transaction-'));
  return { root, journal: createProjectTransactionJournal({ fs, rootPath: root }) };
};

test('commits assets as one recoverable journaled transaction', async () => {
  const { root, journal } = await fixture();
  try {
    const first = path.join(root, 'media', 'first.bin');
    const second = path.join(root, 'project.json');
    await fs.mkdir(path.dirname(first), { recursive: true });
    await fs.writeFile(first, 'old-first');
    await fs.writeFile(second, 'old-project');
    const result = await journal.write([
      { targetPath: first, data: Buffer.from('new-first') },
      { targetPath: second, data: 'new-project' },
    ]);
    assert.equal(result.committed, true);
    assert.equal(await fs.readFile(first, 'utf8'), 'new-first');
    assert.equal(await fs.readFile(second, 'utf8'), 'new-project');
    assert.deepEqual((await fs.readdir(root)).sort(), ['media', 'project.json']);
  } finally { await fs.rm(root, { recursive: true, force: true }); }
});

test('recovery rolls back an interrupted replacement and is idempotent', async () => {
  const { root, journal } = await fixture();
  const id = randomUUID();
  try {
    const target = path.join(root, 'clip.bin');
    const backup = path.join(root, `.clip.bin.${id}.backup`);
    const stage = path.join(root, `.clip.bin.${id}.stage`);
    await fs.writeFile(backup, 'old');
    await fs.writeFile(target, 'new');
    const manifest = {
      version: 1, root, id, phase: 'prepared',
      entries: [{ target: 'clip.bin', stage: path.basename(stage), backup: path.basename(backup), hadOriginal: true, sha256: require('node:crypto').createHash('sha256').update('new').digest('hex') }],
    };
    await fs.writeFile(path.join(root, JOURNAL_NAME), JSON.stringify(manifest));
    assert.deepEqual(await journal.recover(), { recovered: true, phase: 'prepared', cleanupPending: false });
    assert.equal(await fs.readFile(target, 'utf8'), 'old');
    assert.deepEqual(await journal.recover(), { recovered: false, phase: null });
    assert.deepEqual((await fs.readdir(root)).sort(), ['clip.bin']);
  } finally { await fs.rm(root, { recursive: true, force: true }); }
});

test('recovery removes a newly installed target when no original existed', async () => {
  const { root, journal } = await fixture();
  const id = randomUUID();
  try {
    const target = path.join(root, 'new.bin');
    await fs.writeFile(target, 'partially-installed');
    const manifest = {
      version: 1, root, id, phase: 'prepared',
      entries: [{ target: 'new.bin', stage: `.new.bin.${id}.stage`, backup: `.new.bin.${id}.backup`, hadOriginal: false, sha256: require('node:crypto').createHash('sha256').update('partially-installed').digest('hex') }],
    };
    await fs.writeFile(path.join(root, JOURNAL_NAME), JSON.stringify(manifest));
    await journal.recover();
    await assert.rejects(fs.lstat(target), { code: 'ENOENT' });
  } finally { await fs.rm(root, { recursive: true, force: true }); }
});

test('committed journal recovery keeps new files and only cleans transaction artifacts', async () => {
  const { root, journal } = await fixture();
  const id = randomUUID();
  try {
    const target = path.join(root, 'saved.json');
    const backup = path.join(root, `.saved.json.${id}.backup`);
    const stage = path.join(root, `.saved.json.${id}.stage`);
    await fs.writeFile(target, 'new');
    await fs.writeFile(backup, 'old');
    await fs.writeFile(stage, 'unused');
    await fs.writeFile(path.join(root, JOURNAL_NAME), JSON.stringify({
      version: 1, root, id, phase: 'committed',
      entries: [{ target: 'saved.json', stage: path.basename(stage), backup: path.basename(backup), hadOriginal: true, sha256: require('node:crypto').createHash('sha256').update('new').digest('hex') }],
    }));
    assert.deepEqual(await journal.recover(), { recovered: true, phase: 'committed', cleanupPending: false });
    assert.equal(await fs.readFile(target, 'utf8'), 'new');
    assert.deepEqual((await fs.readdir(root)).sort(), ['saved.json']);
  } finally { await fs.rm(root, { recursive: true, force: true }); }
});

test('fails closed on a journal path that escapes the project root', async () => {
  const { root, journal } = await fixture();
  const id = randomUUID();
  try {
    const outside = path.join(path.dirname(root), 'outside-target');
    await fs.writeFile(outside, 'preserve');
    await fs.writeFile(path.join(root, JOURNAL_NAME), JSON.stringify({
      version: 1, root, id, phase: 'prepared',
      entries: [{ target: '../outside-target', stage: `../.outside-target.${id}.stage`, backup: `../.outside-target.${id}.backup`, hadOriginal: true, sha256: require('node:crypto').createHash('sha256').update('new').digest('hex') }],
    }));
    await assert.rejects(journal.recover(), /cannot be trusted/);
    assert.equal(await fs.readFile(outside, 'utf8'), 'preserve');
    await fs.unlink(outside);
  } finally { await fs.rm(root, { recursive: true, force: true }); }
});

test('does not silently overwrite an untrusted existing journal', async () => {
  const { root, journal } = await fixture();
  try {
    await fs.writeFile(path.join(root, JOURNAL_NAME), '{broken');
    await assert.rejects(journal.write([{ targetPath: path.join(root, 'file'), data: 'value' }]), /cannot be trusted/);
    await assert.rejects(fs.lstat(path.join(root, 'file')), { code: 'ENOENT' });
  } finally { await fs.rm(root, { recursive: true, force: true }); }
});

test('preserves an unexpected external file during rollback of a new target', async () => {
  const { root, journal } = await fixture();
  const id = randomUUID();
  try {
    const target = path.join(root, 'external.bin');
    await fs.writeFile(target, 'external-content');
    await fs.writeFile(path.join(root, `.external.bin.${id}.stage`), 'staged-transaction-content');
    await fs.writeFile(path.join(root, JOURNAL_NAME), JSON.stringify({
      version: 1, root, id, phase: 'prepared',
      entries: [{
        target: 'external.bin',
        stage: `.external.bin.${id}.stage`,
        backup: `.external.bin.${id}.backup`,
        hadOriginal: false,
        sha256: require('node:crypto').createHash('sha256').update('transaction-content').digest('hex'),
      }],
    }));
    await assert.rejects(journal.recover(), /Unexpected file appeared/);
    assert.equal(await fs.readFile(target, 'utf8'), 'external-content');
  } finally { await fs.rm(root, { recursive: true, force: true }); }
});

test('rejects a staging file changed before installation and restores the original', async () => {
  const { root } = await fixture();
  const target = path.join(root, 'existing.bin');
  await fs.writeFile(target, 'original');
  const wrappedFs = new Proxy(fs, {
    get(object, property) {
      if (property === 'open') {
        return async (targetPath, ...args) => {
          if (args[0] === 'r' && String(targetPath).endsWith('.stage')) await fs.writeFile(targetPath, 'tampered');
          return fs.open(targetPath, ...args);
        };
      }
      const value = object[property];
      return typeof value === 'function' ? value.bind(object) : value;
    },
  });
  const journal = createProjectTransactionJournal({ fs: wrappedFs, rootPath: root });
  try {
    await assert.rejects(
      journal.write([{ targetPath: target, data: 'expected-new-content' }]),
      /Staged project file changed before installation/,
    );
    assert.equal(await fs.readFile(target, 'utf8'), 'original');
    assert.deepEqual((await fs.readdir(root)).sort(), ['existing.bin']);
  } finally { await fs.rm(root, { recursive: true, force: true }); }
});


for (const failingArtifact of ['.backup', '.stage', JOURNAL_NAME]) {
  test(`returns committed success when cleanup of ${failingArtifact} is temporarily unavailable`, async () => {
    const { root } = await fixture();
    const target = path.join(root, 'saved.json');
    await fs.writeFile(target, 'old');
    let failed = false;
    const wrappedFs = new Proxy(fs, {
      get(object, property) {
        if (property === 'unlink') {
          return async (targetPath) => {
            const value = String(targetPath);
            const shouldFail = !failed && (
              failingArtifact === JOURNAL_NAME
                ? value.endsWith(JOURNAL_NAME)
                : value.endsWith(failingArtifact)
            );
            if (shouldFail) {
              failed = true;
              const error = new Error('simulated temporary cleanup failure');
              error.code = 'EACCES';
              throw error;
            }
            return fs.unlink(targetPath);
          };
        }
        const value = object[property];
        return typeof value === 'function' ? value.bind(object) : value;
      },
    });
    const journal = createProjectTransactionJournal({ fs: wrappedFs, rootPath: root });
    try {
      const result = await journal.write([{ targetPath: target, data: 'committed-value' }]);
      assert.equal(result.committed, true);
      assert.equal(result.cleanupRecovered, false);
      assert.equal(result.cleanupPending, true);
      assert.equal(await fs.readFile(target, 'utf8'), 'committed-value');
      assert.equal(await fs.readFile(path.join(root, JOURNAL_NAME), 'utf8').then((raw) => JSON.parse(raw).phase), 'committed');
      assert.deepEqual(await journal.recover(), { recovered: true, phase: 'committed', cleanupPending: false });
      assert.equal(await fs.readFile(target, 'utf8'), 'committed-value');
      assert.deepEqual((await fs.readdir(root)).sort(), ['saved.json']);
    } finally { await fs.rm(root, { recursive: true, force: true }); }
  });
}


test('reports committed success when the committed journal rename takes effect but reports an error', async () => {
  const { root } = await fixture();
  const target = path.join(root, 'saved.json');
  await fs.writeFile(target, 'old');
  let simulated = false;
  const wrappedFs = new Proxy(fs, {
    get(object, property) {
      if (property === 'rename') {
        return async (sourcePath, destinationPath) => {
          if (!simulated && String(destinationPath).endsWith(JOURNAL_NAME)) {
            const raw = await fs.readFile(sourcePath, 'utf8');
            if (JSON.parse(raw).phase === 'committed') {
              await fs.rename(sourcePath, destinationPath);
              simulated = true;
              throw new Error('simulated lost acknowledgement after durable rename');
            }
          }
          return fs.rename(sourcePath, destinationPath);
        };
      }
      const value = object[property];
      return typeof value === 'function' ? value.bind(object) : value;
    },
  });
  const journal = createProjectTransactionJournal({ fs: wrappedFs, rootPath: root });
  try {
    const result = await journal.write([{ targetPath: target, data: 'committed-value' }]);
    assert.equal(simulated, true);
    assert.equal(result.committed, true);
    assert.equal(result.cleanupPending, true);
    assert.equal(await fs.readFile(target, 'utf8'), 'committed-value');
    assert.equal(JSON.parse(await fs.readFile(path.join(root, JOURNAL_NAME), 'utf8')).phase, 'committed');
    assert.deepEqual(await journal.recover(), { recovered: true, phase: 'committed', cleanupPending: false });
    assert.deepEqual((await fs.readdir(root)).sort(), ['saved.json']);
  } finally { await fs.rm(root, { recursive: true, force: true }); }
});

test('preserves rollback artifacts when committed journal directory sync fails', { skip: process.platform === 'win32' }, async () => {
  const { root } = await fixture();
  const target = path.join(root, 'saved.json');
  await fs.writeFile(target, 'old');
  let failed = false;
  const wrappedFs = new Proxy(fs, {
    get(object, property) {
      if (property === 'open') {
        return async (...args) => {
          const handle = await fs.open(...args);
          if (String(args[0]) === root && !failed) {
            return new Proxy(handle, {
              get(target, key) {
                if (key === 'sync') {
                  return async () => {
                    const raw = await fs.readFile(path.join(root, JOURNAL_NAME), 'utf8').catch(() => '');
                    if (raw && JSON.parse(raw).phase === 'committed') {
                      failed = true;
                      const error = new Error('simulated directory fsync failure');
                      error.code = 'EIO';
                      throw error;
                    }
                    return target.sync();
                  };
                }
                const value = Reflect.get(target, key, target);
                return typeof value === 'function' ? value.bind(target) : value;
              },
            });
          }
          return handle;
        };
      }
      const value = object[property];
      return typeof value === 'function' ? value.bind(object) : value;
    },
  });
  const journal = createProjectTransactionJournal({ fs: wrappedFs, rootPath: root });
  try {
    const result = await journal.write([{ targetPath: target, data: 'committed-value' }]);
    assert.equal(failed, true);
    assert.equal(result.committed, true);
    assert.equal(result.cleanupPending, true);
    assert.equal(await fs.readFile(target, 'utf8'), 'committed-value');
    assert.equal(JSON.parse(await fs.readFile(path.join(root, JOURNAL_NAME), 'utf8')).phase, 'committed');
    assert.ok((await fs.readdir(root)).some((name) => name.endsWith('.backup')));
    assert.deepEqual(await journal.recover(), { recovered: true, phase: 'committed', cleanupPending: false });
    assert.equal(await fs.readFile(target, 'utf8'), 'committed-value');
    assert.deepEqual((await fs.readdir(root)).sort(), ['saved.json']);
  } finally { await fs.rm(root, { recursive: true, force: true }); }
});

test('preserves a file created externally after transaction preparation', async () => {
  const { root } = await fixture();
  const target = path.join(root, 'created-externally.bin');
  const wrappedFs = new Proxy(fs, {
    get(object, property) {
      if (property === 'open') {
        return async (targetPath, ...args) => {
          if (args[0] === 'r' && String(targetPath).endsWith('.stage')) {
            await fs.writeFile(target, 'external-content', { flag: 'wx' });
          }
          return fs.open(targetPath, ...args);
        };
      }
      const value = object[property];
      return typeof value === 'function' ? value.bind(object) : value;
    },
  });
  const journal = createProjectTransactionJournal({ fs: wrappedFs, rootPath: root });
  try {
    await assert.rejects(
      journal.write([{ targetPath: target, data: 'transaction-content' }]),
      (error) => error instanceof AggregateError && error.errors.some((cause) =>
        /Unexpected file appeared before a new transaction target was installed/.test(cause.message)),
    );
    assert.equal(await fs.readFile(target, 'utf8'), 'external-content');
    assert.equal(JSON.parse(await fs.readFile(path.join(root, JOURNAL_NAME), 'utf8')).phase, 'prepared');
    assert.ok((await fs.readdir(root)).some((name) => name.endsWith('.stage')));
  } finally { await fs.rm(root, { recursive: true, force: true }); }
});

test('stops if an original target disappears before transaction installation', async () => {
  const { root } = await fixture();
  const target = path.join(root, 'original.bin');
  await fs.writeFile(target, 'original-content');
  const wrappedFs = new Proxy(fs, {
    get(object, property) {
      if (property === 'open') {
        return async (targetPath, ...args) => {
          if (args[0] === 'r' && String(targetPath).endsWith('.stage')) await fs.unlink(target);
          return fs.open(targetPath, ...args);
        };
      }
      const value = object[property];
      return typeof value === 'function' ? value.bind(object) : value;
    },
  });
  const journal = createProjectTransactionJournal({ fs: wrappedFs, rootPath: root });
  try {
    await assert.rejects(
      journal.write([{ targetPath: target, data: 'new-content' }]),
      (error) => error instanceof AggregateError && error.errors.some((cause) =>
        /Original project file disappeared before transaction installation/.test(cause.message)),
    );
    await assert.rejects(fs.lstat(target), { code: 'ENOENT' });
    assert.equal(JSON.parse(await fs.readFile(path.join(root, JOURNAL_NAME), 'utf8')).phase, 'prepared');
    assert.ok((await fs.readdir(root)).some((name) => name.endsWith('.stage')));
  } finally { await fs.rm(root, { recursive: true, force: true }); }
});


test('deletes a project asset through a recoverable journaled transaction', async () => {
  const { root, journal } = await fixture();
  try {
    const target = path.join(root, 'media', 'obsolete.bin');
    await fs.mkdir(path.dirname(target), { recursive: true });
    await fs.writeFile(target, 'obsolete-content');
    const result = await journal.write([{ targetPath: target, delete: true }]);
    assert.equal(result.committed, true);
    assert.equal(result.deleted, 1);
    await assert.rejects(fs.lstat(target), { code: 'ENOENT' });
    assert.deepEqual((await fs.readdir(path.dirname(target))).sort(), []);
    assert.deepEqual((await fs.readdir(root)).sort(), ['media']);
  } finally { await fs.rm(root, { recursive: true, force: true }); }
});

test('prepared deletion recovery restores the original file and is idempotent', async () => {
  const { root, journal } = await fixture();
  const id = randomUUID();
  try {
    const target = path.join(root, 'clip.bin');
    const backupName = `.clip.bin.${id}.backup`;
    const stageName = `.clip.bin.${id}.stage`;
    await fs.writeFile(path.join(root, backupName), 'original-content');
    await fs.writeFile(path.join(root, JOURNAL_NAME), JSON.stringify({
      version: 1, root, id, phase: 'prepared',
      entries: [{
        target: 'clip.bin', stage: stageName, backup: backupName,
        hadOriginal: true,
        sha256: 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855',
        remove: true,
      }],
    }));
    assert.deepEqual(await journal.recover(), { recovered: true, phase: 'prepared', cleanupPending: false });
    assert.equal(await fs.readFile(target, 'utf8'), 'original-content');
    assert.deepEqual(await journal.recover(), { recovered: false, phase: null });
    assert.deepEqual((await fs.readdir(root)).sort(), ['clip.bin']);
  } finally { await fs.rm(root, { recursive: true, force: true }); }
});


test('deleting a missing nested project path does not create directories', async () => {
  const { root, journal } = await fixture();
  try {
    const target = path.join(root, 'missing', 'nested', 'clip.bin');
    const result = await journal.write([{ targetPath: target, delete: true }]);
    assert.equal(result.committed, true);
    assert.equal(result.deleted, 0);
    await assert.rejects(fs.lstat(path.join(root, 'missing')), { code: 'ENOENT' });
    assert.deepEqual((await fs.readdir(root)).sort(), []);
  } finally { await fs.rm(root, { recursive: true, force: true }); }
});


test('does not delete an original file changed after deletion was prepared', async () => {
  const { root } = await fixture();
  const target = path.join(root, 'race-delete.bin');
  await fs.writeFile(target, 'original-content');
  let targetStats = 0;
  const wrappedFs = new Proxy(fs, {
    get(object, property) {
      if (property === 'lstat') {
        return async (candidate, ...args) => {
          if (candidate === target && ++targetStats === 2) await fs.writeFile(target, 'external-replacement');
          return fs.lstat(candidate, ...args);
        };
      }
      const value = object[property];
      return typeof value === 'function' ? value.bind(object) : value;
    },
  });
  const journal = createProjectTransactionJournal({ fs: wrappedFs, rootPath: root });
  try {
    await assert.rejects(journal.write([{ targetPath: target, delete: true }]), (error) =>
      error instanceof AggregateError && error.errors.some((cause) => /changed before transaction deletion/.test(cause.message)));
    assert.equal(await fs.readFile(target, 'utf8'), 'external-replacement');
    assert.equal(JSON.parse(await fs.readFile(path.join(root, JOURNAL_NAME), 'utf8')).phase, 'prepared');
  } finally { await fs.rm(root, { recursive: true, force: true }); }
});

test('does not replace an original file changed after a write was prepared', async () => {
  const { root } = await fixture();
  const target = path.join(root, 'race-write.bin');
  await fs.writeFile(target, 'original-content');
  let targetStats = 0;
  const wrappedFs = new Proxy(fs, {
    get(object, property) {
      if (property === 'lstat') {
        return async (candidate, ...args) => {
          if (candidate === target && ++targetStats === 2) await fs.writeFile(target, 'external-replacement');
          return fs.lstat(candidate, ...args);
        };
      }
      const value = object[property];
      return typeof value === 'function' ? value.bind(object) : value;
    },
  });
  const journal = createProjectTransactionJournal({ fs: wrappedFs, rootPath: root });
  try {
    await assert.rejects(journal.write([{ targetPath: target, data: 'new-content' }]), (error) =>
      error instanceof AggregateError && error.errors.some((cause) => /changed before transaction installation/.test(cause.message)));
    assert.equal(await fs.readFile(target, 'utf8'), 'external-replacement');
    assert.equal(JSON.parse(await fs.readFile(path.join(root, JOURNAL_NAME), 'utf8')).phase, 'prepared');
  } finally { await fs.rm(root, { recursive: true, force: true }); }
});

test('journal hashes large asset originals, stages and recovery targets in bounded reads', async () => {
  const { root } = await fixture();
  const target = path.join(root, 'large.bin');
  const oldData = Buffer.alloc(800000, 17);
  const newData = Buffer.alloc(900000, 42);
  await fs.writeFile(target, oldData);
  let largestRead = 0;
  let hashReads = 0;
  const wrappedFs = new Proxy(fs, {
    get(object, property) {
      if (property === 'readFile') return async (candidate, ...args) => {
        assert.equal(path.basename(candidate), JOURNAL_NAME, 'only journal JSON may be read in full');
        return fs.readFile(candidate, ...args);
      };
      if (property === 'open') return async (candidate, ...args) => {
        const handle = await fs.open(candidate, ...args);
        return new Proxy(handle, {
          get(h, key) {
            if (key === 'read') return async (buffer, start, length, position) => {
              largestRead = Math.max(largestRead, length);
              hashReads++;
              return h.read(buffer, start, length, position);
            };
            const value = h[key];
            return typeof value === 'function' ? value.bind(h) : value;
          },
        });
      };
      const value = object[property];
      return typeof value === 'function' ? value.bind(object) : value;
    },
  });
  const journal = createProjectTransactionJournal({ fs: wrappedFs, rootPath: root });
  try {
    const result = await journal.write([{ targetPath: target, data: newData }]);
    assert.equal(result.committed, true);
    assert.deepEqual(await fs.readFile(target), newData);
    assert.ok(hashReads > 4);
    assert.ok(largestRead <= 256 * 1024);
    assert.deepEqual(await fs.readdir(root), ['large.bin']);
  } finally { await fs.rm(root, { recursive: true, force: true }); }
});

test('journal rejects an original that disappears before its digest is captured', async () => {
  const { root } = await fixture();
  const target = path.join(root, 'disappearing.bin');
  await fs.writeFile(target, 'original');
  const wrappedFs = new Proxy(fs, {
    get(object, property) {
      if (property === 'open') return async (candidate, ...args) => {
        if (candidate === target && args[0] === 'r') await fs.unlink(target);
        return fs.open(candidate, ...args);
      };
      const value = object[property];
      return typeof value === 'function' ? value.bind(object) : value;
    },
  });
  const journal = createProjectTransactionJournal({ fs: wrappedFs, rootPath: root });
  try {
    await assert.rejects(journal.write([{ targetPath: target, data: 'replacement' }]), { code: 'ENOENT' });
    assert.deepEqual(await fs.readdir(root), []);
  } finally { await fs.rm(root, { recursive: true, force: true }); }
});

test('file-backed backup copies the original before replacing it in the same journal transaction', async () => {
  const { root } = await fixture();
  const { createHash } = require('node:crypto');
  const source = path.join(root, 'clip.bin'), backup = path.join(root, 'conflicts', 'clip.bin');
  const original = Buffer.alloc(1024 * 1024 + 19, 42);
  await fs.writeFile(source, original);
  let largestRead = 0, largestWrite = 0;
  const wrappedFs = new Proxy(fs, {
    get(object, property) {
      if (property === 'readFile') return async (candidate, ...args) => {
        assert.equal(path.basename(candidate), JOURNAL_NAME);
        return fs.readFile(candidate, ...args);
      };
      if (property === 'open') return async (...args) => {
        const handle = await fs.open(...args);
        return new Proxy(handle, {
          get(h, key) {
            if (key === 'read') return (buffer, start, length, position) => {
              largestRead = Math.max(largestRead, length);
              return h.read(buffer, start, length, position);
            };
            if (key === 'write') return (buffer, start, length, position) => {
              largestWrite = Math.max(largestWrite, length);
              return h.write(buffer, start, Math.max(1, Math.floor(length / 2)), position);
            };
            const value = h[key]; return typeof value === 'function' ? value.bind(h) : value;
          },
        });
      };
      const value = object[property]; return typeof value === 'function' ? value.bind(object) : value;
    },
  });
  const journal = createProjectTransactionJournal({ fs: wrappedFs, rootPath: root });
  try {
    const result = await journal.write([
      { targetPath: source, data: 'replacement' },
      { targetPath: backup, sourcePath: source, sourceSize: original.length, sourceSha256: createHash('sha256').update(original).digest('hex') },
    ]);
    assert.equal(result.committed, true);
    assert.deepEqual(await fs.readFile(backup), original);
    assert.equal(await fs.readFile(source, 'utf8'), 'replacement');
    assert.ok(largestRead <= 256 * 1024);
    assert.ok(largestWrite > 0 && largestWrite <= 256 * 1024);
  } finally { await fs.rm(root, { recursive: true, force: true }); }
});

test('file-backed source checksum mismatch rolls back all stages without changing original files', async () => {
  const { root, journal } = await fixture();
  const source = path.join(root, 'source.bin'), target = path.join(root, 'target.bin');
  await fs.writeFile(source, 'abc'); await fs.writeFile(target, 'original');
  try {
    await assert.rejects(journal.write([
      { targetPath: target, data: 'replacement' },
      { targetPath: path.join(root, 'backup.bin'), sourcePath: source, sourceSize: 3, sourceSha256: '0'.repeat(64) },
    ]), /checksum did not match/);
    assert.equal(await fs.readFile(target, 'utf8'), 'original');
    assert.equal(await fs.readFile(source, 'utf8'), 'abc');
    assert.deepEqual((await fs.readdir(root)).sort(), ['source.bin', 'target.bin']);
  } finally { await fs.rm(root, { recursive: true, force: true }); }
});

test('file-backed source rejects outside-project and same-target paths', async () => {
  const { root, journal } = await fixture();
  const source = path.join(root, 'source.bin');
  await fs.writeFile(source, 'abc');
  try {
    for (const sourcePath of [path.join(root, '..', 'outside.bin'), source]) {
      await assert.rejects(journal.write([{ targetPath: source, sourcePath, sourceSize: 3, sourceSha256: 'a'.repeat(64) }]), /Unsafe project transaction source/);
    }
    assert.equal(await fs.readFile(source, 'utf8'), 'abc');
  } finally { await fs.rm(root, { recursive: true, force: true }); }
});
