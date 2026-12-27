import test from 'node:test';
import assert from 'node:assert/strict';
import { nextWorkspaceMenuIndex, placePanelMenu } from './workspaceBarControls.ts';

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

test('panel menu opens below when there is room and clamps at the right edge', () => {
    const pos = placePanelMenu({ left: 950, top: 100, bottom: 120 }, 180, 1000, 700);
    assert.deepEqual(pos, { left: 740, top: 124, width: 252, maxHeight: 568 });
});
test('panel menu flips above and scrolls when near the bottom', () => {
    const pos = placePanelMenu({ left: 20, top: 500, bottom: 520 }, 800, 900, 600);
    assert.deepEqual(pos, { left: 20, top: 8, width: 252, maxHeight: 488 });
});
test('narrow viewport menu fits horizontally and can overlay when there is no usable side', () => {
    assert.deepEqual(placePanelMenu({ left: -20, top: 35, bottom: 45 }, 300, 180, 80),
        { left: 8, top: 8, width: 164, maxHeight: 64 });
    const pos = placePanelMenu({ left: 50, top: 5, bottom: 20 }, 500, 140, 320);
    assert.ok(pos.left >= 0);
    assert.ok(pos.left + pos.width <= 140);
    assert.ok(pos.top + pos.maxHeight <= 320);
});
