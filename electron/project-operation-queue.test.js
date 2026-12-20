const test = require('node:test');
const assert = require('node:assert/strict');
const { runProjectOperation } = require('./project-operation-queue');

test('serializes save and load operations for the same project root', async () => {
  const order = [];
  let releaseFirst;
  const firstGate = new Promise((resolve) => { releaseFirst = resolve; });
  const first = runProjectOperation('/project/a', async () => {
    order.push('save:start');
    await firstGate;
    order.push('save:end');
  });
  const second = runProjectOperation('/project/a', async () => {
    order.push('load');
  });
  await Promise.resolve();
  assert.deepEqual(order, ['save:start']);
  releaseFirst();
  await Promise.all([first, second]);
  assert.deepEqual(order, ['save:start', 'save:end', 'load']);
});

test('allows independent project roots to proceed concurrently', async () => {
  const order = [];
  let releaseFirst;
  const firstGate = new Promise((resolve) => { releaseFirst = resolve; });
  const first = runProjectOperation('/project/a', async () => {
    order.push('a:start');
    await firstGate;
    order.push('a:end');
  });
  const second = runProjectOperation('/project/b', async () => {
    order.push('b');
  });
  await second;
  assert.deepEqual(order, ['a:start', 'b']);
  releaseFirst();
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
