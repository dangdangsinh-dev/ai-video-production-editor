import test from 'node:test';
import assert from 'node:assert/strict';
import { buildVoiceRequest, createVietnameseVoiceBridge, voiceAudioUrl, VIETNAMESE_VOICE_URL } from './vietnameseVoiceBridge.ts';
import type { LocalHttpResult } from './localLlmService.ts';

test('defaults to Nano, WAV and no background music', () => {
  assert.deepEqual(buildVoiceRequest({ text: ' Xin chào ' }), {
    text: 'Xin chào', voice: 'Minh Quân', mode: 'v3nano', format: 'wav',
    speed: 1, pitch: 0, temperature: 0.8, effect: 'none', bgm_preset: 'none',
  });
});
test('rejects empty speech and invalid numeric options', () => {
  assert.throws(() => buildVoiceRequest({ text: '  ' }));
  assert.throws(() => buildVoiceRequest({ text: 'a', speed: 0 }));
  assert.throws(() => buildVoiceRequest({ text: 'a', pitch: NaN }));
});
test('audio URLs stay on the fixed local host', () => {
  assert.equal(voiceAudioUrl('giọng Đinh.wav'), VIETNAMESE_VOICE_URL + '/api/audio/gi%E1%BB%8Dng%20%C4%90inh.wav');
  for (const name of ['../x.wav', '..\\x.wav', '%2f.wav', 'https://other/x.wav', 'a.exe']) {
    assert.throws(() => voiceAudioUrl(name));
  }
});
test('health, voices, clones and TTS use documented paths without automatic calls', async () => {
  const calls: Array<{url: string; init: unknown}> = [];
  const bridge = createVietnameseVoiceBridge(async (url, init) => {
    calls.push({url, init});
    return {ok: true, status: 200, text: '{"sample":true}'};
  });
  assert.equal(calls.length, 0);
  assert.deepEqual(await bridge.health(), {sample: true});
  await bridge.listVoices('v3turbo');
  await bridge.listClones();
  await bridge.synthesize({text:'Chào em', voice:'Thiện Minh', format:'mp3'});
  assert.deepEqual(calls.map(c => c.url), [
    VIETNAMESE_VOICE_URL + '/api/health',
    VIETNAMESE_VOICE_URL + '/api/voices?mode=v3turbo',
    VIETNAMESE_VOICE_URL + '/api/clones',
    VIETNAMESE_VOICE_URL + '/api/tts/synthesize',
  ]);
  assert.deepEqual(calls[3].init, {method: 'POST', body: buildVoiceRequest({text:'Chào em', voice:'Thiện Minh', format:'mp3'}), timeoutMs:180000});
});
test('HTTP and malformed responses fail instead of inventing data', async () => {
  const bridge = (result: LocalHttpResult) => createVietnameseVoiceBridge(async () => result);
  await assert.rejects(bridge({ok:false,status:422,text:'invalid'}).health(), /422/);
  await assert.rejects(bridge({ok:true,status:200,text:'not json'}).health());
});
test('download makes an independent audio file and rejects invalid data', async () => {
  const bridge = createVietnameseVoiceBridge(async () => ({ok:true,status:200,text:'',base64:btoa('RIFF0000WAVEdata')}));
  const file = await bridge.downloadAudio('voice.wav');
  assert.equal(file.name, 'voice.wav');
  assert.equal(file.type, 'audio/wav');
  assert.equal(await file.text(), 'RIFF0000WAVEdata');
  const bad = createVietnameseVoiceBridge(async () => ({ok:true,status:200,text:'',base64:btoa('{"error":"bad"}')}));
  await assert.rejects(bad.downloadAudio('voice.wav'));
});
