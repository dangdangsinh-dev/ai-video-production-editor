import test from 'node:test';
import assert from 'node:assert/strict';
import { buildHandoffPack, buildPackPrompt, planBatchVideoImport, type ShotHandoff } from './externalHandoffPack.ts';
const shot = (n: number): ShotHandoff => ({
    shot: n, label: String(n), description: 'Đinh mở cửa xe', prompt: 'Red Hyundai', motionPrompt: 'Open passenger door',
    aspect: '9:16', frameUrl: 'blob:frame-' + n, references: [{ url: 'file:///private/identity.png', label: 'Đinh', kind: 'character' }],
    dialogue: 'Đinh: Chào em', continuity: 'Keep exact outfit.'
});
const read = async (_: string) => ({ bytes: Uint8Array.from([1, 2, 3]), mimeType: 'image/png' });
const decode = (bytes: Uint8Array | undefined) => new TextDecoder().decode(bytes);
const file = (name: string, type = 'video/mp4', size = 8) => ({name, type, size});

test('export pack includes prompt, references, relative manifest and filename mapping for all selected shots', async () => {
    const calls: string[] = [];
    const result = await buildHandoffPack('Đinh & Ninh', [shot(1), shot(2)], async url => { calls.push(url); return read(url); });
    assert.equal(result.shotCount, 2);
    assert.deepEqual(result.warnings, []);
    assert.equal(calls.filter(s => s.includes('identity')).length, 1, 'same identity image should be written once');
    const manifest = decode(result.entries.find(e => e.name === 'MANIFEST.json')?.data);
    const parsed = JSON.parse(manifest);
    assert.equal(parsed.shots[0].outputName, 'shot-001.mp4');
    assert.equal(parsed.shots[1].outputName, 'shot-002.mp4');
    assert.equal(parsed.shots[0].references[0].path, parsed.shots[1].references[0].path);
    assert.ok(!manifest.includes('file:///') && !manifest.includes('blob:'));
    assert.equal(result.entries.filter(x => x.name.startsWith('references/')).length, 3);
    const prompt = decode(result.entries.find(e => e.name === 'prompts/shot-001.txt')?.data);
    assert.match(prompt, /9:16/);
    assert.match(prompt, /Chào em/);
    assert.match(prompt, /Keep exact outfit/);
    assert.match(prompt, /shot-001.mp4/);
    assert.match(prompt, /Đinh/);
});
test('failed or missing references are explicitly reported and no nonexistent file is listed', async () => {
    const s = { ...shot(1), frameUrl: undefined };
    const result = await buildHandoffPack('Test', [s], async () => { throw Error('missing'); });
    assert.equal(result.warnings.length, 2);
    assert.match(decode(result.entries.find(e => e.name === 'HUONG-DAN.txt')?.data), /CẦN KIỂM TRA/);
    assert.ok(!result.entries.some(e => e.name.startsWith('references/')));
    const manifest = JSON.parse(decode(result.entries.find(e => e.name === 'MANIFEST.json')?.data));
    assert.equal(manifest.shots[0].storyboard, null);
    assert.equal(manifest.shots[0].references[0].path, null);
    assert.doesNotMatch(buildPackPrompt(s), /supplied storyboard frame/);
});
test('duplicate shot numbers and invalid IDs prevent a pack', async () => {
    await assert.rejects(buildHandoffPack('Test', [shot(1), shot(1)], read), /Trùng/);
    await assert.rejects(buildHandoffPack('Test', [shot(-1)], read), /không hợp lệ/);
});
test('batch maps padded filenames and skips shots that already have selected videos', () => {
    const result = planBatchVideoImport([file('shot-002.mp4'), file('shot-001.webm','video/webm')], [{shot: 1},{shot: 2, videoUrl: 'existing'}]);
    assert.deepEqual(result.ready.map(s => s.shot), [1]);
    assert.equal(result.skipped.length, 1);
});
test('batch validates every filename and rejects ambiguous, unmatched and invalid input before importing', () => {
    const shots = [{shot: 1}, {shot: 2}];
    assert.throws(() => planBatchVideoImport([file('shot-001.mp4'),file('shot-001.webm','video/webm')],shots), /nhiều video/);
    assert.throws(() => planBatchVideoImport([file('shot-001.mp4'),file('download.mp4')],shots), /Tên tệp/);
    assert.throws(() => planBatchVideoImport([file('shot-003.mp4')],shots), /Không tìm thấy/);
    assert.throws(() => planBatchVideoImport([file('shot-002.mp4','video/mp4',0)],shots), /dung lượng/);
});


test('batch drop of all eight clips in arbitrary order maps by name, never selected shot', () => {
    const filenames = [8, 3, 5, 1, 7, 2, 6, 4].map(n => file(`shot-${String(n).padStart(3, '0')}.mp4`));
    const shots = Array.from({length: 8}, (_, i) => ({shot: i + 1}));
    const plan = planBatchVideoImport(filenames, shots);
    assert.equal(plan.ready.length, 8);
    for (const entry of plan.ready) assert.equal(entry.file.name, `shot-${String(entry.shot).padStart(3, '0')}.mp4`);
    const protectedPlan = planBatchVideoImport(filenames, shots.map(s => s.shot === 3 || s.shot === 8 ? {...s, videoUrl: 'existing'} : s));
    assert.deepEqual(protectedPlan.ready.map(s => s.shot).sort((a,b) => a-b), [1,2,4,5,6,7]);
    assert.equal(protectedPlan.skipped.length, 2);
});
