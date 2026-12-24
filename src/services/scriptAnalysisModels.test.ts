import test from 'node:test';
import assert from 'node:assert/strict';
import { scriptAnalysisCandidates, isZeroQuotaError, runScriptAnalysisModels } from './scriptAnalysisModels.ts';
test('uses account model IDs, excludes non-text and prefers configured model', () => {
  const listed = ['models/gemini-3.8-flash','models/gemini-3.5-flash-lite','models/gemini-3.8-flash-tts','models/gemini-3.1-flash-image-preview','models/gemini-3-flash-preview','models/gemini-4-live','models/gemini-2.5-flash'];
  assert.deepEqual(scriptAnalysisCandidates(listed,'gemini-3-flash-preview'),['gemini-3-flash-preview','gemini-3.5-flash-lite','gemini-3.8-flash','gemini-2.5-flash']);
});
test('uses known candidates only when catalog not available', () => {
  assert.ok(scriptAnalysisCandidates(null,'gemini-3.1-flash-preview').includes('gemini-2.5-flash-lite'));
  assert.deepEqual(scriptAnalysisCandidates([], 'gemini-3.1-flash-preview'), []);
});
test('zero quota falls through to another account model', async () => {
  const attempted: string[] = [];
  assert.equal(await runScriptAnalysisModels(['old','new'], async model => { attempted.push(model); if (model === 'old') throw new Error('429 Quota exceeded, limit: 0'); return 'ok'; }), 'ok');
  assert.deepEqual(attempted,['old','new']);
  assert.equal(isZeroQuotaError(new Error('429 quota exceeded, limit: 5')), false);
});
test('ordinary quota throttling stops instead of making more calls', async () => {
  const attempted: string[] = [];
  await assert.rejects(runScriptAnalysisModels(['a','b'], async model => { attempted.push(model); throw new Error('429 limit: 5'); }), /429/);
  assert.deepEqual(attempted,['a']);
});
test('permission errors do not trigger alternative requests', async () => {
  let count=0;
  await assert.rejects(runScriptAnalysisModels(['a','b'],async () => { count++; throw new Error('403 Permission denied'); }), /403/);
  assert.equal(count,1);
});
