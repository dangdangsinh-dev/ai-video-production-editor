const operations = new Map();

const runProjectOperation = async (projectRoot, operation) => {
  if (typeof projectRoot !== 'string' || !projectRoot) {
    throw new Error('A project root is required to coordinate project operations.');
  }
  if (typeof operation !== 'function') {
    throw new Error('A project operation callback is required.');
  }

  const previous = operations.get(projectRoot) || Promise.resolve();
  const current = previous.catch(() => undefined).then(operation);
  operations.set(projectRoot, current);
  try {
    return await current;
  } finally {
    if (operations.get(projectRoot) === current) {
      operations.delete(projectRoot);
    }
  }
};

module.exports = { runProjectOperation };
