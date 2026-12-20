const test = require('node:test');
const assert = require('node:assert/strict');
const { spawn } = require('node:child_process');
const { requestChildShutdown } = require('./process-shutdown');

test('child shutdown escalates to SIGKILL when SIGTERM is ignored', async () => {
  const child = spawn(process.execPath, ['-e', "process.on('SIGTERM', () => {}); setInterval(() => {}, 1000);"], {
    stdio: 'ignore',
  });
  const exited = new Promise((resolve) => child.once('close', (code, signal) => resolve({ code, signal })));
  requestChildShutdown(child, exited, 100);
  const result = await exited;
  assert.equal(result.signal, 'SIGKILL');
});

test('child shutdown does not escalate after graceful exit', async () => {
  const calls = [];
  let resolveExit;
  const exited = new Promise((resolve) => { resolveExit = resolve; });
  const child = { kill: (signal) => { calls.push(signal); return true; } };
  requestChildShutdown(child, exited, 1000);
  resolveExit({ code: 0 });
  await exited;
  await new Promise((resolve) => setTimeout(resolve, 20));
  assert.deepEqual(calls, ['SIGTERM']);
});
