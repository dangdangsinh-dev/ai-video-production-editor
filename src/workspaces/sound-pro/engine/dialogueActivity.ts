/**
 * Local, offline dialogue-activity analysis for timeline ducking.
 * Only explicitly labeled dialogue tracks are analyzed. This is an RMS gate,
 * not a speech classifier: noise on a dialogue track can still trigger it.
 * Uses the shared clip mixer for speed, trims, fades, levels and keyframes,
 * but bypasses effects, sends and bus dynamics to analyze direct dialogue.
 * The caller must provide decoded sources at the requested sample rate.
 */
import { createSoundMix, defaultTrackMix, normalizeSoundMix, MAIN_BUS_ID, type SoundMix } from '../model.ts';
import { MixEngine, type EngineDocument, type EngineSource } from './mixEngine.ts';
import type { SpeechInterval } from './duckingEnvelope.ts';

export type DialogueActivityOptions = {
  sampleRate: number;
  start: number;
  end: number;
  thresholdDb?: number;
  minSpeechSec?: number;
  maxGapSec?: number;
  signal?: AbortSignal;
  onProgress?: (fraction: number) => void;
};

export type DialogueActivityResult = {
  status: 'complete' | 'incomplete' | 'aborted';
  intervals: SpeechInterval[];
  missingMediaIds: string[];
  analyzedTrackIds: string[];
};

const bounded = (x: number | undefined, fallback: number, lo: number, hi: number) =>
  typeof x === 'number' && Number.isFinite(x) ? Math.min(hi, Math.max(lo, x)) : fallback;

/** Shared selection for decoding and analysis; no PCM is needed for this step. */
export function selectDialogueAnalysisInputs(doc: EngineDocument, start: number, end: number, mix: SoundMix = normalizeSoundMix(doc.mix)) {
  const tracks = doc.tracks.filter(t => t && typeof t.id === 'string');
  const hasAudioSolo = tracks.some(t => t.type === 'audio' && t.isSolo);
  const hasVideoSolo = tracks.some(t => t.type === 'video' && t.isSolo);
  const selected = tracks.filter(t => !t.isMuted && mix.tracks[t.id]?.role === 'dialog' &&
    (t.type === 'audio' ? !hasAudioSolo || t.isSolo : !hasVideoSolo || t.isSolo));
  const selectedIds = new Set(selected.map(t => t.id));
  const audioIds = new Set(doc.media.filter(m => m.type === 'audio' || m.type === 'video').map(m => m.id));
  const clips = doc.clips.filter(c => c && (c as { disabled?: boolean }).disabled !== true &&
    selectedIds.has(c.trackId) && audioIds.has(c.mediaId) &&
    Number.isFinite(c.start) && Number.isFinite(c.end) &&
    c.end > c.start && c.end > start && c.start < end);
  return { selected, clips, mediaIds: [...new Set(clips.map(c => c.mediaId))] };
}

