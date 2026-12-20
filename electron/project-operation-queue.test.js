const test = require('node:test');
const assert = require('node:assert/strict');
const { runProjectOperation } = require('./project-operation-queue');

const deferred = () => {
  let resolve;
  const promise = new Promise((done) => { resolve = done; });
  return { promise, resolve };
};

test('serializes save and load operations for the same project root', async () => {
  const order = [];
  const started = deferred();
  const firstGate = deferred();
  const first = runProjectOperation('/project/a', async () => {
    order.push('save:start');
    started.resolve();
    await firstGate.promise;
    order.push('save:end');
  });
  const second = runProjectOperation('/project/a', async () => {
    order.push('load');
  });
  await started.promise;
  assert.deepEqual(order, ['save:start']);
  firstGate.resolve();
  await Promise.all([first, second]);
  assert.deepEqual(order, ['save:start', 'save:end', 'load']);
});

test('allows independent project roots to proceed concurrently', async () => {
  const order = [];
  const started = deferred();
  const firstGate = deferred();
  const first = runProjectOperation('/project/a', async () => {
    order.push('a:start');
    started.resolve();
    await firstGate.promise;
    order.push('a:end');
  });
  const second = runProjectOperation('/project/b', async () => {
    order.push('b');
  });
  await started.promise;
  await second;
  assert.deepEqual(order, ['a:start', 'b']);
  firstGate.resolve();
  await first;
  assert.deepEqual(order, ['a:start', 'b', 'a:end']);
});

test('continues queued operations after a previous operation fails', async () => {
  const order = [];
  const first = runProjectOperation('/project/a', async () => {
    order.push('failed');
    throw new Error('expected failure');
  });
  const second = runProjectOperation('/project/a', async () => {
    order.push('recovered');
    return 'ok';
  });
  await assert.rejects(first, /expected failure/);
  assert.equal(await second, 'ok');
  assert.deepEqual(order, ['failed', 'recovered']);
});


test('holds the project queue across a multi-step leased operation', async () => {
  const { acquireProjectOperation } = require('./project-operation-queue');
  const order = [];
  const release = await acquireProjectOperation('/project/leased');
  const queued = runProjectOperation('/project/leased', async () => { order.push('queued-operation'); });
  await Promise.resolve();
  await Promise.resolve();
  assert.deepEqual(order, []);
  await release();
  await queued;
  assert.deepEqual(order, ['queued-operation']);
  const next = await acquireProjectOperation('/project/leased');
  next();
});


test('waits for asynchronous external lock release before starting the next operation', async () => {
  const { acquireProjectOperation, configureProjectOperationLock } = require('./project-operation-queue');
  const releaseGate = deferred();
  const order = [];
  let acquisitions = 0;
  configureProjectOperationLock(async () => {
    acquisitions += 1;
    if (acquisitions > 1) return async () => {};
    return async () => {
      await releaseGate.promise;
      order.push('external-release');
    };
  });
  try {
    const release = await acquireProjectOperation('/project/external-lock');
    const queued = runProjectOperation('/project/external-lock', async () => { order.push('next-operation'); });
    await Promise.resolve();
    const releasing = release();
    await Promise.resolve();
    assert.deepEqual(order, [], 'the local queue stays held until the external lock is released');
    releaseGate.resolve();
    await releasing;
    await queued;
    assert.deepEqual(order, ['external-release', 'next-operation']);
  } finally {
    configureProjectOperationLock(null);
  }
});
