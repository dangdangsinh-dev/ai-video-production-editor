const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const os = require('node:os');
const path = require('node:path');
const { spawn } = require('node:child_process');
const { createProjectOperationLock, LOCK_DIRECTORY } = require('./project-operation-lock');

const makeProject = async () => {
  const temp = await fs.mkdtemp(path.join(os.tmpdir(), 'creative-studio-lock-'));
  const root = path.join(temp, 'project');
  await fs.mkdir(root);
  return { temp, root };
};

test('independent lock managers cannot enter the same project concurrently', async () => {
  const { temp, root } = await makeProject();
  try {
    const firstManager = createProjectOperationLock({ fs, timeoutMs: 1000, pollIntervalMs: 5 });
    const secondManager = createProjectOperationLock({ fs, timeoutMs: 1000, pollIntervalMs: 5 });
    const releaseFirst = await firstManager.acquire(root);
    let secondAcquired = false;
    const second = secondManager.acquire(root).then((release) => {
      secondAcquired = true;
      return release;
    });
    await new Promise((resolve) => setTimeout(resolve, 30));
    assert.equal(secondAcquired, false);
    await releaseFirst();
    const releaseSecond = await second;
    assert.equal(secondAcquired, true);
    await releaseSecond();
    await assert.rejects(fs.lstat(path.join(root, LOCK_DIRECTORY)), { code: 'ENOENT' });
  } finally {
    await fs.rm(temp, { recursive: true, force: true });
  }
});

test('fails closed for a confirmed-dead owner until race-safe reclamation exists', async () => {
  const { temp, root } = await makeProject();
  const lockPath = path.join(root, LOCK_DIRECTORY);
  try {
    await fs.mkdir(lockPath);
    const originalOwner = {
      version: 1, token: 'dead-owner-token', pid: 987654321, hostname: os.hostname(),
      createdAt: new Date(0).toISOString(),
    };
    await fs.writeFile(path.join(lockPath, 'owner.json'), JSON.stringify(originalOwner));
    const manager = createProjectOperationLock({
      fs,
      timeoutMs: 500,
      pollIntervalMs: 5,
      kill: (pid) => {
        if (pid === process.pid) return true;
        const error = new Error('process does not exist');
        error.code = 'ESRCH';
        throw error;
      },
    });
    await assert.rejects(manager.acquire(root), /confirmed stopped.*automatic reclamation is disabled/);
    assert.deepEqual(JSON.parse(await fs.readFile(path.join(lockPath, 'owner.json'), 'utf8')), originalOwner);
    assert.equal((await fs.lstat(lockPath)).isDirectory(), true);
    const names = await fs.readdir(root);
    assert.equal(names.some((name) => name.startsWith('.creative-studio-stale-lock.')), false);
  } finally {
    await fs.rm(temp, { recursive: true, force: true });
  }
});

test('fails closed when a lock owner record is missing or malformed', async () => {
  const { temp, root } = await makeProject();
  const lockPath = path.join(root, LOCK_DIRECTORY);
  try {
    await fs.mkdir(lockPath);
    await fs.writeFile(path.join(lockPath, 'owner.json'), '{invalid');
    const manager = createProjectOperationLock({ fs, timeoutMs: 20, pollIntervalMs: 5 });
    await assert.rejects(manager.acquire(root), /owner record is invalid/);
    await fs.rm(path.join(lockPath, 'owner.json'));
    await assert.rejects(manager.acquire(root), /no owner record/);
  } finally {
    await fs.rm(temp, { recursive: true, force: true });
  }
});

test('does not release a lock after its ownership token has changed', async () => {
  const { temp, root } = await makeProject();
  const lockPath = path.join(root, LOCK_DIRECTORY);
  try {
    const manager = createProjectOperationLock({ fs });
    const release = await manager.acquire(root);
    const ownerPath = path.join(lockPath, 'owner.json');
    const owner = JSON.parse(await fs.readFile(ownerPath, 'utf8'));
    owner.token = 'different-owner';
    await fs.writeFile(ownerPath, JSON.stringify(owner));
    await release();
    assert.equal((await fs.lstat(lockPath)).isDirectory(), true);
  } finally {
    await fs.rm(temp, { recursive: true, force: true });
  }
});

test('rejects a symbolic-link lock directory', async () => {
  const { temp, root } = await makeProject();
  const outside = path.join(temp, 'outside');
  const lockPath = path.join(root, LOCK_DIRECTORY);
  try {
    await fs.mkdir(outside);
    await fs.symlink(outside, lockPath);
    const manager = createProjectOperationLock({ fs, timeoutMs: 20, pollIntervalMs: 5 });
    await assert.rejects(manager.acquire(root), /not a real directory/);
  } finally {
    await fs.rm(temp, { recursive: true, force: true });
  }
});


