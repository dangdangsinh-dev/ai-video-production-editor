const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { execFileSync } = require('child_process');
const { EventEmitter } = require('node:events');
const { PassThrough, Writable } = require('node:stream');

const { registerFxBakeIpc } = require('./fx-bake');
const { resolveProjectPath } = require('./project-path-security');

const resolveApprovedProjectPath = (root, relative, options) => resolveProjectPath(root, relative, { fs: fs.promises, ...options });

const ffmpegStatic = require('ffmpeg-static');

const makeIpc = () => {
  const handlers = new Map();
  return {
    handle: (channel, fn) => handlers.set(channel, fn),
    invoke: (channel, payload) => handlers.get(channel)({}, payload),
  };
};

test('fx bake streams RGBA frames into a ProRes intermediate', { skip: !ffmpegStatic || !fs.existsSync(ffmpegStatic) }, async () => {
  const folderPath = fs.mkdtempSync(path.join(os.tmpdir(), 'avpe-fx-bake-'));
  const ipc = makeIpc();
  registerFxBakeIpc(ipc, { getFfmpegPath: () => ffmpegStatic, resolveSourcePath: () => null, resolveApprovedProjectPath });

  const width = 64;
  const height = 36;
  const outputDir = path.join(folderPath, 'renders', 'fx');
  fs.mkdirSync(outputDir, { recursive: true });
  const publishedPath = path.join(outputDir, 'clip_a_1.mov');
  fs.writeFileSync(publishedPath, 'previous-good-render');
  const begin = await ipc.invoke('fx:bakeVideoBegin', { folderPath, name: 'clip a/1', width, height, fps: 24 });
  assert.equal(begin.ok, true, begin.error);
  assert.equal(fs.readFileSync(publishedPath, 'utf8'), 'previous-good-render', 'existing render remains available until replacement succeeds');
  for (let frame = 0; frame < 12; frame += 1) {
    const pixels = new Uint8Array(width * height * 4).fill(frame * 20);
    const sent = await ipc.invoke('fx:bakeVideoFrame', { sessionId: begin.sessionId, pixels });
    assert.equal(sent.ok, true, sent.error);
  }
  const end = await ipc.invoke('fx:bakeVideoEnd', { sessionId: begin.sessionId });
  assert.equal(end.ok, true, end.error);
  assert.ok(end.path.startsWith(path.join(folderPath, 'renders', 'fx')));
  assert.match(path.basename(end.path), /^clip_a_1\.mov$/);
  assert.equal(fs.readdirSync(outputDir).some((name) => name.endsWith('.partial.mov')), false, 'successful publish removes the temporary render');
  assert.notEqual(fs.readFileSync(publishedPath, 'utf8'), 'previous-good-render', 'successful render atomically replaces the previous output');
  const probe = execFileSync(ffmpegStatic, ['-hide_banner', '-i', end.path, '-f', 'null', '-'], { encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'] });
  assert.equal(typeof probe, 'string');
  fs.rmSync(folderPath, { recursive: true, force: true });
});

test('fx bake rejects frames of the wrong size and odd dimensions', async () => {
  const folderPath = fs.mkdtempSync(path.join(os.tmpdir(), 'avpe-fx-bake-'));
  const ipc = makeIpc();
  registerFxBakeIpc(ipc, { getFfmpegPath: () => ffmpegStatic || 'ffmpeg', resolveSourcePath: () => null, resolveApprovedProjectPath });
  const odd = await ipc.invoke('fx:bakeVideoBegin', { folderPath, name: 'odd', width: 63, height: 36, fps: 24 });
  assert.equal(odd.ok, false);
  const missing = await ipc.invoke('fx:bakeVideoFrame', { sessionId: 'nope', pixels: new Uint8Array(4) });
  assert.equal(missing.ok, false);
  const image = await ipc.invoke('fx:bakeImage', { folderPath, name: 'still', bytes: new Uint8Array([137, 80, 78, 71]) });
  assert.equal(image.ok, true);
  assert.ok(fs.existsSync(image.path));
  assert.ok(image.path.endsWith('.png'));
  const exr = await ipc.invoke('fx:bakeImage', { folderPath, name: 'plate', ext: 'exr', bytes: new Uint8Array([0x76, 0x2f, 0x31, 0x01]) });
  assert.ok(exr.ok && exr.path.endsWith('.exr'));
  const sneaky = await ipc.invoke('fx:bakeImage', { folderPath, name: 'x', ext: 'sh', bytes: new Uint8Array([1]) });
  assert.ok(sneaky.ok && sneaky.path.endsWith('.png'));
  fs.rmSync(folderPath, { recursive: true, force: true });
});

test('fx bake rejects output roots not authorized by the project path resolver', async () => {
  const folderPath = fs.mkdtempSync(path.join(os.tmpdir(), 'avpe-fx-bake-denied-'));
  const ipc = makeIpc();
  registerFxBakeIpc(ipc, {
    getFfmpegPath: () => ffmpegStatic || 'ffmpeg',
    resolveSourcePath: () => null,
    resolveApprovedProjectPath: async () => { throw new Error('Project folder has not been approved.'); },
  });
  const result = await ipc.invoke('fx:bakeDir', { folderPath, name: 'outside', extension: 'mov' });
  assert.equal(result.ok, false);
  assert.match(result.error, /not been approved/);
  assert.equal(fs.existsSync(path.join(folderPath, 'renders')), false);
  fs.rmSync(folderPath, { recursive: true, force: true });
});

test('fx bake enforces frame resource limits and exposes shutdown cleanup', async () => {
  const {
    MAX_ACTIVE_BAKE_SESSIONS,
    MAX_FRAME_WIDTH,
    MAX_FRAME_HEIGHT,
    MAX_FRAME_BYTES,
  } = require('./fx-bake');
  const folderPath = fs.mkdtempSync(path.join(os.tmpdir(), 'avpe-fx-bake-limits-'));
  const ipc = makeIpc();
  const lifecycle = registerFxBakeIpc(ipc, {
    getFfmpegPath: () => ffmpegStatic || 'ffmpeg',
    resolveSourcePath: () => null,
    resolveApprovedProjectPath,
  });
  assert.equal(MAX_ACTIVE_BAKE_SESSIONS, 2);
  assert.equal(MAX_FRAME_WIDTH, 7680);
  assert.equal(MAX_FRAME_HEIGHT, 4320);
  assert.equal(MAX_FRAME_BYTES, 7680 * 4320 * 4);
  assert.equal(typeof lifecycle.dispose, 'function');

  const invalidFps = await ipc.invoke('fx:bakeVideoBegin', {
    folderPath, name: 'invalid-fps', width: 64, height: 36, fps: 0,
  });
  assert.equal(invalidFps.ok, false);
  assert.match(invalidFps.error, /frame rate/i);

  const oversized = await ipc.invoke('fx:bakeVideoBegin', {
    folderPath, name: 'oversized', width: 7682, height: 4320, fps: 24,
  });
  assert.equal(oversized.ok, false);
  assert.match(oversized.error, /bake size/i);

  lifecycle.dispose();
  fs.rmSync(folderPath, { recursive: true, force: true });
});

test('FX bake reserves an output name until the encoder has exited', async () => {
  const folderPath = fs.mkdtempSync(path.join(os.tmpdir(), 'avpe-fx-lock-'));
  const ipc = makeIpc();
  let child;
  const spawnProcess = (_command, args) => {
    fs.writeFileSync(args[args.length - 1], 'partial render');
    child = new EventEmitter();
    child.stderr = new PassThrough();
    child.stdin = new Writable({ write(_chunk, _encoding, callback) { callback(); } });
    child.kill = () => true;
    return child;
  };
  const lifecycle = registerFxBakeIpc(ipc, {
    getFfmpegPath: () => '/fake/ffmpeg',
    resolveSourcePath: () => null,
    resolveApprovedProjectPath,
    spawnProcess,
  });
  try {
    const first = await ipc.invoke('fx:bakeVideoBegin', { folderPath, name: 'same output', width: 64, height: 36, fps: 24 });
    assert.equal(first.ok, true, first.error);
    const duplicate = await ipc.invoke('fx:bakeVideoBegin', { folderPath, name: 'same output', width: 64, height: 36, fps: 24 });
    assert.equal(duplicate.ok, false);
    assert.match(duplicate.error, /already active/i);
    const ending = ipc.invoke('fx:bakeVideoEnd', { sessionId: first.sessionId, cancel: true });
    const stillLocked = await ipc.invoke('fx:bakeVideoBegin', { folderPath, name: 'same output', width: 64, height: 36, fps: 24 });
    assert.equal(stillLocked.ok, false);
    child.emit('close', 0);
    const canceled = await ending;
    assert.equal(canceled.ok, true, canceled.error);
    const next = await ipc.invoke('fx:bakeVideoBegin', { folderPath, name: 'same output', width: 64, height: 36, fps: 24 });
    assert.equal(next.ok, true, next.error);
    const cancelNext = ipc.invoke('fx:bakeVideoEnd', { sessionId: next.sessionId, cancel: true });
    child.emit('close', 0);
    await cancelNext;
  } finally {
    lifecycle.dispose();
    fs.rmSync(folderPath, { recursive: true, force: true });
  }
});

test('FX bake cancel retains the project lease when kill throws until close', async () => {
  const folderPath = fs.mkdtempSync(path.join(os.tmpdir(), 'avpe-fx-cancel-kill-error-'));
  const ipc = makeIpc();
  let child;
  let releases = 0;
  const spawnProcess = (_command, args) => {
    fs.writeFileSync(args[args.length - 1], 'partial render');
    child = new EventEmitter();
    child.stderr = new PassThrough();
    child.stdin = new Writable({ write(_chunk, _encoding, callback) { callback(); } });
    child.kill = () => { throw new Error('simulated kill failure'); };
    return child;
  };
  const lifecycle = registerFxBakeIpc(ipc, {
    getFfmpegPath: () => '/fake/ffmpeg',
    resolveSourcePath: () => null,
    resolveApprovedProjectPath,
    acquireApprovedProjectOperation: async () => ({ release: () => { releases += 1; } }),
    spawnProcess,
  });
  try {
    const begin = await ipc.invoke('fx:bakeVideoBegin', {
      folderPath, name: 'cancel-kill-error', width: 64, height: 36, fps: 24,
    });
    assert.equal(begin.ok, true, begin.error);
    const ending = ipc.invoke('fx:bakeVideoEnd', { sessionId: begin.sessionId, cancel: true });
    await new Promise((resolve) => setImmediate(resolve));
    assert.equal(releases, 0, 'kill failure must not release the project lease before close');
    child.emit('close', -1);
    const canceled = await ending;
    assert.equal(canceled.ok, true, canceled.error);
    assert.equal(releases, 1);
    assert.equal(fs.readdirSync(path.join(folderPath, 'renders', 'fx')).some((name) => name.endsWith('.partial.mov')), false);
  } finally {
    lifecycle.dispose();
    fs.rmSync(folderPath, { recursive: true, force: true });
  }
});

test('FX bake child error does not release the project lease before close', async () => {
  const folderPath = fs.mkdtempSync(path.join(os.tmpdir(), 'avpe-fx-error-close-'));
  const ipc = makeIpc();
  let child;
  let releases = 0;
  const spawnProcess = (_command, args) => {
    fs.writeFileSync(args[args.length - 1], 'partial render');
    child = new EventEmitter();
    child.stderr = new PassThrough();
    child.stdin = new Writable({ write(_chunk, _encoding, callback) { callback(); } });
    child.kill = () => true;
    return child;
  };
  const lifecycle = registerFxBakeIpc(ipc, {
    getFfmpegPath: () => '/fake/ffmpeg',
    resolveSourcePath: () => null,
    resolveApprovedProjectPath,
    acquireApprovedProjectOperation: async () => ({ release: () => { releases += 1; } }),
    spawnProcess,
  });
  try {
    const begin = await ipc.invoke('fx:bakeVideoBegin', {
      folderPath, name: 'error-close', width: 64, height: 36, fps: 24,
    });
    assert.equal(begin.ok, true, begin.error);
    child.emit('error', new Error('simulated child-process error'));
    lifecycle.dispose();
    await new Promise((resolve) => setImmediate(resolve));
    assert.equal(releases, 0, 'an error event alone must not release the project lease');
    child.emit('close', -1);
    await new Promise((resolve) => setImmediate(resolve));
    assert.equal(releases, 1, 'the project lease is released after close confirms process exit');
    assert.equal(fs.readdirSync(path.join(folderPath, 'renders', 'fx')).some((name) => name.endsWith('.partial.mov')), false);
  } finally {
    lifecycle.dispose();
    fs.rmSync(folderPath, { recursive: true, force: true });
  }
});


test('FX bake retains its project lease when closing encoder stdin throws', async () => {
  const folderPath = fs.mkdtempSync(path.join(os.tmpdir(), 'avpe-fx-stdin-end-error-'));
  const ipc = makeIpc();
  let child;
  let releases = 0;
  const signals = [];
  const spawnProcess = (_command, args) => {
    fs.writeFileSync(args[args.length - 1], 'partial render');
    child = new EventEmitter();
    child.stderr = new PassThrough();
    child.stdin = new Writable({ write(_chunk, _encoding, callback) { callback(); } });
    child.stdin.end = () => { throw new Error('simulated stdin close failure'); };
    child.kill = (signal) => {
      signals.push(signal);
      child.emit('close', -1);
      return true;
    };
    return child;
  };
  const lifecycle = registerFxBakeIpc(ipc, {
    getFfmpegPath: () => '/fake/ffmpeg',
    resolveSourcePath: () => null,
    resolveApprovedProjectPath,
    acquireApprovedProjectOperation: async () => ({ release: () => { releases += 1; } }),
    spawnProcess,
  });
  try {
    const begin = await ipc.invoke('fx:bakeVideoBegin', {
      folderPath, name: 'stdin-end-error', width: 64, height: 36, fps: 24,
    });
    assert.equal(begin.ok, true, begin.error);
    const outputDir = path.join(folderPath, 'renders', 'fx');
    const ending = await ipc.invoke('fx:bakeVideoEnd', { sessionId: begin.sessionId });
    assert.equal(ending.ok, false);
    assert.match(ending.error, /simulated stdin close failure/);
    assert.deepEqual(signals, ['SIGTERM']);
    assert.equal(releases, 1, 'lease is released only after the child close event');
    assert.equal(fs.readdirSync(outputDir).some((name) => name.endsWith('.partial.mov')), false);
  } finally {
    lifecycle.dispose();
    fs.rmSync(folderPath, { recursive: true, force: true });
  }
});

test('FX bake shutdown keeps the project lease until the encoder exits', async () => {
  const folderPath = fs.mkdtempSync(path.join(os.tmpdir(), 'avpe-fx-shutdown-'));
  const ipc = makeIpc();
  let child;
  let releases = 0;
  const spawnProcess = (_command, args) => {
    fs.writeFileSync(args[args.length - 1], 'partial render');
    child = new EventEmitter();
    child.stderr = new PassThrough();
    child.stdin = new Writable({ write(_chunk, _encoding, callback) { callback(); } });
    child.kill = () => true;
    return child;
  };
  const lifecycle = registerFxBakeIpc(ipc, {
    getFfmpegPath: () => '/fake/ffmpeg',
    resolveSourcePath: () => null,
    resolveApprovedProjectPath,
    acquireApprovedProjectOperation: async () => ({ release: () => { releases += 1; } }),
    spawnProcess,
  });
  try {
    const begin = await ipc.invoke('fx:bakeVideoBegin', {
      folderPath, name: 'shutdown-case', width: 64, height: 36, fps: 24,
    });
    assert.equal(begin.ok, true, begin.error);
    const outputDir = path.join(folderPath, 'renders', 'fx');
    const partialName = fs.readdirSync(outputDir).find((name) => name.startsWith('.shutdown-case-') && name.endsWith('.partial.mov'));
    assert.ok(partialName, 'the encoder has a temporary output while active');
    lifecycle.dispose();
    assert.equal(releases, 0, 'project lease remains held while the encoder may still be writing');
    child.emit('close', 0);
    await new Promise((resolve) => setImmediate(resolve));
    assert.equal(releases, 1, 'project lease is released after the child has exited');
    assert.equal(fs.existsSync(path.join(outputDir, partialName)), false, 'shutdown removes the partial output after child exit');
  } finally {
    lifecycle.dispose();
    fs.rmSync(folderPath, { recursive: true, force: true });
  }
});
