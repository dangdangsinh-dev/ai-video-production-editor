import test from 'node:test';
import assert from 'node:assert/strict';
import { AGENT_PROMPT_TEMPLATES_KEY, BUILTIN_AGENT_PROMPTS, addAgentPromptTemplate, applyAgentPromptTemplate, loadAgentPromptTemplates, saveAgentPromptTemplates, undoAgentPromptTemplate } from './agentPromptTemplates.ts';

test('built-in prompt examples have unique stable ids and nonempty text', () => {
    assert.equal(BUILTIN_AGENT_PROMPTS.length, 6);
    assert.equal(new Set(BUILTIN_AGENT_PROMPTS.map((entry) => entry.id)).size, 6);
    assert.ok(BUILTIN_AGENT_PROMPTS.every((entry) => entry.id.startsWith('builtin-') && entry.name && entry.text.trim()));
});
test('inserting a template preserves existing text and whitespace exactly', () => {
    assert.equal(applyAgentPromptTemplate('My goal  ', 'Template', 'append'), 'My goal  \n\nTemplate');
    assert.equal(applyAgentPromptTemplate('Goal\n', 'Template', 'append'), 'Goal\n\nTemplate');
    assert.equal(applyAgentPromptTemplate('Goal\n\n', 'Template', 'append'), 'Goal\n\nTemplate');
    assert.equal(applyAgentPromptTemplate('', 'Template', 'append'), 'Template');
    assert.equal(applyAgentPromptTemplate('Goal', 'Template', 'replace'), 'Template');
    assert.equal(applyAgentPromptTemplate('Goal', '  ', 'replace'), 'Goal');
});
test('template undo never overwrites text manually changed since insertion', () => {
    const last = { before: 'Original', after: 'New' };
    assert.equal(undoAgentPromptTemplate('New', last), 'Original');
    assert.equal(undoAgentPromptTemplate('New edited', last), undefined);
    assert.equal(undoAgentPromptTemplate('New', null), undefined);
});
test('personal templates validate bounds, ids and duplicate names', () => {
    const result = addAgentPromptTemplate([], 'personal-a', '  Mẫu riêng  ', '  text  ');
    assert.equal(result.ok, true);
    if (!result.ok) return;
    assert.deepEqual(result.template, { id: 'personal-a', name: 'Mẫu riêng', text: '  text  ' });
    assert.equal(addAgentPromptTemplate(result.templates, 'personal-b', 'mẫu riêng', 'other').ok, false);
    assert.equal(addAgentPromptTemplate([], 'builtin-pacing', 'Test', 'x').ok, false);
    assert.equal(addAgentPromptTemplate([], 'personal-b', ' ', 'x').ok, false);
    assert.equal(addAgentPromptTemplate([], 'personal-b', 'Test', 'x'.repeat(12001)).ok, false);
});
test('local library storage round trips and rejects invalid stored entries', () => {
    const data = new Map<string, string>();
    const storage = { getItem: (key: string) => data.get(key) ?? null, setItem: (key: string, value: string) => { data.set(key, value); } };
    const template = { id: 'personal-a', name: 'Mẫu', text: 'Nội dung' };
    assert.equal(saveAgentPromptTemplates(storage, [template]), true);
    assert.deepEqual(loadAgentPromptTemplates(storage), [template]);
    data.set(AGENT_PROMPT_TEMPLATES_KEY, JSON.stringify([template, template, { id: 'builtin-pacing', name: 'bad', text: 'bad' }, null]));
    assert.deepEqual(loadAgentPromptTemplates(storage), [template]);
    data.set(AGENT_PROMPT_TEMPLATES_KEY, '{bad');
    assert.deepEqual(loadAgentPromptTemplates(storage), []);
    assert.deepEqual(loadAgentPromptTemplates({ getItem: () => { throw Error('blocked'); } }), []);
    assert.equal(saveAgentPromptTemplates({ setItem: () => { throw Error('quota'); } }, [template]), false);
});