test('does not reclaim a lock owned by another host and times out with holder details', async () => {
  const { temp, root } = await makeProject();
  const lockPath = path.join(root, LOCK_DIRECTORY);
  try {
    await fs.mkdir(lockPath);
    await fs.writeFile(path.join(lockPath, 'owner.json'), JSON.stringify({
      version: 1, token: 'remote-owner-token', pid: 4321, hostname: 'another-host',
      createdAt: new Date(0).toISOString(),
    }));
    const manager = createProjectOperationLock({ fs, hostname: 'local-host', timeoutMs: 15, pollIntervalMs: 2 });
    await assert.rejects(manager.acquire(root), /Timed out waiting.*PID 4321 on another-host/);
    assert.equal(JSON.parse(await fs.readFile(path.join(lockPath, 'owner.json'), 'utf8')).token, 'remote-owner-token');
  } finally {
    await fs.rm(temp, { recursive: true, force: true });
  }
});

test('does not publish an ownerless canonical lock when owner metadata creation fails', async () => {
  const { temp, root } = await makeProject();
  try {
    const failingFs = new Proxy(fs, {
      get(target, property) {
        if (property === 'open') {
          return async (filePath, ...args) => {
            if (String(filePath).endsWith(path.sep + 'owner.json')) {
              const error = new Error('simulated owner metadata write failure');
              error.code = 'EIO';
              throw error;
            }
            return target.open(filePath, ...args);
          };
        }
        const value = Reflect.get(target, property, target);
        return typeof value === 'function' ? value.bind(target) : value;
      },
    });
    const manager = createProjectOperationLock({ fs: failingFs });
    await assert.rejects(manager.acquire(root), /simulated owner metadata write failure/);
    const names = await fs.readdir(root);
    assert.equal(names.includes(LOCK_DIRECTORY), false);
    assert.equal(names.some((name) => name.startsWith('.creative-studio-operation.lock.pending.')), false);
  } finally {
    await fs.rm(temp, { recursive: true, force: true });
  }
});

test('serializes independent Node processes against the same project root', async () => {
  const { temp, root } = await makeProject();
  const childScript = `
    const { createProjectOperationLock } = require(${JSON.stringify(path.join(__dirname, 'project-operation-lock.js'))});
    const fs = require('node:fs/promises');
    (async () => {
      const manager = createProjectOperationLock({ fs, timeoutMs: 1500, pollIntervalMs: 5 });
      const release = await manager.acquire(process.argv[1]);
      process.stdout.write('LOCKED\\n');
      process.stdin.once('data', async () => {
        await release();
        process.stdout.write('RELEASED\\n');
      });
    })().catch((error) => {
      process.stderr.write(error.stack || error.message);
      process.exitCode = 1;
    });
  `;
  let child;
  try {
    child = spawn(process.execPath, ['-e', childScript, root], { stdio: ['pipe', 'pipe', 'pipe'] });
    let stdout = '';
    let stderr = '';
    child.stdout.setEncoding('utf8');
    child.stderr.setEncoding('utf8');
    child.stdout.on('data', (chunk) => { stdout += chunk; });
    child.stderr.on('data', (chunk) => { stderr += chunk; });
    const exited = new Promise((resolve, reject) => {
      child.once('error', reject);
      child.once('exit', (code) => {
        if (code === 0) resolve();
        else reject(new Error(`Lock subprocess exited with code ${code}: ${stderr}`));
      });
    });
    const waitForOutput = async (marker) => {
      const deadline = Date.now() + 2000;
      while (!stdout.includes(marker)) {
        if (Date.now() >= deadline) throw new Error(`Timed out waiting for subprocess output ${marker}: ${stderr}`);
        await new Promise((resolve) => setTimeout(resolve, 5));
      }
    };

    await waitForOutput('LOCKED');
    const secondManager = createProjectOperationLock({ fs, timeoutMs: 1500, pollIntervalMs: 5 });
    let secondAcquired = false;
    const second = secondManager.acquire(root).then((release) => {
      secondAcquired = true;
      return release;
    });
    await new Promise((resolve) => setTimeout(resolve, 40));
    assert.equal(secondAcquired, false);
    child.stdin.end('release\\n');
    await waitForOutput('RELEASED');
    await exited;
    const releaseSecond = await second;
    assert.equal(secondAcquired, true);
    await releaseSecond();
  } finally {
    if (child && child.exitCode === null) {
      child.kill();
      await new Promise((resolve) => child.once('exit', resolve));
    }
    await fs.rm(temp, { recursive: true, force: true });
  }
});
