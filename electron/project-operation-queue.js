const operations = new Map();
let acquireExternalLock = null;

const configureProjectOperationLock = (acquireLock) => {
  if (acquireLock !== null && typeof acquireLock !== 'function') {
    throw new Error('Project operation lock provider must be a function or null.');
  }
  acquireExternalLock = acquireLock;
};

const acquireLocalProjectOperation = async (projectRoot) => {
  const previous = operations.get(projectRoot) || Promise.resolve();
  let unlock;
  const gate = new Promise((resolve) => { unlock = resolve; });
  const current = previous.catch(() => undefined).then(() => gate);
  operations.set(projectRoot, current);
  await previous.catch(() => undefined);
  let released = false;
  return () => {
    if (released) return;
    released = true;
    unlock();
    if (operations.get(projectRoot) === current) {
      current.then(() => { if (operations.get(projectRoot) === current) operations.delete(projectRoot); });
    }
  };
};

const acquireProjectOperation = async (projectRoot) => {
  if (typeof projectRoot !== 'string' || !projectRoot) {
    throw new Error('A project root is required to coordinate project operations.');
  }
  const releaseLocal = await acquireLocalProjectOperation(projectRoot);
  let releaseExternal = null;
  try {
    if (acquireExternalLock) releaseExternal = await acquireExternalLock(projectRoot);
  } catch (error) {
    releaseLocal();
    throw error;
  }
  let released = false;
  return async () => {
    if (released) return;
    released = true;
    try {
      if (releaseExternal) await releaseExternal();
    } finally {
      releaseLocal();
    }
  };
};

const runProjectOperation = async (projectRoot, operation) => {
  if (typeof projectRoot !== 'string' || !projectRoot) {
    throw new Error('A project root is required to coordinate project operations.');
  }
  if (typeof operation !== 'function') {
    throw new Error('A project operation callback is required.');
  }
  const release = await acquireProjectOperation(projectRoot);
  try {
    return await operation();
  } finally {
    await release();
  }
};

module.exports = { runProjectOperation, acquireProjectOperation, configureProjectOperationLock };
