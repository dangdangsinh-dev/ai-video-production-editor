const deleteProjectFile = async ({ fs, targetPath, writeTransaction }) => {
  if (!fs || typeof fs.lstat !== 'function' || typeof writeTransaction !== 'function') {
    throw new Error('Filesystem and project transaction dependencies are required.');
  }

  let targetInfo;
  try {
    targetInfo = await fs.lstat(targetPath);
  } catch (error) {
    if (error && error.code === 'ENOENT') return { ok: true };
    throw error;
  }

  if (targetInfo.isSymbolicLink() || !targetInfo.isFile()) {
    throw new Error('Project deletion target must be a regular file.');
  }

  // Only an absent target is an idempotent no-op. Errors from the transaction
  // itself (including ENOENT during staging, backup, or journal cleanup) must
  // remain visible so callers do not mistake a failed deletion for success.
  const result = await writeTransaction([{ targetPath, delete: true }]);
  return { ok: true, cleanupPending: Boolean(result && result.cleanupPending) };
};

module.exports = { deleteProjectFile };
