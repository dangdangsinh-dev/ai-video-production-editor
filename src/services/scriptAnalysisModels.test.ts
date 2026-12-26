import test from 'node:test';
import assert from 'node:assert/strict';
import { scriptAnalysisCandidates, isZeroQuotaError, runScriptAnalysisModels, generateProductionGuidelinesText, generateStoryboardContent } from './scriptAnalysisModels.ts';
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

test('production guidelines use catalog Flash candidates, never the unavailable Pro model', async () => {
  const calls: string[] = [];
  const prompt = 'Create production guidelines. Script: INT. CAFE - DAY';
  const ai = { models: {
    list: async () => [
      { name: 'models/gemini-3.1-pro-preview', supportedActions: ['generateContent'] },
      { name: 'models/gemini-3-flash-preview', supportedActions: ['generateContent'] },
      { name: 'models/gemini-3.5-flash-lite', supportedActions: ['generateContent'] },
      { name: 'models/gemini-3.6-flash-tts', supportedActions: ['generateContent'] },
    ],
    generateContent: async (params: { model: string; contents: string }) => {
      calls.push(params.model);
      assert.equal(params.contents, prompt);
      if (params.model === 'gemini-3-flash-preview') throw new Error('429 Quota exceeded, limit: 0');
      return { text: 'Production guidelines' };
    }
  }} as unknown as Parameters<typeof generateProductionGuidelinesText>[0];
  assert.equal(await generateProductionGuidelinesText(ai, 'gemini-3-flash-preview', prompt), 'Production guidelines');
  assert.deepEqual(calls, ['gemini-3-flash-preview', 'gemini-3.5-flash-lite']);
});
test('production guidelines stop on a temporary quota error', async () => {
  let count = 0;
  const ai = { models: {
    list: async () => [{ name: 'models/gemini-3-flash-preview' }, { name: 'models/gemini-3.5-flash-lite' }],
    generateContent: async () => { count++; throw new Error('429 Quota exceeded, limit: 5'); }
  }} as unknown as Parameters<typeof generateProductionGuidelinesText>[0];
  await assert.rejects(generateProductionGuidelinesText(ai, 'gemini-3-flash-preview', 'prompt'), /429/);
  assert.equal(count, 1);
});


test('storyboard JSON generation preserves schema and uses accessible text models', async () => {
  const calls: string[] = [];
  const config = { responseMimeType: 'application/json' };
  const ai = { models: {
    list: async () => [
      { name: 'models/gemini-3.1-pro-preview', supportedActions: ['generateContent'] },
      { name: 'models/gemini-3-flash-preview', supportedActions: ['generateContent'] },
      { name: 'models/gemini-3.5-flash-lite', supportedActions: ['generateContent'] },
      { name: 'models/gemini-3.1-flash-image-preview', supportedActions: ['generateContent'] },
    ],
    generateContent: async (params: { model: string; contents: string; config: unknown }) => {
      calls.push(params.model);
      assert.equal(params.contents, 'Storyboard: Đinh gặp Ninh');
      assert.deepEqual(params.config, config);
      if (params.model === 'gemini-3-flash-preview') throw new Error('429 Quota exceeded, limit: 0');
      return { text: '{"shots":[{"shot":1,"description":"Đinh gặp Ninh"}]}' };
    },
  }} as unknown as Parameters<typeof generateStoryboardContent>[0];
  const response = await generateStoryboardContent(ai, 'gemini-3-flash-preview', 'Storyboard: Đinh gặp Ninh', config);
  assert.equal(JSON.parse(response.text!).shots[0].shot, 1);
  assert.deepEqual(calls, ['gemini-3-flash-preview', 'gemini-3.5-flash-lite']);
});
test('storyboard quota throttling does not trigger other model calls', async () => {
  const calls: string[] = [];
  const ai = { models: {
    list: async () => [{ name: 'models/gemini-3-flash-preview' }, { name: 'models/gemini-3.5-flash-lite' }],
    generateContent: async (params: { model: string }) => {
      calls.push(params.model);
      throw new Error('429 limit: 5');
    },
  }} as unknown as Parameters<typeof generateStoryboardContent>[0];
  await assert.rejects(generateStoryboardContent(ai, 'gemini-3-flash-preview', 'Storyboard', { responseMimeType: 'application/json' }), /429/);
  assert.deepEqual(calls, ['gemini-3-flash-preview']);
});
