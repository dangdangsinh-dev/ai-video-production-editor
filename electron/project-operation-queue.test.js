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
