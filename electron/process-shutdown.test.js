const test = require('node:test');
const assert = require('node:assert/strict');
const { spawn } = require('node:child_process');
const { once } = require('node:events');
const { requestChildShutdown } = require('./process-shutdown');

test('child shutdown escalates to SIGKILL when SIGTERM is ignored', async () => {
  const child = spawn(process.execPath, ['-e', "process.on('SIGTERM', () => {}); process.stdout.write('ready\\n'); setInterval(() => {}, 1000);"], {
    stdio: ['ignore', 'pipe', 'ignore'],
  });
  // Do not signal until the child has installed its SIGTERM handler.
  let output = '';
  while (!output.includes('ready')) {
    const [chunk] = await once(child.stdout, 'data');
    output += chunk.toString();
  }
  const exited = new Promise((resolve) => child.once('close', (code, signal) => resolve({ code, signal })));
  requestChildShutdown(child, exited, 150);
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

test('child shutdown escalates when the graceful signal throws', async () => {
  const calls = [];
  let resolveExit;
  const exited = new Promise((resolve) => { resolveExit = resolve; });
  const child = {
    kill: (signal) => {
      calls.push(signal);
      if (signal === 'SIGTERM') throw new Error('simulated graceful-signal failure');
      resolveExit({ code: null, signal });
      return true;
    },
  };
  // Keep the test process alive while the production escalation timer is unref'ed.
  const keepAlive = setInterval(() => {}, 1000);
  try {
    requestChildShutdown(child, exited, 10);
    const result = await exited;
    assert.deepEqual(calls, ['SIGTERM', 'SIGKILL']);
    assert.equal(result.signal, 'SIGKILL');
  } finally {
    clearInterval(keepAlive);
  }
});
