import test from 'node:test';
import assert from 'node:assert/strict';
import { fastPlanRequest, parseFastPlan, fastShotPrompt, fastMissingShotPack } from './fastProduction.ts';
const input = [{description:'Đinh gặp Ninh',prompt:'Warm cafe',motionPrompt:'Slow camera',characters:['Đinh','Ninh'],environment:'Cafe'}];
test('quick plan preserves original text and uses numbered shots without needing generated frames', () => {
    const shots = parseFastPlan(JSON.stringify([...input,...input]));
    assert.deepEqual(shots.map(s=>s.shot),[1,2]);
    assert.deepEqual(shots[0].characters,['Đinh','Ninh']);
    assert.equal(shots[0].imageUrl,undefined);
    assert.equal(shots[0].videoUrl,undefined);
});
test('reject invalid or incomplete plans without importing assets', () => {
    assert.throws(()=>parseFastPlan('not JSON'),/JSON/);
    assert.throws(()=>parseFastPlan('[{"description":"x"}]'),/Prompt/);
    assert.throws(()=>parseFastPlan(JSON.stringify([{...input[0],characters:[1]}])),/Tên nhân vật/);
    assert.throws(()=>parseFastPlan(JSON.stringify(Array(31).fill(input[0]))),/30/);
    assert.equal(parseFastPlan(JSON.stringify([{...input[0],shot:77,videoUrl:'https://example.com'}]))[0].videoUrl,undefined);
});
test('plan request explicitly respects vertical ratio and scene count', () => {
    assert.match(fastPlanRequest('romance','warm light',8,'9:16'),/8 cảnh/);
    assert.match(fastPlanRequest('romance','warm light',8,'9:16'),/9:16/);
    assert.throws(()=>fastPlanRequest('','',8,'9:16'),/Ý tưởng/);
});
test('quick prompt preserves character guidance, defaults to ambient only, and honors reference-study opt-out', () => {
    const [shot] = parseFastPlan(JSON.stringify(input));
    const prompt = fastShotPrompt(shot,'9:16','warm light');
    assert.match(prompt,/no spoken dialogue/);
    assert.match(prompt,/Đinh, Ninh/);
    assert.match(prompt,/warm light/);
    assert.doesNotMatch(fastShotPrompt({...shot,referenceVideoMode:'off'},'9:16','warm light'),/warm light/);
    assert.match(fastShotPrompt({...shot,imageUrl:'frame'},'9:16',''),/supplied storyboard frame/);
});

test('batch handoff includes only missing clips in numeric order and preserves individual prompt constraints', () => {
    const [shot] = parseFastPlan(JSON.stringify(input));
    const pack = fastMissingShotPack([{...shot,shot:8},{...shot,shot:2,videoUrl:'existing'},{...shot,shot:3,videoUrl:'  ',referenceVideoMode:'off'}],'9:16','warm light');
    assert.equal(pack.count,2);
    assert.ok(pack.text.indexOf('shot-003.mp4') < pack.text.indexOf('shot-008.mp4'));
    assert.doesNotMatch(pack.text,/shot-002\.mp4/);
    assert.equal((pack.text.match(/no spoken dialogue/g)||[]).length,2);
    assert.equal((pack.text.match(/warm light/g)||[]).length,1);
    assert.deepEqual(fastMissingShotPack([{...shot,videoUrl:'existing'}],'9:16',''),{count:0,text:''});
    assert.throws(()=>fastMissingShotPack([shot,shot],'9:16',''),/trùng/);
    assert.throws(()=>fastMissingShotPack([{...shot,shot:0}],'9:16',''),/không hợp lệ/);
});
