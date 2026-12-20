import test from 'node:test';
import assert from 'node:assert/strict';
import { buildPixverseReferenceInput, buildSeedanceReferenceInput } from './falVideoReferencePayload.ts';

const image = (base64: string, mimeType = 'image/png') => ({ base64, mimeType });

test('Seedance reference payload preserves image, video and audio data URIs', () => {
  const input = buildSeedanceReferenceInput({
    prompt: 'Keep both characters visually consistent',
    images: [image('face-a'), image('data:image/jpeg;base64,face-b', 'image/jpeg')],
    videos: [image('motion', 'video/mp4')],
    audios: [image('voice', 'audio/wav')],
    duration: '10',
    aspectRatio: '9:16',
    resolution: '720p',
    generateAudio: true,
  });
  assert.deepEqual(input, {
    prompt: 'Keep both characters visually consistent',
    resolution: '720p',
    duration: '10',
    aspect_ratio: '9:16',
    generate_audio: true,
    image_urls: ['data:image/png;base64,face-a', 'data:image/jpeg;base64,face-b'],
    video_urls: ['data:video/mp4;base64,motion'],
    audio_urls: ['data:audio/wav;base64,voice'],
  });
});

test('Seedance reference payload enforces provider reference caps', () => {
  const input = buildSeedanceReferenceInput({
    prompt: 'scene',
    images: Array.from({ length: 11 }, (_, i) => image(`img-${i}`)),
    videos: Array.from({ length: 5 }, (_, i) => image(`vid-${i}`, 'video/mp4')),
    audios: Array.from({ length: 5 }, (_, i) => image(`aud-${i}`, 'audio/wav')),
    duration: '8',
    aspectRatio: 'auto',
    resolution: '720p',
    generateAudio: false,
  });
  assert.equal((input.image_urls as string[]).length, 9);
  assert.equal((input.video_urls as string[]).length, 3);
  assert.equal((input.audio_urls as string[]).length, 3);
});

test('PixVerse payload retains identity subject roles and rejects empty references', () => {
  const input = buildPixverseReferenceInput({
    prompt: 'Đinh and Ninh in a cinematic scene',
    references: [
      { refName: 'Dinh identity', type: 'subject', image: image('dinh') },
      { refName: 'Ninh identity', type: 'subject', image: image('ninh') },
      { refName: 'balcony', type: 'background', image: image('balcony') },
      { refName: 'garden', type: 'background', image: image('garden') },
      { refName: 'ignored fifth', type: 'background', image: image('fifth') },
    ],
    aspectRatio: '9:16',
    resolution: '720p',
    duration: 5,
    generateAudio: false,
  });
  const refs = input.image_references as Array<{ ref_name: string; type: string; image_url: string }>;
  assert.equal(refs.length, 4);
  assert.deepEqual(refs.slice(0, 2).map((ref) => [ref.ref_name, ref.type]), [
    ['Dinh identity', 'subject'],
    ['Ninh identity', 'subject'],
  ]);
  assert.equal(refs[0].image_url, 'data:image/png;base64,dinh');
  assert.throws(() => buildPixverseReferenceInput({
    prompt: 'scene', references: [], aspectRatio: '16:9', resolution: '720p', duration: 5, generateAudio: false,
  }), /at least one image reference/);
});
