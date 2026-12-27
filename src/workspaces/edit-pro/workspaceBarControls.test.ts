import test from 'node:test';
import assert from 'node:assert/strict';
import { nextWorkspaceMenuIndex } from './workspaceBarControls.ts';

test('workspace menu arrows navigate and wrap in both directions', () => {
    assert.equal(nextWorkspaceMenuIndex(0, 3, 'ArrowDown'), 1);
    assert.equal(nextWorkspaceMenuIndex(2, 3, 'ArrowDown'), 0);
    assert.equal(nextWorkspaceMenuIndex(0, 3, 'ArrowUp'), 2);
    assert.equal(nextWorkspaceMenuIndex(2, 3, 'ArrowUp'), 1);
});

test('workspace menu supports Home End and unknown focus', () => {
    assert.equal(nextWorkspaceMenuIndex(1, 4, 'Home'), 0);
    assert.equal(nextWorkspaceMenuIndex(1, 4, 'End'), 3);
    assert.equal(nextWorkspaceMenuIndex(-1, 4, 'ArrowDown'), 0);
    assert.equal(nextWorkspaceMenuIndex(-1, 4, 'ArrowUp'), 3);
});

test('workspace menu ignores unrelated keys and empty lists', () => {
    assert.equal(nextWorkspaceMenuIndex(0, 3, 'Enter'), undefined);
    assert.equal(nextWorkspaceMenuIndex(0, 0, 'Home'), undefined);
    assert.equal(nextWorkspaceMenuIndex(0, -1, 'ArrowDown'), undefined);
    assert.equal(nextWorkspaceMenuIndex(0, Infinity, 'ArrowDown'), undefined);
});
