const test = require('node:test');
const assert = require('node:assert/strict');
const { deleteProjectFile } = require('./project-file-operations');

const regularFile = { isSymbolicLink: () => false, isFile: () => true };

test('treats an already missing project file as an idempotent no-op', async () => {
  let transactionCalls = 0;
  const result = await deleteProjectFile({
    fs: { lstat: async () => { const error = new Error('missing'); error.code = 'ENOENT'; throw error; } },
    targetPath: '/project/missing.bin',
    writeTransaction: async () => { transactionCalls += 1; },
  });
  assert.deepEqual(result, { ok: true });
  assert.equal(transactionCalls, 0);
});

test('does not swallow ENOENT raised inside the project transaction', async () => {
  const transactionError = new Error('journal artifact disappeared');
  transactionError.code = 'ENOENT';
  await assert.rejects(
    deleteProjectFile({
      fs: { lstat: async () => regularFile },
      targetPath: '/project/existing.bin',
      writeTransaction: async () => { throw transactionError; },
    }),
    (error) => error === transactionError,
  );
});

test('returns transaction cleanup status after a successful deletion', async () => {
  let receivedAssets;
  const result = await deleteProjectFile({
    fs: { lstat: async () => regularFile },
    targetPath: '/project/existing.bin',
    writeTransaction: async (assets) => { receivedAssets = assets; return { cleanupPending: true }; },
  });
  assert.deepEqual(receivedAssets, [{ targetPath: '/project/existing.bin', delete: true }]);
  assert.deepEqual(result, { ok: true, cleanupPending: true });
});

test('rejects a non-regular deletion target without starting a transaction', async () => {
  let transactionCalls = 0;
  await assert.rejects(
    deleteProjectFile({
      fs: { lstat: async () => ({ isSymbolicLink: () => true, isFile: () => false }) },
      targetPath: '/project/link.bin',
      writeTransaction: async () => { transactionCalls += 1; },
    }),
    /regular file/,
  );
  assert.equal(transactionCalls, 0);
});
