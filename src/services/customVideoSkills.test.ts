import test from 'node:test';
import assert from 'node:assert/strict';
import { normalizeCustomSkill, upsertCustomSkill, exportCustomSkillPack, importCustomSkillPack } from './customVideoSkills.ts';
import { fastPlanRequest, fastShotPrompt, fastMissingShotPack, parseFastPlan } from './fastProduction.ts';
const input={title:'Phim thơ',summary:'Câu chuyện bằng hình ảnh',planning:'Mỗi cảnh diễn tả một khổ thơ người dùng cung cấp.',visual:'Use original poetic imagery and soft light.'};
test('only creative text and canonical ID retained, never arbitrary executable fields',()=>{
 const s=normalizeCustomSkill({...input,id:'fake',command:'run me',script:'x',tools:['network']});
 assert.deepEqual(Object.keys(s),['id','title','summary','planning','visual']);assert.match(s.id,/^custom:/);
 assert.throws(()=>normalizeCustomSkill({...input,planning:''}));assert.throws(()=>normalizeCustomSkill({...input,visual:'x'.repeat(4001)}));
});
test('editing works, duplicate names rejected, import is atomic and identical items dedupe',()=>{
 const one=upsertCustomSkill([],input);assert.throws(()=>upsertCustomSkill(one,{...input,title:'PHIM THƠ'}));
 const updated=upsertCustomSkill(one,{...input,title:'Phim thơ mới'},one[0].id);assert.equal(updated[0].title,'Phim thơ mới');
 assert.deepEqual(importCustomSkillPack(exportCustomSkillPack(one),one),one);
 assert.throws(()=>importCustomSkillPack(JSON.stringify({schemaVersion:1,skills:[{...input,visual:'different'}]}),one));
 assert.equal(one[0].visual,input.visual);
 assert.throws(()=>importCustomSkillPack('bad',one));assert.throws(()=>importCustomSkillPack('{"schemaVersion":2,"skills":[]}',one));
});
test('custom skills apply to all planning and filming paths, preserving original audio rules',()=>{
 const skill=normalizeCustomSkill(input);const shot=parseFastPlan('[{"description":"original","prompt":"original shot"}]')[0];
 assert.ok(fastPlanRequest('Ý tưởng','',3,'9:16',skill).includes(input.planning));
 assert.ok(fastShotPrompt(shot,'9:16','',skill).includes(input.visual));
 assert.match(fastShotPrompt(shot,'9:16','',skill),/no spoken dialogue/);
 assert.ok(fastMissingShotPack([shot],'9:16','',skill).text.includes(input.visual));
});
