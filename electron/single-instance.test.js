const test = require('node:test');
const assert = require('node:assert/strict');
const { acquireSingleInstance } = require('./single-instance');

function createApp(hasLock) {
  const listeners = new Map();
  return {
    quitCalls: 0,
    requestSingleInstanceLockCalls: 0,
    requestSingleInstanceLock() {
      this.requestSingleInstanceLockCalls += 1;
      return hasLock;
    },
    on(event, listener) {
      listeners.set(event, listener);
    },
    emit(event, ...args) {
      listeners.get(event)?.(...args);
    },
    hasListener(event) {
      return listeners.has(event);
    },
    quit() {
      this.quitCalls += 1;
    },
  };
}

function createWindow({ destroyed = false, minimized = false, visible = true } = {}) {
  const calls = [];
  let state = { destroyed, minimized, visible };
  return {
    calls,
    isDestroyed: () => state.destroyed,
    isMinimized: () => state.minimized,
    isVisible: () => state.visible,
    restore() {
      calls.push('restore');
      state.minimized = false;
    },
    show() {
      calls.push('show');
      state.visible = true;
    },
    focus() {
      calls.push('focus');
    },
  };
}

test('quits a second process when the single-instance lock is unavailable', () => {
  const app = createApp(false);
  const BrowserWindow = { getAllWindows: () => [] };

  assert.equal(acquireSingleInstance({ app, BrowserWindow }), false);
  assert.equal(app.quitCalls, 1);
  assert.equal(app.hasListener('second-instance'), false);
});

test('acquires the lock and restores, shows, and focuses the existing window', () => {
  const app = createApp(true);
  const window = createWindow({ minimized: true, visible: false });
  const BrowserWindow = { getAllWindows: () => [window] };

  assert.equal(acquireSingleInstance({ app, BrowserWindow }), true);
  assert.equal(app.quitCalls, 0);
  assert.equal(app.hasListener('second-instance'), true);

  app.emit('second-instance');
  assert.deepEqual(window.calls, ['restore', 'show', 'focus']);
});

test('focuses an already visible window without unnecessarily showing it', () => {
  const app = createApp(true);
  const window = createWindow({ visible: true });
  const BrowserWindow = { getAllWindows: () => [window] };

  acquireSingleInstance({ app, BrowserWindow });
  app.emit('second-instance');

  assert.deepEqual(window.calls, ['focus']);
});

test('ignores a destroyed window and tolerates no window during startup', () => {
  const app = createApp(true);
  const destroyedWindow = createWindow({ destroyed: true });
  let windows = [destroyedWindow];
  const BrowserWindow = { getAllWindows: () => windows };

  acquireSingleInstance({ app, BrowserWindow });
  assert.doesNotThrow(() => app.emit('second-instance'));

  windows = [];
  assert.doesNotThrow(() => app.emit('second-instance'));
  assert.deepEqual(destroyedWindow.calls, []);
});
