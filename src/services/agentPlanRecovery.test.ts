import test from 'node:test';
import assert from 'node:assert/strict';
import { classifyAgentFailure, parseAgentPlanResponse, InvalidAgentResponseError, recoverAgentPlan } from './agentPlanRecovery.ts';
import type { EditPlan } from '../types';

const local: EditPlan = {
    id: 'local', createdAt: '2026-01-01T00:00:00Z', objective: 'test',
    summary: 'local', source: 'heuristic', findings: [], operations: [],
    risks: ['Existing warning'],
};
const ai: EditPlan = { ...local, id: 'ai', source: 'ai' };

test('valid empty AI plan is not replaced', async () => {
    assert.equal(await recoverAgentPlan(async () => ai, () => { throw Error('unexpected fallback'); }), ai);
});
test('unconfigured provider is explicitly labelled', async () => {
    const plan = await recoverAgentPlan(async () => null, () => local);
    assert.equal(plan.source, 'heuristic');
    assert.match(plan.risks![0], /Chưa cấu hình/);
    assert.equal(plan.risks![1], 'Existing warning');
    assert.deepEqual(local.risks, ['Existing warning']);
});
for (const [label, error, expected] of [
    ['quota', { status: 429 }, 'rate-limit'],
    ['nested quota', { error: { code: 429, status: 'RESOURCE_EXHAUSTED' } }, 'rate-limit'],
    ['network', new TypeError('Failed to fetch'), 'network'],
    ['local bridge offline', new Error('Local model: Could not reach local server. Is the server running?'), 'network'],
    ['local timeout', new Error('Local server did not answer in time (local).'), 'network'],
    ['timeout', { status: 504 }, 'network'],
    ['server', { status: 503 }, 'server'],
    ['auth', { status: 401 }, 'auth'],
    ['invalid response', new InvalidAgentResponseError(), 'invalid-response'],
] as const) {
    test(`recovers from ${label} without retrying`, async () => {
        let requests = 0, fallbacks = 0;
        assert.equal(classifyAgentFailure(error), expected);
        const plan = await recoverAgentPlan(async () => { requests++; throw error; }, () => { fallbacks++; return local; });
        assert.equal(requests, 1);
        assert.equal(fallbacks, 1);
        assert.equal(plan.source, 'heuristic');
        assert.match(plan.risks![0], /không phải kết quả/);
    });
}
test('unknown programming error is not hidden', async () => {
    const error = new TypeError('Cannot read properties of undefined');
    await assert.rejects(recoverAgentPlan(async () => { throw error; }, () => { throw Error('unexpected fallback'); }), e => e === error);
});
test('fallback error is not swallowed or retried', async () => {
    const error = new Error('fallback failed');
    await assert.rejects(recoverAgentPlan(async () => null, () => { throw error; }), e => e === error);
});
test('accepts empty operations and fenced JSON', () => {
    const data = { summary: 'No edits', findings: [], operations: [] };
    assert.deepEqual(parseAgentPlanResponse(JSON.stringify(data)), data);
    assert.deepEqual(parseAgentPlanResponse('```json\n' + JSON.stringify(data) + '\n```'), data);
});
test('rejects malformed or incomplete AI plan envelope', () => {
    for (const data of [undefined, '', '{}', '[]', 'null', 'broken', '{"summary":"a","operations":[]}', '{"summary":" ","operations":[],"findings":[]}', '{"summary":"a","operations":{},"findings":[]}']) {
        assert.throws(() => parseAgentPlanResponse(data), InvalidAgentResponseError);
    }
});
