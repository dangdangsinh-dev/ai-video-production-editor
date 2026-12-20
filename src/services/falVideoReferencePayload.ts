export type ReferenceImage = { base64: string; mimeType: string };
export type PixverseReferenceType = 'subject' | 'background';

export const toReferenceDataUri = (image: ReferenceImage): string => {
  if (image.base64.startsWith('data:')) return image.base64;
  return `data:${image.mimeType};base64,${image.base64}`;
};

export const buildSeedanceReferenceInput = (args: {
  prompt: string;
  images: ReferenceImage[];
  videos: ReferenceImage[];
  audios: ReferenceImage[];
  duration: string;
  aspectRatio: string;
  resolution: string;
  generateAudio: boolean;
}): Record<string, unknown> => {
  const input: Record<string, unknown> = {
    prompt: args.prompt,
    resolution: args.resolution,
    duration: args.duration,
    aspect_ratio: args.aspectRatio,
    generate_audio: args.generateAudio,
  };
  if (args.images.length) input.image_urls = args.images.slice(0, 9).map(toReferenceDataUri);
  if (args.videos.length) input.video_urls = args.videos.slice(0, 3).map(toReferenceDataUri);
  if (args.audios.length) input.audio_urls = args.audios.slice(0, 3).map(toReferenceDataUri);
  return input;
};

export const buildPixverseReferenceInput = (args: {
  prompt: string;
  references: Array<{ refName: string; type: PixverseReferenceType; image: ReferenceImage }>;
  aspectRatio: string;
  resolution: string;
  duration: number;
  generateAudio: boolean;
}): Record<string, unknown> => {
  const refs = args.references
    .map((entry) => ({
      ref_name: String(entry?.refName || '').trim(),
      type: entry?.type || 'background',
      image_url: entry?.image ? toReferenceDataUri(entry.image) : undefined,
    }))
    .filter((entry) => entry.ref_name && entry.image_url)
    .slice(0, 4);
  if (!refs.length) throw new Error('PixVerse C1 reference mode needs at least one image reference.');
  return {
    prompt: args.prompt,
    aspect_ratio: args.aspectRatio,
    resolution: args.resolution,
    duration: args.duration,
    generate_audio_switch: args.generateAudio,
    image_references: refs,
  };
};
