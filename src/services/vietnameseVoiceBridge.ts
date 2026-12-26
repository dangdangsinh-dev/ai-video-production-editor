import { localHttp, type LocalHttpResult } from './localLlmService.ts';

/** Optional local Vietnamese voice engine. No calls are made until requested. */
export const VIETNAMESE_VOICE_URL = 'http://127.0.0.1:18024';
export type VietnameseVoiceMode = 'v3nano' | 'v3turbo';
export type VietnameseVoiceFormat = 'wav' | 'mp3';
export type VietnameseVoiceRequest = {
  text: string;
  voice?: string;
  mode?: VietnameseVoiceMode;
  format?: VietnameseVoiceFormat;
  speed?: number;
  pitch?: number;
  temperature?: number;
  clone_id?: string;
  device_id?: string;
};

type Transport = typeof localHttp;

export const buildVoiceRequest = (input: VietnameseVoiceRequest) => {
  const text = input.text.trim();
  if (!text) throw new Error('Vui lòng nhập lời thoại.');
  const speed = input.speed ?? 1;
  const pitch = input.pitch ?? 0;
  const temperature = input.temperature ?? 0.8;
  if (!Number.isFinite(speed) || speed <= 0 ||
      !Number.isFinite(pitch) || !Number.isFinite(temperature)) {
    throw new Error('Thông số giọng nói không hợp lệ.');
  }
  return {
    text,
    voice: input.voice?.trim() || 'Minh Quân',
    mode: input.mode ?? 'v3nano',
    format: input.format ?? 'wav',
    speed, pitch, temperature,
    effect: 'none',
    bgm_preset: 'none',
    ...(input.clone_id ? { clone_id: input.clone_id } : {}),
    ...(input.device_id ? { device_id: input.device_id } : {}),
  };
};

export const voiceAudioUrl = (filename: string) => {
  if (!filename || filename === '.' || filename === '..' ||
      /[\\/%\x00-\x1f\x7f]/.test(filename) ||
      !/\.(wav|mp3)$/i.test(filename)) {
    throw new Error('Tên tệp âm thanh không hợp lệ.');
  }
  return VIETNAMESE_VOICE_URL + '/api/audio/' + encodeURIComponent(filename);
};

function ensureSuccess(result: LocalHttpResult) {
  if (!result.ok) throw new Error('Máy chủ giọng nói: HTTP ' + result.status +
    (result.text ? ' — ' + result.text.slice(0, 300) : ''));
  return result;
}

function readJson(result: LocalHttpResult): unknown {
  ensureSuccess(result);
  try { return JSON.parse(result.text); }
  catch { throw new Error('Máy chủ giọng nói trả về dữ liệu không hợp lệ.'); }
}

/** Response JSON schemas in the supplied OpenAPI are unspecified.
 * Keep results unknown until the real server response is verified.
 * Do not fabricate voice IDs or output filenames. */
export const createVietnameseVoiceBridge = (transport: Transport = localHttp) => ({
  async health() {
    return readJson(await transport(VIETNAMESE_VOICE_URL + '/api/health', { timeoutMs: 4000 }));
  },
  async listVoices(mode: VietnameseVoiceMode = 'v3nano') {
    return readJson(await transport(VIETNAMESE_VOICE_URL + '/api/voices?mode=' + encodeURIComponent(mode), { timeoutMs: 8000 }));
  },
  async listClones() {
    return readJson(await transport(VIETNAMESE_VOICE_URL + '/api/clones', { timeoutMs: 8000 }));
  },
  async synthesize(input: VietnameseVoiceRequest) {
    return readJson(await transport(VIETNAMESE_VOICE_URL + '/api/tts/synthesize', {
      method: 'POST', body: buildVoiceRequest(input), timeoutMs: 180000,
    }));
  },
  async downloadAudio(filename: string): Promise<File> {
    const result = ensureSuccess(await transport(voiceAudioUrl(filename), { timeoutMs: 60000 }));
    if (!result.base64) throw new Error('Không nhận được dữ liệu âm thanh.');
    const mime = /\.wav$/i.test(filename) ? 'audio/wav' : 'audio/mpeg';
    const bytes = Uint8Array.from(atob(result.base64), char => char.charCodeAt(0));
    // Reject JSON/HTML errors returned with status 200.
    const tag = (offset: number, length: number) => String.fromCharCode(...bytes.slice(offset, offset + length));
    const valid = mime === 'audio/wav'
      ? bytes.length >= 12 && tag(0, 4) === 'RIFF' && tag(8, 4) === 'WAVE'
      : bytes.length >= 3 && (tag(0, 3) === 'ID3' || (bytes[0] === 255 && (bytes[1] & 224) === 224));
    if (!valid) throw new Error('Dữ liệu âm thanh không đúng định dạng.');
    return new File([bytes], filename, { type: mime });
  },
});
