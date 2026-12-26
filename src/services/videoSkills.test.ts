import test from 'node:test';
import assert from 'node:assert/strict';
import { VIDEO_SKILLS, getVideoSkill, isVideoSkill, suggestVideoSkill } from './videoSkills.ts';
import { fastPlanRequest, fastShotPrompt, fastMissingShotPack, parseFastPlan } from './fastProduction.ts';
test('unique built-in skills have actionable planning and visual instructions',()=>{
 assert.equal(VIDEO_SKILLS.length,13);
 assert.equal(new Set(VIDEO_SKILLS.map(s=>s.id)).size,13);
 assert.ok(VIDEO_SKILLS.every(s=>s.planning.length>50&&s.visual.length>50));
 assert.equal(isVideoSkill('unknown'),false);assert.equal(getVideoSkill('unknown').id,'general');
});
test('suggests topics from Vietnamese text conservatively, falls back on unknown or tied topics',()=>{
 assert.equal(suggestVideoSkill('Làm MV ca nhạc cho Đinh'),'music-video');
 assert.equal(suggestVideoSkill('Video CHÚC MỪNG năm mới 2027'),'celebration');
 assert.equal(suggestVideoSkill('Quảng cáo sản phẩm cà phê'),'product');
 assert.equal(suggestVideoSkill('du lịch và nấu ăn'),'general');
 assert.equal(suggestVideoSkill('một ý tưởng mới'),'general');
});
test('every skill is applied to scene planning, per-shot prompt, and batch handoff without changing audio or ratio',()=>{
 const shot=parseFastPlan('[{"description":"Một cảnh độc lập","prompt":"Original scene","characters":[]}]')[0];
 for(const skill of VIDEO_SKILLS){
   const plan=fastPlanRequest('Ý tưởng gốc','',5,'9:16',skill.id);
   assert.ok(plan.includes(skill.planning));assert.match(plan,/5 cảnh/);assert.match(plan,/9:16/);
   const prompt=fastShotPrompt(shot,'9:16','',skill.id);
   assert.ok(prompt.includes(skill.visual));assert.match(prompt,/no spoken dialogue/);assert.match(prompt,/9:16/);
   assert.ok(fastMissingShotPack([shot],'9:16','',skill.id).text.includes(skill.visual));
 }
});
