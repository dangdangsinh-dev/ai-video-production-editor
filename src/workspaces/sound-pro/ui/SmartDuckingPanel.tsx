import React, { useEffect, useRef, useState } from 'react';
import type { MediaItem, TimelineClip, TimelineTrack } from '../../../types';
import type { RunCommand } from './ChannelStrip.tsx';
import { DEFAULT_DUCKING } from '../engine/duckingEnvelope.ts';
import { analyzeDialogueActivity, selectDialogueAnalysisInputs } from '../engine/dialogueActivity.ts';
import { ENGINE_SAMPLE_RATE, sourceCache } from '../engine/runtime.ts';
import type { SoundMix } from '../model.ts';

type Props = {
  mix: SoundMix; tracks: TimelineTrack[]; clips: TimelineClip[]; media: MediaItem[];
  run: RunCommand; isPlaying: boolean;
};

export const SmartDuckingPanel: React.FC<Props> = (props) => {
  const { mix, tracks, clips, media, run, isPlaying } = props;
  const settings = mix.ducking ?? { ...DEFAULT_DUCKING, intervals: [] };
  const [busy, setBusy] = useState(false);
  const [progress, setProgress] = useState(0);
  const [message, setMessage] = useState('');
  const controller = useRef<AbortController | null>(null);
  const latest = useRef(props);
  latest.current = props;
  useEffect(() => () => { controller.current?.abort(); controller.current = null; }, []);
  const dialogue = tracks.filter(t => mix.tracks[t.id]?.role === 'dialog');
  const music = tracks.filter(t => mix.tracks[t.id]?.role === 'music');
  const hasAutomation = music.some(t => (mix.tracks[t.id]?.automation.volume?.length ?? 0) > 0);
  const canScan = dialogue.length > 0 && music.length > 0 && !busy && !isPlaying;

  const scan = async () => {
    if (!canScan || controller.current) return;
    const job = new AbortController();
    controller.current = job;
    const current = latest.current;
    setBusy(true); setProgress(0); setMessage('Đang nạp âm thanh…');
    try {
      const end = current.clips.reduce((max, c) => Number.isFinite(c.end) ? Math.max(max, c.end) : max, 0);
      if (end <= 0) { setMessage('Timeline chưa có clip.'); return; }
      const { mediaIds } = selectDialogueAnalysisInputs(current, 0, end);
      const ids = new Set(mediaIds);
      const selectedMedia = current.media.filter(m => ids.has(m.id));
      const capturedMedia = new Map(selectedMedia.map(m => [m.id, m]));
      await sourceCache.ensure(selectedMedia, { retryFailed: true });
      if (job.signal.aborted) return;
      setMessage('Đang phân tích lời thoại…');
      const result = await analyzeDialogueActivity(current, id => {
        const item = capturedMedia.get(id);
        return item ? sourceCache.getForMedia(item) : null;
      }, {
        start: 0, end, sampleRate: ENGINE_SAMPLE_RATE, signal: job.signal, onProgress: setProgress,
      });
      if (job.signal.aborted || result.status === 'aborted') return;
      if (result.status !== 'complete') {
        setMessage('Không thể phân tích đầy đủ. Kiểm tra tệp âm thanh. Cài đặt cũ được giữ nguyên.');
        return;
      }
      const now = latest.current;
      if (now.mix !== current.mix || now.tracks !== current.tracks || now.clips !== current.clips || now.media !== current.media || now.isPlaying) {
        setMessage('Dự án đã thay đổi. Hãy quét lại để tránh áp dụng kết quả cũ.');
        return;
      }
      const applied = now.run('studio.setSmartDucking', { intervals: result.intervals, enabled: result.intervals.length > 0 });
      if (!applied) setMessage('Không thể lưu kết quả.');
      else setMessage(result.intervals.length ? `Đã tìm thấy ${result.intervals.length} khoảng hoạt động lời thoại.` : 'Không phát hiện hoạt động lời thoại. Đã tắt giảm nhạc.');
    } catch (error) {
      if (!job.signal.aborted) setMessage('Không thể phân tích: ' + (error instanceof Error ? error.message : String(error)));
    } finally {
      if (controller.current === job) {
        controller.current = null;
        setBusy(false);
        if (job.signal.aborted) setMessage('Đã hủy. Cài đặt cũ được giữ nguyên.');
      }
    }
  };

  return (
    <div className="snd-panel snd-smart-duck" data-automation-id="sound-smart-ducking">
      <div className="snd-panel__head">
        <span>Âm thanh thông minh</span>
        <span className="snd-smart-duck__state">{settings.enabled ? 'Đang bật' : 'Đang tắt'}</span>
      </div>
      <div className="snd-check">
        <span className="snd-hint">Lời thoại: {dialogue.length} track · Nhạc nền: {music.length} track</span>
        {(!dialogue.length || !music.length) && <span className="snd-hint">Chọn vai trò Dialog và Musik trên timeline trước khi quét.</span>}
        {hasAutomation && <span className="snd-hint">Nhạc có tự động hóa âm lượng sẵn. Giảm nhạc thông minh sẽ kết hợp với các chỉnh sửa đó, có thể giảm thêm.</span>}
        <label><input type="checkbox" checked={settings.enabled} disabled={busy || (!settings.enabled && (!settings.intervals.length || !music.length))}
          onChange={e => run('studio.setSmartDucking', { enabled: e.target.checked })} data-automation-id="sound-smart-duck-toggle" /> Tự động giảm nhạc nền</label>
        <label className="snd-smart-duck__slider">
          <span>Nhạc khi có lời thoại</span><strong>{Math.round(settings.speechGain * 100)}%</strong>
          <input type="range" min={0} max={100} step={5} value={Math.round(settings.speechGain * 100)} disabled={busy} onChange={e => run('studio.setSmartDucking', { speechGain: Number(e.target.value) / 100 })} />
        </label>
        {([['attackSec', 'Giảm nhạc', 0.01, 2], ['holdSec', 'Giữ nhạc nhỏ', 0, 2], ['releaseSec', 'Tăng nhạc lại', 0.01, 5]] as const).map(([key, label, min, max]) => (
          <label className="snd-smart-duck__slider" key={key}>
            <span>{label}</span><strong>{settings[key].toFixed(2)} s</strong>
            <input type="range" min={min} max={Math.max(max, settings[key])} step={0.05} value={settings[key]} disabled={busy} onChange={e => run('studio.setSmartDucking', { [key]: Number(e.target.value) })} />
          </label>
        ))}
        <button type="button" className="snd-btn snd-btn--primary" disabled={!canScan} onClick={scan} data-automation-id="sound-smart-duck-scan">Phân tích và áp dụng</button>
        {busy && <><progress value={progress} max={1} aria-label="Tiến độ phân tích" /><button type="button" className="snd-btn" onClick={() => controller.current?.abort()}>Hủy phân tích</button></>}
        <span className="snd-hint">{settings.intervals.length} khoảng đã lưu. Quét lại sau khi sửa timeline hoặc lời thoại.</span>
        {message && <span className="snd-hint" role="status">{message}</span>}
      </div>
    </div>
  );
};
