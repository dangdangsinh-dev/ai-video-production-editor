import test from 'node:test';
import assert from 'node:assert/strict';
import { bounceMix } from './bounce.ts';
import { MixEngine, type EngineDocument } from './mixEngine.ts';
import { createSoundMix, defaultTrackMix, normalizeSoundMix } from '../model.ts';

const SR = 48000;
const source = (v: number) => ({ sampleRate: SR, channels: [new Float32Array(SR * 4).fill(v)] });
const sources = new Map([['voice', source(0.2)], ['music', source(0.4)], ['effect', source(0.1)]]);
const getSource = (id: string) => sources.get(id) ?? null;
const settings = { enabled: true, speechGain: 0.25, attackSec: 0.3, holdSec: 0.4, releaseSec: 0.8, intervals: [{ start: 1, end: 2 }] };
function fixture(): EngineDocument {
  const mix = createSoundMix();
  mix.master.limiter.enabled = false;
  mix.tracks = { voice: defaultTrackMix({ role: 'dialog' }), music: defaultTrackMix({ role: 'music' }), effect: defaultTrackMix({ role: 'effects' }) };
  return {
    mix,
    tracks: ['voice', 'music', 'effect'].map(id => ({ id, type: 'audio' as const, isMuted: false })),
    media: ['voice', 'music', 'effect'].map(id => ({ id, type: 'audio' })),
    clips: ['voice', 'music', 'effect'].map(id => ({ id, trackId: id, mediaId: id, start: id === 'voice' ? 1 : 0, end: id === 'voice' ? 2 : 4 })),
  };
}
const bounce = (doc: EngineDocument, blockSize = 4096, start = 0, end = 4) =>
  bounceMix(doc, getSource, { sampleRate: SR, start, end, blockSize }).channels;
const sample = (a: Float32Array, t: number) => a[Math.round(t * SR)];
const near = (a: number, b: number) => assert.ok(Math.abs(a - b) < 1e-6, `${a} != ${b}`);
const enable = (doc: EngineDocument) => {
  const mix = normalizeSoundMix(doc.mix);
  mix.ducking = { ...settings };
  doc.mix = mix;
  return mix;
};

test('legacy mix is unchanged by an explicit disabled setting', () => {
  const doc = fixture();
  const baseline = bounce(doc);
  const mix = enable(doc);
  mix.ducking!.enabled = false;
  assert.deepEqual(bounce(doc), baseline);
  assert.equal(normalizeSoundMix({}).ducking, undefined);
});

test('only music is attenuated; dialogue and effects retain their level', () => {
  const doc = fixture();
  enable(doc);
  const [l, r] = bounce(doc);
  near(sample(l, 0.5), 0.5);
  near(sample(l, 1.5), 0.4); // voice 0.2 + effects 0.1 + music 0.1
  near(sample(r, 1.5), 0.4);
  near(sample(l, 2.2), 0.2);
  near(sample(l, 3.5), 0.5);
  const mix = normalizeSoundMix(doc.mix);
  mix.tracks.music.role = null;
  doc.mix = mix;
  near(sample(bounce(doc)[0], 1.5), 0.7);
});

test('128-frame and 4096-frame render, direct seek and range export agree', () => {
  const doc = fixture();
  enable(doc);
  const large = bounce(doc);
  assert.deepEqual(bounce(doc, 128), large);
  const ranged = bounce(doc, 4096, 1.25, 2.75);
  assert.deepEqual(ranged[0], large[0].slice(SR * 1.25, SR * 2.75));
  const engine = new MixEngine({ sampleRate: SR, getSource, maxBlock: 128 });
  engine.setDocument(doc);
  const l = new Float32Array(128), r = new Float32Array(128);
  engine.render(SR * 1.5, 128, l, r);
  assert.deepEqual(l, large[0].slice(SR * 1.5, SR * 1.5 + 128));
});

test('music pre-fader and post-fader sends cannot bypass ducking', () => {
  for (const preFader of [true, false]) {
    const doc = fixture();
    const mix = enable(doc);
    mix.buses = mix.buses.map(b => b.kind === 'aux' ? { ...b, gainDb: 0, inserts: [] } : b);
    mix.tracks.music.sends = [{ busId: 'aux-reverb', levelDb: 0, enabled: true, preFader }];
    near(sample(bounce(doc)[0], 1.5), 0.5);
  }
});

test('bad settings are normalized and empty intervals bypass audio unchanged', () => {
  const doc = fixture();
  const baseline = bounce(doc);
  const mix = enable(doc);
  doc.mix = { ...mix, ducking: { enabled: true, speechGain: NaN, attackSec: -10, intervals: [null, { start: 4, end: 2 }, { start: NaN, end: 3 }] } };
  const clean = normalizeSoundMix(doc.mix).ducking!;
  assert.equal(clean.speechGain, 0.25);
  assert.equal(clean.attackSec, 0.01);
  assert.deepEqual(clean.intervals, []);
  assert.deepEqual(bounce(doc), baseline);
});
