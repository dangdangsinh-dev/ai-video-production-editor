const { createHash, randomUUID } = require('node:crypto');
const path = require('node:path');

const JOURNAL_NAME = '.creative-studio-transaction.json';
const missing = (error) => error && error.code === 'ENOENT';
const digest = (data) => createHash('sha256').update(data).digest('hex');

// Hash existing and staged files without loading complete videos into memory.
// Callers have already validated the transaction paths and file types.
const FILE_HASH_CHUNK_BYTES = 256 * 1024;
const digestFile = async (fs, target) => {
  const handle = await fs.open(target, 'r');
  try {
    const initial = await handle.stat();
    if (!initial.isFile()) throw new Error('Transaction hash target is not a regular file.');
    const hash = createHash('sha256');
    const buffer = Buffer.allocUnsafe(Math.min(FILE_HASH_CHUNK_BYTES, initial.size));
    let offset = 0;
    while (offset < initial.size) {
      const length = Math.min(buffer.length, initial.size - offset);
      const { bytesRead } = await handle.read(buffer, 0, length, offset);
      if (bytesRead <= 0) throw new Error('Transaction file changed while hashing.');
      hash.update(buffer.subarray(0, bytesRead));
      offset += bytesRead;
    }
    const final = await handle.stat();
    if (initial.size !== final.size || initial.mtimeMs !== final.mtimeMs || initial.ctimeMs !== final.ctimeMs) {
      throw new Error('Transaction file changed while hashing.');
    }
    return hash.digest('hex');
  } finally {
    await handle.close();
  }
};
const exists = async (fs, target) => {
  try { await fs.lstat(target); return true; } catch (error) {
    if (missing(error)) return false;
    throw error;
  }
};

const withinRoot = (root, target) => {
  const relative = path.relative(root, target);
  return relative !== '' && relative !== '..' && !relative.startsWith(`..${path.sep}`) && !path.isAbsolute(relative);
};

