/** Browser handoffs are deliberately separate from API providers. No credentials or media are sent by opening these links. */
export const EXTERNAL_VIDEO_TOOLS = [
    { id: 'muse', label: 'Meta Muse', url: 'https://muse.ai/' },
    { id: 'flow', label: 'Google Flow', url: 'https://flow.google/' },
    { id: 'runway', label: 'Runway', url: 'https://app.runwayml.com/' },
    { id: 'kling', label: 'Kling AI', url: 'https://kling.ai/' },
    { id: 'hailuo', label: 'Hailuo AI', url: 'https://hailuoai.video/tools/ai-video-generator' },
    { id: 'pika', label: 'Pika', url: 'https://pika.art/apps/create-video' },
    { id: 'luma', label: 'Luma Dream Machine', url: 'https://dream-machine.lumalabs.ai/' },
] as const;
export type ExternalVideoToolId = typeof EXTERNAL_VIDEO_TOOLS[number]['id'];
export function externalVideoTool(id: string) {
    return EXTERNAL_VIDEO_TOOLS.find(tool => tool.id === id);
}
