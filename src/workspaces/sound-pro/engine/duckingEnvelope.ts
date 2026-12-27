/**
 * Offline-analysis ducking primitive. Inputs are validated dialogue intervals
 * on the project timeline, not source-media timestamps. This module does not
 * detect speech or modify any project/audio by itself.
 *
 * The stateless lookup gives identical gains for seeks, preview and bounce
 * regardless of render block size. Apply only to explicitly designated music.
 */
export type SpeechInterval = { start: number; end: number };
export type DuckingSettings = {
  enabled: boolean;
  speechGain: number;
  attackSec: number;
  holdSec: number;
  releaseSec: number;
};

export const DEFAULT_DUCKING: Readonly<DuckingSettings> = Object.freeze({
  enabled: false, speechGain: 0.25, attackSec: 0.3, holdSec: 0.4, releaseSec: 0.8,
});

const bounded = (value: unknown, fallback: number, min: number, max: number): number =>
  typeof value === 'number' && Number.isFinite(value)
    ? Math.max(min, Math.min(max, value)) : fallback;

export function createDuckingEnvelope(intervals: readonly SpeechInterval[], raw: Partial<DuckingSettings> = {}): (time: number) => number {
  if (raw.enabled !== true) return () => 1;
  const floor = bounded(raw.speechGain, DEFAULT_DUCKING.speechGain, 0, 1);
  const attack = bounded(raw.attackSec, DEFAULT_DUCKING.attackSec, 0.01, 5);
  const hold = bounded(raw.holdSec, DEFAULT_DUCKING.holdSec, 0, 5);
  const release = bounded(raw.releaseSec, DEFAULT_DUCKING.releaseSec, 0.01, 10);
  if (floor === 1) return () => 1;
  const sorted = intervals
    .filter(x => x && Number.isFinite(x.start) && Number.isFinite(x.end) && x.end > x.start && x.end > 0)
    .map(x => ({ start: Math.max(0, x.start), end: x.end }))
    .sort((a, b) => a.start - b.start);
  const merged: SpeechInterval[] = [];
  for (const x of sorted) {
    const last = merged[merged.length - 1];
    if (last && x.start <= last.end + hold) last.end = Math.max(last.end, x.end);
    else merged.push(x);
  }
  if (!merged.length) return () => 1;
  const smooth = (x: number) => {
    const t = Math.max(0, Math.min(1, x));
    return t * t * (3 - 2 * t);
  };
  return (time: number): number => {
    if (!Number.isFinite(time) || time < 0) return 1;
    // Find the last interval starting at or before time. Because intervals are
    // disjoint and ordered, only that interval and the next can affect gain.
    let lo = 0, hi = merged.length;
    while (lo < hi) {
      const mid = (lo + hi) >>> 1;
      if (merged[mid].start <= time) lo = mid + 1;
      else hi = mid;
    }
    let gain = 1;
    const prev = merged[lo - 1];
    if (prev) {
      gain = floor + (1 - floor) * smooth((time - prev.end - hold) / release);
    }
    const next = merged[lo];
    if (next) {
      const onsetGain = floor + (1 - floor) * smooth((next.start - time) / attack);
      gain = Math.min(gain, onsetGain);
    }
    return gain;
  };
}
