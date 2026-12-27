import test from 'node:test';
import assert from 'node:assert/strict';
import { aiDraftKey, createAiDraftStore } from './aiDraftStore.ts';

test('drafts stay separated by saved project path and editor field', () => {
    const cache = createAiDraftStore();
    cache.write('/films/a', 'agent-objective', 'A');
    cache.write('/films/a', 'autocut-script', 'Script');
    cache.write('/films/b', 'agent-objective', 'B');
    assert.equal(cache.read('/films/a', 'agent-objective'), 'A');
    assert.equal(cache.read('/films/b', 'agent-objective'), 'B');
    assert.equal(cache.read('/films/a', 'autocut-script'), 'Script');
    assert.equal(cache.read('/films/b', 'autocut-script'), undefined);
    assert.notEqual(aiDraftKey('a|b', 'agent-objective'), aiDraftKey('a', 'agent-objective'));
});
test('unsaved projects are not cached and clearing is preserved as an empty string', () => {
    const cache = createAiDraftStore();
    cache.write(undefined, 'agent-objective', 'Private unsaved text');
    cache.write('  ', 'agent-objective', 'Also unsaved');
    assert.equal(cache.read(undefined, 'agent-objective'), undefined);
    assert.equal(cache.read('  ', 'agent-objective'), undefined);
    cache.write('/a', 'agent-objective', 'Draft');
    cache.write('/a', 'agent-objective', '');
    assert.equal(cache.read('/a', 'agent-objective'), '');
});
test('draft cache is bounded by recent writes and total characters', () => {
    const cache = createAiDraftStore(2, 8);
    cache.write('/a', 'autocut-script', 'aaaa');
    cache.write('/b', 'autocut-script', 'bbbb');
    cache.write('/a', 'autocut-script', 'aa');
    cache.write('/c', 'autocut-script', 'cccc');
    assert.equal(cache.read('/b', 'autocut-script'), undefined);
    assert.equal(cache.read('/a', 'autocut-script'), 'aa');
    assert.equal(cache.read('/c', 'autocut-script'), 'cccc');
    cache.write('/d', 'autocut-script', 'dddddd');
    assert.equal(cache.read('/a', 'autocut-script'), undefined);
    assert.equal(cache.read('/c', 'autocut-script'), undefined);
    assert.equal(cache.read('/d', 'autocut-script'), 'dddddd');
});
test('oversized draft is not truncated or restored as an obsolete prior version', () => {
    const cache = createAiDraftStore(3, 5);
    cache.write('/a', 'agent-objective', 'old');
    cache.write('/a', 'agent-objective', 'too long');
    assert.equal(cache.read('/a', 'agent-objective'), undefined);
    assert.equal(createAiDraftStore().read('/a', 'agent-objective'), undefined);
});