const createProjectTransactionJournal = ({ fs, rootPath }) => {
  if (!fs || !path.isAbsolute(rootPath)) throw new Error('Filesystem and absolute project root are required.');
  const root = path.resolve(rootPath);
  const journalPath = path.join(root, JOURNAL_NAME);

  // Flush file contents before publishing their directory entries. Directory
  // fsync is available on POSIX; Windows does not expose a portable equivalent
  // through Node's file-handle API, so Windows retains atomic-rename semantics
  // without a power-loss durability guarantee for directory metadata.
  const syncDirectory = async (directory) => {
    if (process.platform === 'win32') return;
    const handle = await fs.open(directory, 'r');
    try { await handle.sync(); } finally { await handle.close(); }
  };

  const writeAndSync = async (target, data, options = {}) => {
    const handle = await fs.open(target, options.flag || 'wx', options.mode || 0o600);
    try {
      if (typeof data === 'string') {
        await handle.writeFile(data, { encoding: options.encoding || 'utf8' });
      } else {
        await handle.writeFile(data);
      }
      await handle.sync();
    } finally {
      await handle.close();
    }
  };

  // Copy a verified on-disk source into the normal journal stage, without
  // materializing all bytes. Source is never renamed or deleted.
  const copyAndSync = async (source, stage, expectedSize, expectedSha256) => {
    await assertSafeParents(source);
    const before = await fs.lstat(source);
    if (!before.isFile() || before.isSymbolicLink() || before.size !== expectedSize) {
      throw new Error('Transaction source is not the expected regular file.');
    }
    const input = await fs.open(source, 'r');
    try {
      const initial = await input.stat();
      const same = (stat) => stat.isFile() && stat.size === before.size &&
        stat.dev === before.dev && stat.ino === before.ino &&
        stat.mtimeMs === before.mtimeMs && stat.ctimeMs === before.ctimeMs;
      if (!same(initial)) throw new Error('Transaction source changed before copying.');
      const output = await fs.open(stage, 'wx', 0o600);
      try {
        const hash = createHash('sha256');
        const buffer = Buffer.allocUnsafe(Math.min(FILE_HASH_CHUNK_BYTES, expectedSize));
        let offset = 0;
        while (offset < expectedSize) {
          const length = Math.min(buffer.length, expectedSize - offset);
          const { bytesRead } = await input.read(buffer, 0, length, offset);
          if (!Number.isInteger(bytesRead) || bytesRead <= 0 || bytesRead > length) throw new Error('Transaction source changed while copying.');
          hash.update(buffer.subarray(0, bytesRead));
          let written = 0;
          while (written < bytesRead) {
            const { bytesWritten } = await output.write(buffer, written, bytesRead - written, offset + written);
            if (!Number.isInteger(bytesWritten) || bytesWritten <= 0 || bytesWritten > bytesRead - written) throw new Error('Transaction stage write failed.');
            written += bytesWritten;
          }
          offset += bytesRead;
        }
        if (!same(await input.stat()) || !same(await fs.lstat(source)) || hash.digest('hex') !== expectedSha256) {
          throw new Error('Transaction source changed or checksum did not match.');
        }
        await output.sync();
      } finally { await output.close(); }
    } finally { await input.close(); }
  };

  const assertSafeParents = async (target) => {
    const relativeParent = path.relative(root, path.dirname(target));
    let current = root;
    const rootInfo = await fs.lstat(root);
    if (!rootInfo.isDirectory() || rootInfo.isSymbolicLink()) throw new Error('Project root is not a real directory.');
    for (const segment of relativeParent.split(path.sep).filter(Boolean)) {
      current = path.join(current, segment);
      try {
        const info = await fs.lstat(current);
        if (info.isSymbolicLink() || !info.isDirectory()) throw new Error('Transaction path contains an unsafe parent directory.');
      } catch (error) {
        if (!missing(error)) throw error;
        break;
      }
    }
  };

  const assertRegularOrMissing = async (target, label) => {
    try {
      const info = await fs.lstat(target);
      if (info.isSymbolicLink() || !info.isFile()) throw new Error(`Transaction ${label} is not a regular file.`);
      return true;
    } catch (error) {
      if (missing(error)) return false;
      throw error;
    }
  };

  const persist = async (manifest) => {
    const tempPath = path.join(root, `.${JOURNAL_NAME}.${process.pid}.${randomUUID()}.tmp`);
    const markPublished = (error) => {
      error.transactionManifestPublished = true;
      return error;
    };
    try {
      await writeAndSync(tempPath, JSON.stringify(manifest), { encoding: 'utf8', flag: 'wx', mode: 0o600 });
      try {
        await fs.rename(tempPath, journalPath);
      } catch (error) {
        // A filesystem adapter can report failure after rename took effect.
        // Verify the exact transaction/phase before treating publication as complete.
        try {
          const published = JSON.parse(await fs.readFile(journalPath, 'utf8'));
          if (published.id === manifest.id && published.phase === manifest.phase) throw markPublished(error);
        } catch (verificationError) {
          if (verificationError === error) throw error;
        }
        throw error;
      }
      try {
        await syncDirectory(root);
      } catch (error) {
        // Do not clean rollback data while durability of the committed directory
        // entry is uncertain. A later recovery can safely reconcile this journal.
        throw markPublished(error);
      }
    } finally {
      await fs.unlink(tempPath).catch((error) => { if (!missing(error)) throw error; });
    }
  };

  const validateManifest = (manifest) => {
    if (!manifest || manifest.version !== 1 || manifest.root !== root || !/^[0-9a-f-]{36}$/i.test(manifest.id) ||
        !['prepared', 'committed'].includes(manifest.phase) || !Array.isArray(manifest.entries) ||
        manifest.entries.length > 10000) {
      throw new Error('Project transaction journal has an unsupported or invalid format.');
    }
    const seen = new Set();
    for (const entry of manifest.entries) {
      if (!entry || typeof entry.target !== 'string' || typeof entry.stage !== 'string' ||
          typeof entry.backup !== 'string' || typeof entry.hadOriginal !== 'boolean' ||
          (entry.remove !== undefined && typeof entry.remove !== 'boolean') ||
          (entry.originalSha256 !== undefined && (typeof entry.originalSha256 !== 'string' || !/^[a-f0-9]{64}$/.test(entry.originalSha256))) ||
          typeof entry.sha256 !== 'string' || !/^[a-f0-9]{64}$/.test(entry.sha256)) {
        throw new Error('Project transaction journal contains an invalid entry.');
      }
      const target = path.resolve(root, entry.target);
      const stage = path.resolve(root, entry.stage);
      const backup = path.resolve(root, entry.backup);
      const base = path.basename(target);
      const normalizedTarget = path.relative(root, target);
      const normalizedStage = path.relative(root, stage);
      const normalizedBackup = path.relative(root, backup);
      const expectedStage = `.${base}.${manifest.id}.stage`;
      const expectedBackup = `.${base}.${manifest.id}.backup`;
      if (!withinRoot(root, target) || target === journalPath || path.isAbsolute(entry.target) ||
          normalizedTarget !== entry.target || normalizedStage !== entry.stage || normalizedBackup !== entry.backup ||
          entry.target.split(/[\\/]/).some((part) => !part || part === '.' || part === '..') ||
          path.dirname(stage) !== path.dirname(target) || path.dirname(backup) !== path.dirname(target) ||
          path.basename(stage) !== expectedStage || path.basename(backup) !== expectedBackup ||
          seen.has(target)) {
        throw new Error('Project transaction journal contains an unsafe path.');
      }
      for (const existing of seen) {
        if (withinRoot(existing, target) || withinRoot(target, existing)) {
          throw new Error('Project transaction journal contains overlapping file paths.');
        }
      }
      seen.add(target);
    }
    return manifest;
  };

  const recover = async () => {
    if (!await exists(fs, journalPath)) return { recovered: false, phase: null };
    const journalInfo = await fs.lstat(journalPath);
    if (journalInfo.isSymbolicLink() || !journalInfo.isFile()) {
      throw new Error('Project transaction journal is not a regular file; recovery stopped.');
    }
    const raw = await fs.readFile(journalPath, 'utf8');
    let manifest;
    try { manifest = validateManifest(JSON.parse(raw)); } catch (error) {
      throw new Error(`Project transaction journal cannot be trusted; recovery stopped: ${error.message}`);
    }

    for (const entry of manifest.entries) {
      await assertSafeParents(path.resolve(root, entry.target));
      await assertSafeParents(path.resolve(root, entry.stage));
      await assertSafeParents(path.resolve(root, entry.backup));
    }

    if (manifest.phase === 'committed') {
      const committedEntries = [];
      for (const entry of manifest.entries) {
        const stage = path.resolve(root, entry.stage);
        const backup = path.resolve(root, entry.backup);
        const target = path.resolve(root, entry.target);
        if (entry.remove) {
          if (await assertRegularOrMissing(target, 'deleted target')) throw new Error('Deleted project transaction target reappeared; cleanup stopped.');
          if (entry.hadOriginal && entry.originalSha256 && await assertRegularOrMissing(backup, 'deletion backup')) {
            if (await digestFile(fs, backup) !== entry.originalSha256) throw new Error('Deleted project transaction backup changed; cleanup stopped.');
          }
          committedEntries.push({ stage, backup });
          continue;
        }
        if (!await assertRegularOrMissing(target, 'committed target')) {
          throw new Error('Committed project transaction target is missing; cleanup stopped.');
        }
        if (entry.hadOriginal && entry.originalSha256 && await assertRegularOrMissing(backup, 'backup')) {
          if (await digestFile(fs, backup) !== entry.originalSha256) throw new Error('Committed project transaction backup changed; cleanup stopped.');
        }
        const fileHash = await digestFile(fs, target);
        if (fileHash !== entry.sha256) {
          throw new Error('Committed project transaction target changed; cleanup stopped.');
        }
        committedEntries.push({ stage, backup });
      }

      // Once the committed manifest is durable, cleanup is housekeeping, not rollback.
      // Keep the journal until every artifact has been removed so a later recovery can retry.
      const cleanupErrors = [];
      for (const { stage, backup } of committedEntries) {
        for (const artifact of [stage, backup]) {
          try {
            await fs.unlink(artifact);
            await syncDirectory(path.dirname(artifact));
          } catch (error) {
            if (!missing(error)) cleanupErrors.push(error);
          }
        }
      }
      if (cleanupErrors.length > 0) {
        return { recovered: true, phase: 'committed', cleanupPending: true };
      }
      try {
        await fs.unlink(journalPath);
        await syncDirectory(root);
      } catch (error) {
        if (!missing(error)) return { recovered: true, phase: 'committed', cleanupPending: true };
      }
      return { recovered: true, phase: 'committed', cleanupPending: false };
    } else {
      for (const entry of [...manifest.entries].reverse()) {
        const target = path.resolve(root, entry.target);
        const stage = path.resolve(root, entry.stage);
        const backup = path.resolve(root, entry.backup);
        const backupExists = await assertRegularOrMissing(backup, 'backup');
        const stageExists = await assertRegularOrMissing(stage, 'staging file');
        if (entry.remove) {
          if (entry.hadOriginal && backupExists) {
            if (entry.originalSha256 && await digestFile(fs, backup) !== entry.originalSha256) throw new Error('Original project deletion backup changed; recovery preserved it.');
            if (await assertRegularOrMissing(target, 'deletion rollback target')) throw new Error('Unexpected file occupies a deletion target; recovery preserved it.');
            await fs.rename(backup, target);
            await syncDirectory(path.dirname(target));
          } else if (entry.hadOriginal) {
            const targetExists = await assertRegularOrMissing(target, 'deletion rollback target');
            if (!targetExists) throw new Error('Original project file is missing and its transaction backup is unavailable.');
            if (entry.originalSha256 && await digestFile(fs, target) !== entry.originalSha256) throw new Error('Original project file changed during deletion recovery; recovery preserved it.');
          }
          await fs.unlink(stage).then(() => syncDirectory(path.dirname(stage))).catch((error) => { if (!missing(error)) throw error; });
          await fs.unlink(backup).then(() => syncDirectory(path.dirname(backup))).catch((error) => { if (!missing(error)) throw error; });
          continue;
        }
        if (entry.hadOriginal && backupExists) {
          if (entry.originalSha256 && await digestFile(fs, backup) !== entry.originalSha256) throw new Error('Original project transaction backup changed; recovery preserved it.');
          if (await exists(fs, target)) {
            const fileHash = await digestFile(fs, target);
            if (fileHash !== entry.sha256) {
              throw new Error('Unrecognized file occupies a transaction target; recovery preserved it.');
            }
            await fs.unlink(target);
            await syncDirectory(path.dirname(target));
          }
          await fs.rename(backup, target);
          await syncDirectory(path.dirname(target));
        } else if (entry.hadOriginal && !(await exists(fs, target))) {
          throw new Error('Original project file is missing and its transaction backup is unavailable.');
        } else if (entry.hadOriginal && entry.originalSha256 && await digestFile(fs, target) !== entry.originalSha256) {
          throw new Error('Original project file changed before recovery; recovery preserved it.');
        } else if (!entry.hadOriginal && stageExists && await exists(fs, target)) {
          throw new Error('Unexpected file appeared before a new transaction target was installed; recovery preserved it.');
        } else if (!entry.hadOriginal && !stageExists && await exists(fs, target)) {
          const fileHash = await digestFile(fs, target);
          if (fileHash !== entry.sha256) {
            throw new Error('Unrecognized file appeared at a transaction target; recovery preserved it.');
          }
          await fs.unlink(target);
          await syncDirectory(path.dirname(target));
        }
        await fs.unlink(stage).then(() => syncDirectory(path.dirname(stage))).catch((error) => { if (!missing(error)) throw error; });
        await fs.unlink(backup).then(() => syncDirectory(path.dirname(backup))).catch((error) => { if (!missing(error)) throw error; });
      }
    }
    await fs.unlink(journalPath);
    await syncDirectory(root);
    return { recovered: true, phase: manifest.phase, cleanupPending: false };
  };

  const write = async (assets) => {
    if (!Array.isArray(assets)) throw new Error('Project transaction assets must be an array.');
    await recover();
    if (assets.length === 0) return { written: 0 };

    const id = randomUUID();
    const seen = new Set();
    const entries = [];
    for (const asset of assets) {
      const isDelete = Boolean(asset && asset.delete === true);
      const fileBacked = asset && asset.sourcePath !== undefined;
      if (!asset || typeof asset.targetPath !== 'string' ||
          (fileBacked ? (isDelete || asset.data !== undefined || typeof asset.sourcePath !== 'string' || !path.isAbsolute(asset.sourcePath) ||
            !Number.isSafeInteger(asset.sourceSize) || asset.sourceSize < 0 ||
            typeof asset.sourceSha256 !== 'string' || !/^[a-f0-9]{64}$/.test(asset.sourceSha256))
            : (!isDelete && !Buffer.isBuffer(asset.data) && typeof asset.data !== 'string'))) {
        throw new Error('Project transaction asset is invalid.');
      }
      const target = path.resolve(asset.targetPath);
      if (!withinRoot(root, target) || target === journalPath || seen.has(target) ||
          [...seen].some((existing) => withinRoot(existing, target) || withinRoot(target, existing))) {
        throw new Error('Project transaction target is outside the project or duplicated.');
      }
      seen.add(target);
      let source;
      if (fileBacked) {
        source = path.resolve(asset.sourcePath);
        if (!withinRoot(root, source) || source === target || source === journalPath) throw new Error('Unsafe project transaction source.');
        await assertSafeParents(source);
        const info = await fs.lstat(source);
        if (!info.isFile() || info.isSymbolicLink() || info.size !== asset.sourceSize) throw new Error('Invalid project transaction source.');
      }
      await assertSafeParents(target);
      if (!isDelete) await fs.mkdir(path.dirname(target), { recursive: true });
      await assertSafeParents(target);
      let previous = false;
      let originalSha256;
      try {
        const info = await fs.lstat(target);
        if (info.isSymbolicLink() || !info.isFile()) throw new Error(`Project transaction target is not a regular file: ${target}`);
        previous = true;
      } catch (error) {
        if (!missing(error)) throw error;
      }
      // A file that disappeared during hashing is not an originally missing target.
      if (previous) originalSha256 = await digestFile(fs, target);
      const base = path.basename(target);
      entries.push({
        target: path.relative(root, target),
        stage: path.relative(root, path.join(path.dirname(target), `.${base}.${id}.stage`)),
        backup: path.relative(root, path.join(path.dirname(target), `.${base}.${id}.backup`)),
        hadOriginal: previous,
        originalSha256,
        sha256: fileBacked ? asset.sourceSha256 : isDelete ? digest(Buffer.alloc(0)) : digest(typeof asset.data === 'string' ? Buffer.from(asset.data, asset.encoding || 'utf8') : asset.data),
        source,
        sourceSize: asset.sourceSize,
        remove: isDelete,
        data: asset.data,
        encoding: asset.encoding || 'utf8',
      });
    }

    const writtenCount = entries.filter((entry) => !entry.remove).length;
    const deletedCount = entries.filter((entry) => entry.remove && entry.hadOriginal).length;
    const manifest = {
      version: 1,
      root,
      id,
      phase: 'prepared',
      entries: entries.map(({ target, stage, backup, hadOriginal, originalSha256, sha256, remove }) => ({ target, stage, backup, hadOriginal, originalSha256, sha256, remove })),
    };
    await persist(manifest);
    try {
      for (let index = 0; index < entries.length; index += 1) {
        const entry = entries[index];
        if (entry.remove) continue;
        const stagePath = path.resolve(root, entry.stage);
        if (entry.source) {
          await copyAndSync(entry.source, stagePath, entry.sourceSize, entry.sha256);
        } else if (typeof entry.data === 'string') {
          await writeAndSync(stagePath, entry.data, { encoding: entry.encoding, flag: 'wx', mode: 0o600 });
        } else {
          await writeAndSync(stagePath, entry.data, { flag: 'wx', mode: 0o600 });
        }
        await syncDirectory(path.dirname(stagePath));
      }
      for (const entry of entries) {
        const target = path.resolve(root, entry.target);
        const stage = path.resolve(root, entry.stage);
        const backup = path.resolve(root, entry.backup);
        if (entry.remove) {
          const targetExists = await assertRegularOrMissing(target, 'deletion target');
          if (entry.hadOriginal) {
            if (!targetExists) throw new Error('Original project file disappeared before transaction deletion; transaction stopped.');
            if (entry.originalSha256 && await digestFile(fs, target) !== entry.originalSha256) throw new Error('Project file changed before transaction deletion; transaction stopped.');
            await fs.rename(target, backup);
            await syncDirectory(path.dirname(target));
          } else if (targetExists) {
            throw new Error('Unexpected file appeared before a new transaction deletion; transaction stopped.');
          }
          continue;
        }
        await assertRegularOrMissing(stage, 'staging file');
        const fileHash = await digestFile(fs, stage);
        if (fileHash !== entry.sha256) {
          throw new Error('Staged project file changed before installation; transaction stopped.');
        }
        const targetExists = await assertRegularOrMissing(target, 'target');
        if (entry.hadOriginal) {
          if (!targetExists) {
            throw new Error('Original project file disappeared before transaction installation; transaction stopped.');
          }
          if (entry.originalSha256 && await digestFile(fs, target) !== entry.originalSha256) throw new Error('Project file changed before transaction installation; transaction stopped.');
          await fs.rename(target, backup);
          await syncDirectory(path.dirname(target));
        } else if (targetExists) {
          throw new Error('Unexpected file appeared before a new transaction target was installed; transaction stopped.');
        }
        await fs.rename(stage, target);
        await syncDirectory(path.dirname(target));
      }
      await persist({ ...manifest, phase: 'committed' });
    } catch (error) {
      if (error.transactionManifestPublished) {
        return {
          written: writtenCount,
          deleted: deletedCount,
          committed: true,
          cleanupRecovered: false,
          cleanupPending: true,
        };
      }
      let recovery;
      try { recovery = await recover(); } catch (recoveryError) {
        throw new AggregateError([error, recoveryError], 'Project transaction failed and recovery was incomplete.');
      }
      // A filesystem operation can report an error after its rename has taken effect.
      // If the durable journal proves the transaction committed, report that outcome
      // rather than inviting callers to retry an already-applied save.
      if (recovery.phase === 'committed') {
        return {
          written: writtenCount,
          deleted: deletedCount,
          committed: true,
          cleanupRecovered: !recovery.cleanupPending,
          cleanupPending: Boolean(recovery.cleanupPending),
        };
      }
      throw error;
    }

    const recovery = await recover();
    return {
      written: writtenCount,
      deleted: deletedCount,
      committed: true,
      cleanupRecovered: recovery.recovered && !recovery.cleanupPending,
      cleanupPending: Boolean(recovery.cleanupPending),
    };
  };

  return { recover, write, journalPath };
};

module.exports = { createProjectTransactionJournal, JOURNAL_NAME };
