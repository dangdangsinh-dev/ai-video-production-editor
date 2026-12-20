import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createCloudSyncGate } from './cloudSyncGate.ts';

test('rejects concurrent upload/download and polling until transfer releases', () => {
  const gate = createCloudSyncGate();
  const release = gate.tryBeginTransfer()!;
  assert.ok(release);
  assert.equal(gate.hasActiveTransfer(), true);
  assert.equal(gate.tryBeginTransfer(), null);
  assert.equal(gate.tryBeginPoll(), null);
  release();
  assert.equal(gate.hasActiveTransfer(), false);
  assert.ok(gate.tryBeginPoll());
});

test('superseded poll stays invalid after transfer completes', () => {
  const gate = createCloudSyncGate();
  const old = gate.tryBeginPoll()!;
  assert.equal(old.isCurrent(), true);
  assert.equal(gate.tryBeginPoll(), null);
  const release = gate.tryBeginTransfer()!;
  assert.equal(old.isCurrent(), false);
  release();
  assert.equal(old.isCurrent(), false);
  const next = gate.tryBeginPoll()!;
  old.release();
  assert.equal(next.isCurrent(), true);
  next.release();
  assert.equal(next.isCurrent(), false);
});

test('a stale release cannot unlock a later transfer', () => {
  const gate = createCloudSyncGate();
  const first = gate.tryBeginTransfer()!;
  first();
  const second = gate.tryBeginTransfer()!;
  first();
  assert.equal(gate.tryBeginTransfer(), null);
  second();
  assert.ok(gate.tryBeginTransfer());
});

test('a slow poll cannot publish after a transfer invalidates it', async () => {
  const gate = createCloudSyncGate();
  const poll = gate.tryBeginPoll()!;
  let finish!: () => void;
  const wait = new Promise<void>(resolve => { finish = resolve; });
  let published = false;
  const work = (async () => {
    try {
      await wait;
      if (poll.isCurrent()) published = true;
    } finally { poll.release(); }
  })();
  const release = gate.tryBeginTransfer()!;
  release();
  finish();
  await work;
  assert.equal(published, false);
  assert.ok(gate.tryBeginPoll());
});

test('finally releases the gate on failed transfer', async () => {
  const gate = createCloudSyncGate();
  await assert.rejects(async () => {
    const release = gate.tryBeginTransfer()!;
    try {
      throw new Error('network failure');
    } finally { release(); }
  }, /network failure/);
  assert.ok(gate.tryBeginTransfer());
});