export async function analyzeDialogueActivity(
  doc: EngineDocument,
  getSource: (id: string) => EngineSource | null,
  options: DialogueActivityOptions,
): Promise<DialogueActivityResult> {
  const { sampleRate: sr, start, end, signal } = options;
  if (!Number.isInteger(sr) || sr < 8000 || sr > 192000 ||
      !Number.isFinite(start) || !Number.isFinite(end) || start < 0 ||
      end <= start || end > 1e6 || end - start > 14400) {
    throw new RangeError('Invalid dialogue analysis range or sample rate');
  }
  const mix = normalizeSoundMix(doc.mix);
  const { selected, clips, mediaIds } = selectDialogueAnalysisInputs(doc, start, end, mix);
  const result = (status: DialogueActivityResult['status'], intervals: SpeechInterval[] = [], missingMediaIds: string[] = []): DialogueActivityResult =>
    ({ status, intervals, missingMediaIds, analyzedTrackIds: selected.map(t => t.id) });
  if (signal?.aborted) return result('aborted');
  const sourceMap = new Map<string, EngineSource>();
  const missing = new Set<string>();
  for (const id of mediaIds) {
    const source = getSource(id);
    if (!source || source.sampleRate !== sr || !source.channels[0]?.length ||
        (source.channels.length > 1 && source.channels[1].length !== source.channels[0].length)) missing.add(id);
    else sourceMap.set(id, source);
  }
  // A partial decode must cover the used source span; otherwise silence could
  // be mistaken for an absence of dialogue. Match the mixer's trim semantics.
  for (const clip of clips) {
    const source = sourceMap.get(clip.mediaId);
    if (!source) continue;
    const speed = Math.max(0.05, Number.isFinite(clip.speed) && clip.speed! > 0 ? clip.speed! : 1);
    const sourceIn = Math.max(0, Number.isFinite(clip.sourceIn) ? clip.sourceIn! : 0);
    const duration = Number.isFinite(clip.duration) && clip.duration! > 0 ? clip.duration! : (clip.end - clip.start) * speed;
    const sourceOut = Number.isFinite(clip.sourceOut) && clip.sourceOut! > sourceIn ? clip.sourceOut! : sourceIn + duration;
    const from = sourceIn + (Math.max(start, clip.start) - clip.start) * speed;
    const to = Math.min(sourceOut, sourceIn + (Math.min(end, clip.end) - clip.start) * speed);
    if (to <= from) continue;
    const offset = source.offsetSec ?? 0;
    if (!Number.isFinite(offset) || offset > from + 1 / sr || offset + source.channels[0].length / sr < to - 1 / sr) {
      missing.add(clip.mediaId);
    }
  }
  // Never publish partial analysis as a replacement for existing intervals.
  if (missing.size) return result('incomplete', [], [...missing]);
  const firstFrame = Math.round(start * sr), lastFrame = Math.round(end * sr);
  const window = Math.max(128, Math.round(sr * 0.02));
  const windows = Math.ceil((lastFrame - firstFrame) / window);
  if (!windows || !selected.length || !clips.length) {
    options.onProgress?.(1);
    return result('complete');
  }
  const threshold = bounded(options.thresholdDb, -38, -70, -10);
  const enterPower = Math.pow(10, threshold / 10);
  const exitPower = Math.pow(10, (threshold - 6) / 10);
  const activity = new Uint8Array(windows);
  const left = new Float32Array(window), right = new Float32Array(window);
  for (let ti = 0; ti < selected.length; ti++) {
    const track = selected[ti];
    const dryMix = createSoundMix();
    dryMix.clips = mix.clips;
    dryMix.master.limiter.enabled = false;
    dryMix.tracks[track.id] = defaultTrackMix({
      ...mix.tracks[track.id], inserts: [], sends: [], outputBusId: MAIN_BUS_ID,
    });
    const engine = new MixEngine({ sampleRate: sr, maxBlock: window, getSource: id => sourceMap.get(id) ?? null });
    engine.setDocument({
      tracks: [{ ...track, isSolo: false }], clips: clips.filter(c => c.trackId === track.id),
      media: doc.media, mix: dryMix,
    });
    let active = false;
    for (let w = 0; w < windows; w++) {
      if (signal?.aborted) return result('aborted');
      const frame = firstFrame + w * window, n = Math.min(window, lastFrame - frame);
      engine.render(frame, n, left, right);
      const levels = engine.meters.master;
      const power = Math.max(levels.sumSqL, levels.sumSqR) / n;
      engine.resetMeters();
      active = Number.isFinite(power) && power >= (active ? exitPower : enterPower);
      // OR, rather than summing speakers, avoids cancellation between tracks.
      if (active) activity[w] = 1;
      if ((w + 1) % 100 === 0) {
        options.onProgress?.((ti + (w + 1) / windows) / selected.length);
        await new Promise<void>(resolve => setTimeout(resolve, 0));
      }
    }
  }
  if (signal?.aborted) return result('aborted');
  const maxGap = bounded(options.maxGapSec, 0.12, 0, 2);
  const minSpeech = bounded(options.minSpeechSec, 0.1, 0, 2);
  const intervals: SpeechInterval[] = [];
  for (let w = 0; w < windows;) {
    if (!activity[w]) { w++; continue; }
    const a = w;
    while (w < windows && activity[w]) w++;
    const interval = { start: (firstFrame + a * window) / sr, end: Math.min(lastFrame, firstFrame + w * window) / sr };
    const previous = intervals[intervals.length - 1];
    if (previous && interval.start - previous.end <= maxGap + 1e-9) previous.end = interval.end;
    else intervals.push(interval);
  }
  const filtered = intervals.filter(x => x.end - x.start + 1e-9 >= minSpeech);
  options.onProgress?.(1);
  if (signal?.aborted) return result('aborted');
  // Matches the serialized model's interval limit; never silently truncate.
  if (filtered.length > 20000) return result('incomplete');
  return result('complete', filtered);
}
