import test from 'node:test';
import assert from 'node:assert/strict';
import { sourceCache, setSoundRuntime, createBrowserRuntime, ENGINE_SAMPLE_RATE, type RuntimeMedia } from './runtime.ts';
import type { EngineSource } from './mixEngine.ts';

const audio: RuntimeMedia = { id: 'voice', type: 'audio', url: 'file:///voice.wav' };
const pcm: EngineSource = { sampleRate: ENGINE_SAMPLE_RATE, channels: [new Float32Array([0.1])] };
const reset = () => setSoundRuntime(createBrowserRuntime());

test('explicit scan retries a failed audio decode without making playback repeatedly decode', async () => {
  let calls = 0;
  setSoundRuntime({ decode: async () => { calls++; if (calls === 1) throw Error('temporary error'); return pcm; } });
  try {
    assert.deepEqual(await sourceCache.ensure([audio]), { missing: ['voice'] });
    assert.deepEqual(await sourceCache.ensure([audio]), { missing: ['voice'] });
    assert.equal(calls, 1);
    assert.deepEqual(await sourceCache.ensure([audio], { retryFailed: true }), { missing: [] });
    assert.equal(sourceCache.getForMedia(audio), pcm);
    await sourceCache.ensure([audio], { retryFailed: true });
    assert.equal(calls, 2);
  } finally { reset(); }
});

test('overlapping explicit scans share one pending decode', async () => {
  let calls = 0;
  let finish!: (value: EngineSource | null) => void;
  setSoundRuntime({ decode: () => { calls++; return new Promise(resolve => { finish = resolve; }); } });
  try {
    const a = sourceCache.ensure([audio], { retryFailed: true });
    const b = sourceCache.ensure([audio], { retryFailed: true });
    await Promise.resolve();
    assert.equal(calls, 1);
    finish(pcm);
    assert.deepEqual(await a, { missing: [] });
    assert.deepEqual(await b, { missing: [] });
  } finally { reset(); }
});

test('replaced media with the same id cannot deliver stale PCM to the scan', async () => {
  let finishOld!: (value: EngineSource | null) => void;
  const replacement = { ...audio, url: 'file:///new.wav' };
  const newer = { ...pcm, channels: [new Float32Array([0.8])] };
  setSoundRuntime({ decode: item => item.url === audio.url ? new Promise(resolve => { finishOld = resolve; }) : Promise.resolve(newer) });
  try {
    const old = sourceCache.ensure([audio]);
    await Promise.resolve();
    await sourceCache.ensure([replacement]);
    finishOld(pcm);
    assert.deepEqual(await old, { missing: ['voice'] });
    assert.equal(sourceCache.getForMedia(audio), null);
    assert.equal(sourceCache.getForMedia(replacement), newer);
    assert.equal(sourceCache.get('voice'), newer);
  } finally { reset(); }
});

test('clearing a cache prevents a late decode from being reused', async () => {
  let finish!: (value: EngineSource | null) => void;
  setSoundRuntime({ decode: () => new Promise(resolve => { finish = resolve; }) });
  try {
    const pending = sourceCache.ensure([audio]);
    await Promise.resolve();
    sourceCache.clear();
    finish(pcm);
    assert.deepEqual(await pending, { missing: ['voice'] });
    assert.equal(sourceCache.getForMedia(audio), null);
  } finally { reset(); }
});

test('silent video stays negatively cached during normal playback', async () => {
  let calls = 0;
  const video = { ...audio, type: 'video' };
  setSoundRuntime({ decode: async () => { calls++; return null; } });
  try {
    assert.deepEqual(await sourceCache.ensure([video]), { missing: [] });
    await sourceCache.ensure([video]);
    assert.equal(calls, 1);
    await sourceCache.ensure([video], { retryFailed: true });
    assert.equal(calls, 2);
  } finally { reset(); }
});
