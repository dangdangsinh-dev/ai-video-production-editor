const { randomUUID } = require('node:crypto');
const os = require('node:os');
const path = require('node:path');

const LOCK_DIRECTORY = '.creative-studio-operation.lock';
const OWNER_FILE = 'owner.json';
const missing = (error) => error && error.code === 'ENOENT';

const createProjectOperationLock = ({
  fs,
  hostname = os.hostname(),
  pid = process.pid,
  kill = process.kill,
  timeoutMs = 30000,
  pollIntervalMs = 50,
} = {}) => {
  if (!fs || typeof fs.mkdir !== 'function' || typeof fs.open !== 'function') {
    throw new Error('Filesystem adapter is required for project operation locking.');
  }
  if (!Number.isInteger(timeoutMs) || timeoutMs < 0 ||
      !Number.isInteger(pollIntervalMs) || pollIntervalMs < 1) {
    throw new Error('Project lock timeout and polling interval are invalid.');
  }

  const pause = (duration) => new Promise((resolve) => setTimeout(resolve, duration));
  const syncDirectory = async (directory) => {
    if (process.platform === 'win32') return;
    const handle = await fs.open(directory, 'r');
    try { await handle.sync(); } finally { await handle.close(); }
  };
  const readOwner = async (lockPath) => {
    const ownerPath = path.join(lockPath, OWNER_FILE);
    // A contender can observe the old lock disappearing and a new owner
    // publishing at the same canonical path. Compare directory identity before
    // treating a missing owner record as corruption; otherwise that ABA window
    // can spuriously abort a valid cross-process acquisition.
    for (let attempt = 0; attempt < 4; attempt += 1) {
      const lockInfoBefore = await fs.lstat(lockPath).catch((error) => {
        if (missing(error)) return null;
        throw error;
      });
      if (!lockInfoBefore) return null;
      if (lockInfoBefore.isSymbolicLink() || !lockInfoBefore.isDirectory()) {
        throw new Error('Project lock path is not a real directory; automatic takeover is unsafe.');
      }

      let info;
      try {
        info = await fs.lstat(ownerPath);
      } catch (error) {
        if (!missing(error)) throw error;
        const lockInfoAfter = await fs.lstat(lockPath).catch((lockError) => {
          if (missing(lockError)) return null;
          throw lockError;
        });
        if (!lockInfoAfter) return null;
        if (lockInfoBefore.dev !== lockInfoAfter.dev || lockInfoBefore.ino !== lockInfoAfter.ino) {
          await pause(1);
          continue;
        }
        throw new Error('Project lock has no owner record; automatic takeover is unsafe. Inspect and remove the stale lock manually.');
      }

      if (info.isSymbolicLink() || !info.isFile()) {
        throw new Error('Project lock owner record is not a regular file; automatic takeover is unsafe.');
      }
      let rawOwner;
      try {
        rawOwner = await fs.readFile(ownerPath, 'utf8');
      } catch (error) {
        const lockInfoAfter = await fs.lstat(lockPath).catch((lockError) => {
          if (missing(lockError)) return null;
          throw lockError;
        });
        if (!lockInfoAfter) return null;
        if (lockInfoBefore.dev !== lockInfoAfter.dev || lockInfoBefore.ino !== lockInfoAfter.ino) {
          await pause(1);
          continue;
        }
        throw new Error('Project lock owner record is invalid; automatic takeover is unsafe.');
      }

      let owner;
      try { owner = JSON.parse(rawOwner); } catch (_error) {
        throw new Error('Project lock owner record is invalid; automatic takeover is unsafe.');
      }
      if (!owner || typeof owner.token !== 'string' || !owner.token ||
          typeof owner.hostname !== 'string' || !owner.hostname ||
          !Number.isSafeInteger(owner.pid) || owner.pid < 1) {
        throw new Error('Project lock owner record is incomplete; automatic takeover is unsafe.');
      }
      return owner;
    }
    throw new Error('Project lock changed repeatedly while reading its owner; retry the operation.');
  };

  const isOwnerAlive = (owner) => {
    if (owner.hostname !== hostname) return true;
    try {
      kill(owner.pid, 0);
      return true;
    } catch (error) {
      if (error && error.code === 'ESRCH') return false;
      // EPERM means the process exists but cannot be signalled by this user.
      return true;
    }
  };

  const reclaimIfStale = async (lockPath) => {
    const owner = await readOwner(lockPath);
    if (!owner) return true;
    if (isOwnerAlive(owner)) return false;

    // A read-then-rename of the whole lock directory has an ABA race: another
    // contender can reclaim the observed stale directory and publish a new
    // owner before this process renames the canonical path. That could move a
    // live owner's lock out of the way. Fail closed until reclamation can use
    // a compare-and-swap protocol that preserves the canonical lock path.
    throw new Error(
      `Project operation lock owner PID ${owner.pid} on ${owner.hostname} is confirmed stopped; automatic reclamation is disabled to prevent concurrent ownership races. Inspect and remove ${lockPath} manually.`,
    );
  };

  const acquire = async (rootPath) => {
    if (typeof rootPath !== 'string' || !path.isAbsolute(rootPath)) {
      throw new Error('An absolute project root is required for cross-process locking.');
    }
    const root = await fs.realpath(rootPath);
    const rootInfo = await fs.lstat(root);
    if (rootInfo.isSymbolicLink() || !rootInfo.isDirectory()) {
      throw new Error('Project lock root must be a real directory.');
    }
    const lockPath = path.join(root, LOCK_DIRECTORY);
    const owner = { version: 1, token: randomUUID(), pid, hostname, createdAt: new Date().toISOString() };
    const deadline = Date.now() + timeoutMs;

    while (true) {
      // Fully prepare ownership metadata in a unique staging directory before
      // publishing the canonical lock with one atomic rename. A crash during
      // preparation can therefore leave only an ignored staging directory,
      // never an ownerless canonical lock that blocks the project forever.
      const stagingPath = path.join(
        root,
        `.creative-studio-operation.lock.pending.${pid}.${owner.token}`,
      );
      try {
        await fs.mkdir(stagingPath, { mode: 0o700 });
        const ownerPath = path.join(stagingPath, OWNER_FILE);
        const handle = await fs.open(ownerPath, 'wx', 0o600);
        try {
          await handle.writeFile(JSON.stringify(owner), { encoding: 'utf8' });
          await handle.sync();
        } finally {
          await handle.close();
        }
        await syncDirectory(stagingPath);
        // Do not let rename replace a pre-existing symlink or other object at
        // the canonical path. The follow-up lstat remains the authoritative
        // type check; the staging directory is discarded on any collision.
        const existingLock = await fs.lstat(lockPath).catch((error) => {
          if (missing(error)) return null;
          throw error;
        });
        if (existingLock) {
          await fs.rm(stagingPath, { recursive: true, force: true });
        } else {
          try {
            // Directory rename is atomic. If another process already published
            // the canonical directory, the platform rejects this rename.
            await fs.rename(stagingPath, lockPath);
          } catch (error) {
            await fs.rm(stagingPath, { recursive: true, force: true }).catch(() => undefined);
            if (!error || !['EEXIST', 'ENOTEMPTY'].includes(error.code)) throw error;
          }
        }
        const published = await fs.lstat(lockPath).catch((error) => {
          if (missing(error)) return null;
          throw error;
        });
        if (published) {
          if (published.isSymbolicLink() || !published.isDirectory()) {
            throw new Error('Project operation lock path is not a real directory; refusing access.');
          }
          const publishedOwner = await readOwner(lockPath);
          if (publishedOwner && publishedOwner.token === owner.token) {
            try {
              await syncDirectory(root);
            } catch (error) {
              await fs.rm(lockPath, { recursive: true, force: true }).catch(() => undefined);
              throw error;
            }
            let released = false;
            return async () => {
              if (released) return;
              released = true;
              const current = await readOwner(lockPath).catch((error) => {
                if (missing(error)) return null;
                throw error;
              });
              if (!current || current.token !== owner.token) return;
              // Remove the canonical lock with one atomic rename. Recursive
              // deletion in-place exposes a window where the directory still
              // exists but owner.json has already disappeared; contenders
              // correctly fail closed on that state, so never delete in-place.
              const releasePath = path.join(
                root,
                `.creative-studio-operation.lock.pending.release.${pid}.${owner.token}`,
              );
              try {
                await fs.rename(lockPath, releasePath);
              } catch (error) {
                if (missing(error)) return;
                throw error;
              }

              // Verify the moved directory still belongs to this lease before
              // deleting it. If ownership changed unexpectedly, restore it
              // when possible and fail closed rather than deleting another
              // process's lock.
              const movedOwner = await readOwner(releasePath);
              if (!movedOwner || movedOwner.token !== owner.token) {
                const canonical = await fs.lstat(lockPath).catch((error) => {
                  if (missing(error)) return null;
                  throw error;
                });
                if (!canonical) await fs.rename(releasePath, lockPath).catch(() => undefined);
                throw new Error('Project operation lock ownership changed during release; refusing to remove it.');
              }
              await fs.rm(releasePath, { recursive: true });
              await syncDirectory(root);
            };
          }
        }
      } catch (error) {
        await fs.rm(stagingPath, { recursive: true, force: true }).catch(() => undefined);
        throw error;
      }

      const lockInfo = await fs.lstat(lockPath).catch((error) => {
        if (missing(error)) return null;
        throw error;
      });
      if (!lockInfo) continue;
      if (lockInfo.isSymbolicLink() || !lockInfo.isDirectory()) {
        throw new Error('Project operation lock path is not a real directory; refusing access.');
      }
      if (await reclaimIfStale(lockPath)) continue;
      if (Date.now() >= deadline) {
        let holder = 'another process';
        try {
          const current = await readOwner(lockPath);
          holder = `PID ${current.pid} on ${current.hostname}`;
        } catch (error) {
          holder = error.message;
        }
        throw new Error(`Timed out waiting for project operation lock held by ${holder}.`);
      }
      await pause(pollIntervalMs);
    }
  };

  return { acquire };
};

module.exports = { createProjectOperationLock, LOCK_DIRECTORY };
