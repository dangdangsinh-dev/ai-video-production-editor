import test from 'node:test';
import assert from 'node:assert/strict';
import { analyzeDialogueActivity, selectDialogueAnalysisInputs } from './dialogueActivity.ts';
import { createSoundMix, defaultTrackMix, normalizeSoundMix } from '../model.ts';
import { bounceMix } from './bounce.ts';
import type { EngineDocument, EngineSource } from './mixEngine.ts';

const SR = 8000;
const pcm = (ranges: number[][], length = 4) => {
  const a = new Float32Array(length * SR);
  for (const [start, end, gain] of ranges) a.fill(gain, Math.round(start * SR), Math.round(end * SR));
  return { sampleRate: SR, channels: [a] };
};
function fixture() {
  const mix = createSoundMix();
  mix.master.limiter.enabled = false;
  mix.tracks.voice = defaultTrackMix({ role: 'dialog' });
  mix.tracks.music = defaultTrackMix({ role: 'music' });
  const doc: EngineDocument = {
    mix,
    tracks: [{ id: 'voice', type: 'audio', isMuted: false }, { id: 'music', type: 'audio', isMuted: false }],
    media: [{ id: 'v', type: 'audio' }, { id: 'm', type: 'audio' }],
    clips: [{ id: 'v', trackId: 'voice', mediaId: 'v', start: 0, end: 4 }, { id: 'm', trackId: 'music', mediaId: 'm', start: 0, end: 4 }],
  };
  const sources = new Map<string, EngineSource>([['v', pcm([[0, 4, 0.001], [1, 1.4, 0.2], [1.48, 2, 0.2], [3, 3.04, 0.2]])], ['m', pcm([[0, 4, 0.4]])]]);
  return { doc, sources, get: (id: string) => sources.get(id) ?? null };
}
const opts = { start: 0, end: 4, sampleRate: SR };

test('detects active dialogue, fills short gaps, ignores quiet noise and brief impulses', async () => {
  const { doc, get } = fixture();
  const r = await analyzeDialogueActivity(doc, get, opts);
  assert.equal(r.status, 'complete');
  assert.deepEqual(r.intervals, [{ start: 1, end: 2 }]);
  assert.deepEqual(r.analyzedTrackIds, ['voice']);
});

test('music-only, muted dialogue and disabled clips never trigger activity', async () => {
  const { doc, get } = fixture();
  doc.tracks[0].isMuted = true;
  assert.deepEqual((await analyzeDialogueActivity(doc, get, opts)).intervals, []);
  doc.tracks[0].isMuted = false;
  doc.clips[0] = { ...doc.clips[0], ...{ disabled: true } };
  assert.deepEqual((await analyzeDialogueActivity(doc, get, opts)).intervals, []);
  doc.tracks[1].isSolo = true;
  assert.deepEqual((await analyzeDialogueActivity(doc, get, opts)).intervals, []);
});

test('trim, timeline offset, speed and clip volume are respected', async () => {
  const { doc, sources, get } = fixture();
  sources.set('v', pcm([[1, 2, 0.2]]));
  doc.clips[0] = { ...doc.clips[0], start: 2, end: 3, sourceIn: 1, sourceOut: 3, speed: 2 };
  assert.deepEqual((await analyzeDialogueActivity(doc, get, opts)).intervals, [{ start: 2, end: 2.5 }]);
  doc.clips[0].volume = 0;
  assert.deepEqual((await analyzeDialogueActivity(doc, get, opts)).intervals, []);
});

test('multiple dialogue tracks cannot cancel even with opposite polarity', async () => {
  const { doc, sources, get } = fixture();
  const mix = normalizeSoundMix(doc.mix);
  mix.tracks.second = defaultTrackMix({ role: 'dialog' });
  doc.mix = mix;
  doc.tracks.push({ id: 'second', type: 'audio', isMuted: false });
  doc.media.push({ id: 'negative', type: 'audio' });
  doc.clips.push({ id: 'negative', trackId: 'second', mediaId: 'negative', start: 0, end: 4 });
  sources.set('negative', { sampleRate: SR, channels: [sources.get('v')!.channels[0].map(x => -x)] });
  assert.deepEqual((await analyzeDialogueActivity(doc, get, opts)).intervals, [{ start: 1, end: 2 }]);
});

test('missing media or wrong sample rate reports incomplete, cancellation discards analysis', async () => {
  const { doc, sources, get } = fixture();
  sources.delete('v');
  let r = await analyzeDialogueActivity(doc, get, opts);
  assert.equal(r.status, 'incomplete');
  assert.deepEqual(r.missingMediaIds, ['v']);
  sources.set('v', { ...pcm([[1, 2, 0.2]]), sampleRate: 16000 });
  assert.equal((await analyzeDialogueActivity(doc, get, opts)).status, 'incomplete');
  sources.set('v', pcm([[1, 4, 0.2]]));
  const controller = new AbortController();
  r = await analyzeDialogueActivity(doc, get, { ...opts, signal: controller.signal, onProgress: () => controller.abort() });
  assert.equal(r.status, 'aborted');
  assert.deepEqual(r.intervals, []);
});

test('analysis feeds shared ducking engine without altering the input project', async () => {
  const { doc, get } = fixture();
  const before = JSON.stringify(doc);
  const analysis = await analyzeDialogueActivity(doc, get, opts);
  assert.equal(JSON.stringify(doc), before);
  const mix = normalizeSoundMix(doc.mix);
  mix.ducking = { enabled: true, speechGain: 0.25, attackSec: 0.3, holdSec: 0.4, releaseSec: 0.8, intervals: analysis.intervals };
  const [left] = bounceMix({ ...doc, mix }, get, opts).channels;
  assert.ok(Math.abs(left[SR * 1.25] - 0.3) < 1e-6);
  assert.ok(Math.abs(left[SR * 3.5] - 0.401) < 1e-6);
});

test('partial decode must cover the requested source range', async () => {
  const { doc, sources, get } = fixture();
  sources.set('v', { ...pcm([[0, 1, 0.2]], 1), offsetSec: 1 });
  assert.equal((await analyzeDialogueActivity(doc, get, opts)).status, 'incomplete');
  const r = await analyzeDialogueActivity(doc, get, { ...opts, start: 1, end: 2 });
  assert.equal(r.status, 'complete');
  assert.deepEqual(r.intervals, [{ start: 1, end: 2 }]);
});

test('decoder selection excludes muted, solo-excluded, disabled, visual-only and out-of-range sources', () => {
  const { doc } = fixture();
  doc.media.push({ id: 'still', type: 'image' }, { id: 'late', type: 'audio' }, { id: 'disabled', type: 'audio' });
  doc.clips.push(
    { id: 'still', trackId: 'voice', mediaId: 'still', start: 0, end: 4 },
    { id: 'late', trackId: 'voice', mediaId: 'late', start: 5, end: 6 },
    { id: 'disabled', trackId: 'voice', mediaId: 'disabled', start: 0, end: 4, ...{ disabled: true } },
    { id: 'duplicate', trackId: 'voice', mediaId: 'v', start: 0, end: 1 },
  );
  assert.deepEqual(selectDialogueAnalysisInputs(doc, 0, 4).mediaIds, ['v']);
  doc.tracks[0].isMuted = true;
  assert.deepEqual(selectDialogueAnalysisInputs(doc, 0, 4).mediaIds, []);
  doc.tracks[0].isMuted = false;
  doc.tracks[1].isSolo = true;
  assert.deepEqual(selectDialogueAnalysisInputs(doc, 0, 4).mediaIds, []);
});
