import test from 'node:test';
import assert from 'node:assert/strict';
import { addShotTechnique, resolveShotStudyDirection, suggestShotTechniqueIds, SHOT_TECHNIQUES } from './shotReferenceDirection.ts';
import { appendStudyDirection } from './referenceVideoStudy.ts';

test('legacy shots inherit project reference direction, without modifying shot', () => {
    const shot = {};
    assert.equal(resolveShotStudyDirection('  Warm light  ', shot), 'Warm light');
    assert.deepEqual(shot, {});
    assert.equal(resolveShotStudyDirection(undefined, shot), '');
});
test('off mode excludes project and stale shot direction', () => {
    assert.equal(resolveShotStudyDirection('Global', {referenceVideoMode:'off',referenceVideoDirection:'Old'}), '');
});
test('custom mode replaces global, even when custom direction is empty', () => {
    assert.equal(resolveShotStudyDirection('Global', {referenceVideoMode:'custom',referenceVideoDirection:'  Detail  '}), 'Detail');
    assert.equal(resolveShotStudyDirection('Global', {referenceVideoMode:'custom'}), '');
});
test('preset additions are duplicate-free, bounded, and do not rewrite user notes', () => {
    const value = addShotTechnique('My notes', 'reaction');
    assert.match(value, /^My notes\n/);
    assert.equal(addShotTechnique(value,'reaction'),value);
    assert.equal(addShotTechnique('Keep','unknown'),'Keep');
    assert.equal(addShotTechnique('x'.repeat(1999),'detail').length,1999);
    assert.equal(SHOT_TECHNIQUES.length, 6);
});
test('per-shot runtime prompts preserve original and neighboring shot settings', () => {
    const base = 'Preserve Đinh and Ninh in 9:16.';
    const global = 'General pacing';
    const a = appendStudyDirection(base, resolveShotStudyDirection(global, {referenceVideoMode:'custom', referenceVideoDirection:'Stable camera'}));
    const b = appendStudyDirection(base, resolveShotStudyDirection(global, {referenceVideoMode:'off'}));
    const c = appendStudyDirection(base, resolveShotStudyDirection(global, {}));
    assert.match(a,/Đinh and Ninh/);
    assert.match(a,/Stable camera/);
    assert.doesNotMatch(a,/General pacing/);
    assert.equal(b,base);
    assert.match(c,/General pacing/);
});

test('local suggestions use explicit Vietnamese and English shot descriptions, with no arbitrary defaults', () => {
    assert.deepEqual(suggestShotTechniqueIds('Cận cảnh ánh mắt của Đinh, ánh sáng tự nhiên'), ['reaction','detail','light']);
    assert.deepEqual(suggestShotTechniqueIds('Wide shot with a static camera'), ['establish','steady']);
    assert.deepEqual(suggestShotTechniqueIds('Đinh và Ninh trò chuyện'), []);
    assert.deepEqual(suggestShotTechniqueIds(''), []);
});
