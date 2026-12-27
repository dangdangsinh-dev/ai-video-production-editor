import test from 'node:test';
import assert from 'node:assert/strict';
import { createDuckingEnvelope } from './duckingEnvelope.ts';

const near = (a: number, b: number) => assert.ok(Math.abs(a - b) < 1e-8, `${a} != ${b}`);
const on = { enabled: true };

test('old projects and disabled ducking keep unity gain', () => {
  for (const settings of [{}, { enabled: false }]) {
    const gain = createDuckingEnvelope([{ start: 1, end: 2 }], settings);
    for (const t of [0, 1, 1.5, 2, 20]) assert.equal(gain(t), 1);
  }
});

test('smooth anticipatory attack, speech floor, hold and full recovery', () => {
  const gain = createDuckingEnvelope([{ start: 1, end: 2 }], on);
  near(gain(0.7), 1);
  near(gain(0.85), 0.625);
  near(gain(1), 0.25);
  near(gain(2.4), 0.25);
  near(gain(2.8), 0.625);
  near(gain(3.2), 1);
});

test('overlapping speakers and short pauses do not cause pumping', () => {
  const gain = createDuckingEnvelope([{ start: 2.2, end: 3 }, { start: 1, end: 2 }, { start: 1.5, end: 1.8 }], on);
  near(gain(2.1), 0.25);
  near(gain(2.3), 0.25);
  near(gain(4.2), 1);
});

test('silence, invalid intervals and invalid time are safe', () => {
  const gain = createDuckingEnvelope([{ start: NaN, end: 2 }, { start: 1, end: 0 }, { start: -3, end: -1 }], on);
  assert.equal(gain(1), 1);
  assert.equal(gain(NaN), 1);
});

test('gain stays bounded and does not depend on lookup order or block size', () => {
  const gain = createDuckingEnvelope([{ start: 0.1, end: 0.3 }, { start: 1, end: 2 }], on);
  const sr = 48000;
  const reference = Array.from({ length: sr * 4 }, (_, i) => gain(i / sr));
  for (const blockSize of [128, 4096]) {
    for (let start = 0; start < reference.length; start += blockSize) {
      for (let i = start; i < Math.min(start + blockSize, reference.length); i++) {
        assert.equal(gain(i / sr), reference[i]);
        assert.ok(reference[i] >= 0.25 && reference[i] <= 1);
      }
    }
  }
  assert.equal(gain(0.1), reference[4800]);
  assert.equal(gain(3), reference[144000]);
});

test('config values are bounded and inputs are not mutated', () => {
  const intervals = [{ start: 2, end: 3 }, { start: 1, end: 2 }];
  const gain = createDuckingEnvelope(intervals, { enabled: true, speechGain: -3, attackSec: 0, releaseSec: Infinity });
  assert.equal(gain(1.5), 0);
  assert.equal(gain(10), 1);
  assert.deepEqual(intervals, [{ start: 2, end: 3 }, { start: 1, end: 2 }]);
});
