import test from 'node:test';
import assert from 'node:assert/strict';
import { EXTERNAL_VIDEO_TOOLS, externalVideoTool } from './externalVideoTools.ts';
import { checkMuseConnection, makeMusePayload, renderMuseVideo } from './museVideoService.ts';

const input = { prompt: 'A rainy street', ratio: '9:16' as const, duration: 5, image: { base64: 'YWJjZA==', mimeType: 'image/png' } };
const json = (value: unknown, status = 200) => new Response(JSON.stringify(value), { status, headers: { 'content-type': 'application/json' } });
test('external tools are HTTPS, fixed allowlisted links, no credentials or arbitrary URL', () => {
    assert.equal(EXTERNAL_VIDEO_TOOLS.length, 7);
    assert.equal(new Set(EXTERNAL_VIDEO_TOOLS.map(x => x.id)).size, 7);
    for (const tool of EXTERNAL_VIDEO_TOOLS) {
        const url = new URL(tool.url);
        assert.equal(url.protocol, 'https:');
        assert.equal(url.username, '');
        assert.equal(url.password, '');
    }
    assert.equal(externalVideoTool('muse')?.url, 'https://muse.ai/');
    assert.equal(externalVideoTool('https://malicious.test'), undefined);
});
test('Muse payload binds a storyboard reference and vertical ratio', () => {
    const payload = makeMusePayload(input);
    assert.equal(payload.model, 'muse-video-2.0');
    assert.equal(payload.ratio, '9:16');
    assert.equal(payload.duration, 5);
    assert.equal(payload.resolution, '720p');
    assert.equal(payload.reference_images[0].image_url, 'data:image/png;base64,YWJjZA==');
    assert.match(payload.prompt, /@Image1/);
    assert.throws(() => makeMusePayload({ ...input, duration: 31 }));
    assert.throws(() => makeMusePayload({ ...input, image: { base64: '', mimeType: 'image/png' } }));
});
test('connection check is GET only, no prompt or credentials in URL', async () => {
    const requests: string[] = [];
    await checkMuseConnection('test-token', { fetcher: async (url, opts) => {
        requests.push(String(url));
        assert.equal(opts?.method, 'GET');
        assert.equal(opts?.body, undefined);
        assert.equal(new Headers(opts?.headers).get('Authorization'), 'Bearer test-token');
        assert.equal(opts?.redirect, 'error');
        return json({ data: [] });
    } });
    assert.deepEqual(requests, ['https://api.meta.ai/v1/videos']);
});
test('Muse job makes exactly one POST, polls and downloads fixed origin MP4', async () => {
    const calls: string[] = [];
    const result = await renderMuseVideo(input, 'test-token', () => {}, {
        sleep: async () => {},
        fetcher: async (url, opts) => {
            calls.push(`${opts?.method} ${String(url)}`);
            assert.equal(new Headers(opts?.headers).get('Authorization'), 'Bearer test-token');
            if (opts?.method === 'POST') return json({ id: 'video_test', status: 'queued' });
            if (String(url).endsWith('/content')) return new Response(new Uint8Array([0,1,2]), { headers: { 'content-type': 'video/mp4' } });
            return json({ id: 'video_test', status: 'completed' });
        }
    });
    assert.equal(result.type, 'video/mp4');
    assert.equal(result.size, 3);
    assert.deepEqual(calls, ['POST https://api.meta.ai/v1/videos','GET https://api.meta.ai/v1/videos/video_test','GET https://api.meta.ai/v1/videos/video_test/content']);
});
test('429 does not retry, does not expose token or raw response body', async () => {
    let calls = 0;
    await assert.rejects(renderMuseVideo(input, 'test-token', () => {}, { fetcher: async () => {
        calls++;
        return json({ error: 'test-token' }, 429);
    } }), err => err instanceof Error && /429/.test(err.message) && !err.message.includes('test-token'));
    assert.equal(calls, 1);
});
test('unsafe job IDs cannot redirect downloads', async () => {
    let calls = 0;
    await assert.rejects(renderMuseVideo(input, 'test-token', () => {}, { fetcher: async () => {
        calls++;
        return json({ id: '../../malicious', status: 'completed' });
    } }), /mã công việc/);
    assert.equal(calls, 1);
});
test('polling terminates with job ID and no repeated POST', async () => {
    let posts = 0;
    await assert.rejects(renderMuseVideo(input, 'test-token', () => {}, { maxPolls: 2, sleep: async () => {}, fetcher: async (_, opts) => {
        if (opts?.method === 'POST') posts++;
        return json({ id: 'video_pending', status: 'queued' });
    } }), /video_pending/);
    assert.equal(posts, 1);
});
test('failed or nonvideo results never become a clip', async () => {
    await assert.rejects(renderMuseVideo(input, 'test-token', () => {}, { fetcher: async () => json({ id: 'video_failed', status: 'failed', error: { code: 'content_policy_violation' } }) }), /chính sách/);
    await assert.rejects(renderMuseVideo(input, 'test-token', () => {}, { fetcher: async (_, opts) => opts?.method === 'POST' ? json({ id: 'video_test', status: 'completed' }) : json({ not: 'video' }) }), /không phải MP4/);
});
