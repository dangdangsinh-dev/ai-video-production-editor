import test from 'node:test';
import assert from 'node:assert/strict';

import {
    ALL_PANEL_IDS,
    canResizeAt,
    canClosePanel,
    createDefaultLayout,
    createDockResizePlan,
    dockResizeFromPixels,
    dockResizeKeyDelta,
    dockDividerPercent,
    dockFocusChildIndex,
    dockVisibleChildIndexes,
    editFocusGroupIds,
    canToggleHiddenGroup,
    normalizeHiddenGroups,
    visibleDockGroupIds,
    createDefaultProLayoutState,
    deserializeProLayoutState,
    findGroup,
    findGroupOfPanel,
    listPanels,
    listGroups,
    loadProLayoutState,
    proLayoutReducer,
    PRO_LAYOUT_STORAGE_KEY,
    PRO_LAYOUT_BACKUP_KEY,
    resizeSizes,
    resolveProShortcut,
    saveProLayoutState,
    serializeProLayoutState,
    textPositionForPoint,
    toolForTrimMode,
    trimModeForTool,
    validateNode,
} from './proLayout.ts';
import type { DockSplit, DockWorkspaceId } from './proLayout.ts';

const WORKSPACES: DockWorkspaceId[] = ['editing', 'color', 'effects', 'audio'];

test('default layouts contain every core panel exactly once', () => {
    for (const workspace of WORKSPACES) {
        const panels = listPanels(createDefaultLayout(workspace));
        assert.equal(new Set(panels).size, panels.length, `${workspace} has duplicate panels`);
        for (const core of ['source', 'program', 'timeline', 'tools', 'meters', 'project', 'effects', 'effectControls', 'audioMixer', 'markers', 'history', 'info'] as const) {
            assert.ok(panels.includes(core), `${workspace} misses ${core}`);
        }
        assert.ok(validateNode(createDefaultLayout(workspace)), `${workspace} does not validate`);
    }
});

test('editing layout puts source/program on top and tools, timeline, meters at the bottom', () => {
    const root = createDefaultLayout('editing') as DockSplit;
    assert.equal(root.dir, 'col');
    const [top, bottom] = root.children as DockSplit[];
    assert.deepEqual(listPanels(top).slice(0, 1), ['source']);
    assert.ok(listPanels(top).includes('program'));
    assert.deepEqual(bottom.children.map((child) => (child.kind === 'group' ? child.tabs[0] : null)), ['project', 'tools', 'timeline', 'meters']);
});

test('serialisation round-trips and survives garbage', () => {
    const state = proLayoutReducer(proLayoutReducer(createDefaultProLayoutState(), { type: 'setWorkspace', workspace: 'audio' }), { type: 'setTool', tool: 'razor' });
    const restored = deserializeProLayoutState(serializeProLayoutState(state));
    assert.deepEqual(restored, state);
    assert.deepEqual(deserializeProLayoutState('{nope'), createDefaultProLayoutState());
    assert.deepEqual(deserializeProLayoutState(null), createDefaultProLayoutState());
    const partial = deserializeProLayoutState(JSON.stringify({ version: 1, workspace: 'color', tool: 'laser', layouts: { editing: { kind: 'group', id: 'x', tabs: ['nope'] } } }));
    assert.equal(partial.workspace, 'color');
    assert.equal(partial.tool, 'selection');
    assert.deepEqual(partial.layouts.editing, createDefaultLayout('editing'));
});

test('validateNode rejects duplicate panels and ids', () => {
    assert.equal(validateNode({ kind: 'split', id: 'r', dir: 'row', sizes: [1, 1], children: [
        { kind: 'group', id: 'a', tabs: ['program'], active: 'program' },
        { kind: 'group', id: 'b', tabs: ['program'], active: 'program' },
    ] }), null);
    assert.equal(validateNode({ kind: 'split', id: 'r', dir: 'row', sizes: [1, 1], children: [
        { kind: 'group', id: 'a', tabs: ['program'], active: 'program' },
        { kind: 'group', id: 'a', tabs: ['source'], active: 'source' },
    ] }), null);
});

test('storage helpers tolerate throwing storage', () => {
    const throwing = { getItem: () => { throw new Error('blocked'); }, setItem: () => { throw new Error('full'); } };
    assert.deepEqual(loadProLayoutState(throwing), createDefaultProLayoutState());
    assert.doesNotThrow(() => saveProLayoutState(throwing, createDefaultProLayoutState()));
    const store = new Map<string, string>();
    const memory = { getItem: (key: string) => store.get(key) ?? null, setItem: (key: string, value: string) => { store.set(key, value); } };
    const state = proLayoutReducer(createDefaultProLayoutState(), { type: 'setSafeMargins', value: true });
    saveProLayoutState(memory, state);
    assert.ok(store.has(PRO_LAYOUT_STORAGE_KEY));
    assert.equal(loadProLayoutState(memory).safeMargins, true);
});

test('moveTab moves a panel between groups and removes emptied groups', () => {
    let state = createDefaultProLayoutState();
    state = proLayoutReducer(state, { type: 'moveTab', panel: 'effects', toGroupId: 'g-controls' });
    const layout = state.layouts.editing;
    assert.equal(findGroupOfPanel(layout, 'effects')?.id, 'g-controls');
    assert.equal(findGroup(layout, 'g-controls')?.active, 'effects');
    assert.ok(!findGroup(layout, 'g-project')?.tabs.includes('effects'));
    // Program group has one tab: moving it away removes the group and collapses the split.
    state = proLayoutReducer(state, { type: 'moveTab', panel: 'program', toGroupId: 'g-controls' });
    assert.equal(findGroup(state.layouts.editing, 'g-program'), null);
    assert.ok(validateNode(state.layouts.editing));
    // Compact groups do not accept tabs.
    const before = state;
    state = proLayoutReducer(state, { type: 'moveTab', panel: 'info', toGroupId: 'g-tools' });
    assert.equal(state, before);
});

test('close and reopen a panel', () => {
    let state = createDefaultProLayoutState();
    state = proLayoutReducer(state, { type: 'closePanel', panel: 'history' });
    assert.ok(!listPanels(state.layouts.editing).includes('history'));
    state = proLayoutReducer(state, { type: 'openPanel', panel: 'history' });
    assert.equal(findGroupOfPanel(state.layouts.editing, 'history')?.id, 'g-project');
    assert.equal(state.focusedPanel, 'history');
    state = proLayoutReducer(state, { type: 'openPanel', panel: 'transitions' });
    assert.ok(listPanels(state.layouts.editing).includes('transitions'));
    for (const panel of ALL_PANEL_IDS) state = proLayoutReducer(state, { type: 'openPanel', panel });
    assert.equal(new Set(listPanels(state.layouts.editing)).size, ALL_PANEL_IDS.length);
});

test('layout actions are no-ops in the classic workspace and maximize toggles', () => {
    let state = proLayoutReducer(createDefaultProLayoutState(), { type: 'setWorkspace', workspace: 'classic' });
    assert.equal(proLayoutReducer(state, { type: 'closePanel', panel: 'program' }), state);
    state = proLayoutReducer(state, { type: 'setWorkspace', workspace: 'editing' });
    state = proLayoutReducer(state, { type: 'focusPanel', panel: 'program' });
    state = proLayoutReducer(state, { type: 'toggleMaximize' });
    assert.equal(state.maximizedGroupId, 'g-program');
    state = proLayoutReducer(state, { type: 'toggleMaximize' });
    assert.equal(state.maximizedGroupId, null);
});

test('resize keeps totals and skips fixed children', () => {
    const flexible = [true, false, true, false];
    const next = resizeSizes([0.3, 0, 0.7, 0], flexible, 0, 0.1);
    assert.deepEqual(next.map((value) => Math.round(value * 100) / 100), [0.4, 0, 0.6, 0]);
    // Divider between tools (fixed) and timeline still moves project/timeline boundary.
    assert.deepEqual(resizeSizes([0.3, 0, 0.7, 0], flexible, 1, -0.1).map((value) => Math.round(value * 100) / 100), [0.2, 0, 0.8, 0]);
    // Clamped to the minimum.
    assert.ok(resizeSizes([0.3, 0, 0.7, 0], flexible, 0, -5)[0] >= 0.06 - 1e-9);
    assert.equal(canResizeAt(flexible, 2), false);
    assert.equal(canResizeAt(flexible, 0), true);
    let state = createDefaultProLayoutState();
    state = proLayoutReducer(state, { type: 'resize', splitId: 'top', sizes: [0.4, 0.6] });
    assert.deepEqual(((state.layouts.editing as DockSplit).children[0] as DockSplit).sizes, [0.4, 0.6]);
    const same = proLayoutReducer(state, { type: 'resize', splitId: 'top', sizes: [1] });
    assert.deepEqual(((same.layouts.editing as DockSplit).children[0] as DockSplit).sizes, [0.4, 0.6]);
});

test('tool and trim mode stay in sync', () => {
    assert.equal(trimModeForTool('selection'), 'normal');
    assert.equal(trimModeForTool('ripple'), 'ripple');
    assert.equal(trimModeForTool('slip'), 'slip');
    assert.equal(trimModeForTool('razor'), null);
    assert.equal(toolForTrimMode('ripple', 'selection'), 'ripple');
    assert.equal(toolForTrimMode('roll', 'ripple'), 'selection');
    assert.equal(toolForTrimMode('ripple', 'razor'), 'razor');
});

test('shortcut mapping', () => {
    assert.deepEqual(resolveProShortcut({ key: 'c' }, 'timeline'), { kind: 'tool', tool: 'razor' });
    assert.deepEqual(resolveProShortcut({ key: 'A' }, null), { kind: 'tool', tool: 'trackForward' });
    assert.deepEqual(resolveProShortcut({ key: 't' }, 'program'), { kind: 'tool', tool: 'type' });
    assert.deepEqual(resolveProShortcut({ key: 'k', metaKey: true }, 'timeline'), { kind: 'splitAtPlayhead' });
    assert.deepEqual(resolveProShortcut({ key: 'k', ctrlKey: true }, 'timeline'), { kind: 'splitAtPlayhead' });
    assert.equal(resolveProShortcut({ key: 'k' }, 'timeline'), null, 'plain K stays with the App transport');
    assert.equal(resolveProShortcut({ key: ' ' }, 'timeline'), null, 'Space stays with the App');
    assert.deepEqual(resolveProShortcut({ key: ' ' }, 'source'), { kind: 'toggleSourcePlayback' });
    assert.deepEqual(resolveProShortcut({ key: 'i' }, 'program'), { kind: 'mark', edge: 'in', target: 'program' });
    assert.equal(resolveProShortcut({ key: 'i' }, 'source'), null, 'source marks use the source hotkeys');
    assert.equal(resolveProShortcut({ key: 'c', metaKey: true }, 'timeline'), null, 'copy stays with the Timeline');
    assert.equal(resolveProShortcut({ key: 'v', altKey: true }, 'timeline'), null, 'Alt+V stays with the App');
    assert.equal(resolveProShortcut({ key: 'z', metaKey: true }, 'timeline'), null);
    assert.deepEqual(resolveProShortcut({ key: '`' }, 'program'), { kind: 'toggleMaximize' });
});

test('type tool click maps to a text anchor', () => {
    assert.equal(textPositionForPoint(0.1, 0.1), 'top-left');
    assert.equal(textPositionForPoint(0.5, 0.9), 'bottom-center');
    assert.equal(textPositionForPoint(0.9, 0.5), 'center');
    assert.equal(textPositionForPoint(0.9, 0.95), 'bottom-right');
});

test('direct program and timeline focus can switch and restore without changing dock geometry', () => {
    const initial = createDefaultProLayoutState();
    const geometry = initial.layouts;
    const program = proLayoutReducer(initial, { type: 'focusPanelFull', panel: 'program' });
    assert.equal(program.maximizedGroupId, findGroupOfPanel(initial.layouts.editing, 'program')?.id);
    const timeline = proLayoutReducer(program, { type: 'focusPanelFull', panel: 'timeline' });
    assert.equal(timeline.maximizedGroupId, findGroupOfPanel(initial.layouts.editing, 'timeline')?.id);
    assert.deepEqual(timeline.layouts, geometry);
    const restored = proLayoutReducer(timeline, { type: 'restoreDock' });
    assert.equal(restored.maximizedGroupId, null);
    assert.deepEqual(restored.layouts, geometry);
});

test('focus can toggle off, does not recreate closed panels, and ignores classic layout', () => {
    let st = createDefaultProLayoutState();
    st = proLayoutReducer(st, { type: 'focusPanelFull', panel: 'program' });
    st = proLayoutReducer(st, { type: 'focusPanelFull', panel: 'program' });
    assert.equal(st.maximizedGroupId, null);
    st = proLayoutReducer(st, { type: 'closePanel', panel: 'program' });
    assert.equal(proLayoutReducer(st, { type: 'focusPanelFull', panel: 'program' }), st);
    st = proLayoutReducer(st, { type: 'setWorkspace', workspace: 'classic' });
    assert.equal(proLayoutReducer(st, { type: 'focusPanelFull', panel: 'timeline' }), st);
});

test('saved workspace snapshot restores only dock geometry and preserves current project controls', () => {
    let state = createDefaultProLayoutState();
    state = proLayoutReducer(state, { type: 'resize', splitId: 'top', sizes: [0.35, 0.65] });
    state = proLayoutReducer(state, { type: 'closePanel', panel: 'history' });
    const custom = state.layouts.editing;
    state = proLayoutReducer(state, { type: 'saveWorkspaceSnapshot' });
    assert.deepEqual(state.savedLayouts?.editing, custom);
    state = proLayoutReducer(state, { type: 'resetWorkspace' });
    state = proLayoutReducer(state, { type: 'setTool', tool: 'razor' });
    state = proLayoutReducer(state, { type: 'toggleTrackHidden', trackId: 'video1' });
    state = proLayoutReducer(state, { type: 'focusPanelFull', panel: 'timeline' });
    const other = state.layouts.audio;
    state = proLayoutReducer(state, { type: 'restoreWorkspaceSnapshot' });
    assert.deepEqual(state.layouts.editing, custom);
    assert.equal(state.layouts.audio, other);
    assert.equal(state.tool, 'razor');
    assert.deepEqual(state.hiddenTrackIds, ['video1']);
    assert.equal(state.maximizedGroupId, null);
    assert.deepEqual(state.savedLayouts?.editing, custom);
});

test('snapshots are isolated per workspace and an explicit save replaces only that checkpoint', () => {
    let state = proLayoutReducer(createDefaultProLayoutState(), { type: 'saveWorkspaceSnapshot' });
    const edit = state.savedLayouts?.editing;
    state = proLayoutReducer(state, { type: 'setWorkspace', workspace: 'audio' });
    assert.equal(proLayoutReducer(state, { type: 'restoreWorkspaceSnapshot' }), state);
    state = proLayoutReducer(state, { type: 'saveWorkspaceSnapshot' });
    state = proLayoutReducer(state, { type: 'closePanel', panel: 'project' });
    state = proLayoutReducer(state, { type: 'saveWorkspaceSnapshot' });
    assert.equal(state.savedLayouts?.editing, edit);
    assert.deepEqual(state.savedLayouts?.audio, state.layouts.audio);
    assert.ok(!listPanels(state.savedLayouts!.audio!).includes('project'));
    state = proLayoutReducer(state, { type: 'setWorkspace', workspace: 'classic' });
    assert.equal(proLayoutReducer(state, { type: 'saveWorkspaceSnapshot' }), state);
    assert.equal(proLayoutReducer(state, { type: 'restoreWorkspaceSnapshot' }), state);
});

test('snapshot persistence supports older storage and rejects damaged snapshots independently', () => {
    let state = createDefaultProLayoutState();
    state = proLayoutReducer(state, { type: 'saveWorkspaceSnapshot' });
    state = proLayoutReducer(state, { type: 'setWorkspace', workspace: 'color' });
    state = proLayoutReducer(state, { type: 'saveWorkspaceSnapshot' });
    assert.deepEqual(deserializeProLayoutState(serializeProLayoutState(state)), state);
    const raw = JSON.parse(serializeProLayoutState(state));
    raw.savedLayouts.color = { kind: 'group', id: 'bad', tabs: ['invalid'] };
    const restored = deserializeProLayoutState(JSON.stringify(raw));
    assert.deepEqual(restored.savedLayouts?.editing, state.savedLayouts?.editing);
    assert.equal(restored.savedLayouts?.color, undefined);
    assert.deepEqual(restored.layouts, state.layouts);
    delete raw.savedLayouts;
    assert.deepEqual(deserializeProLayoutState(JSON.stringify(raw)).savedLayouts, {});
});

test('snapshot restore repairs a focused panel which is absent from the saved geometry', () => {
    let state = createDefaultProLayoutState();
    state = proLayoutReducer(state, { type: 'closePanel', panel: 'history' });
    state = proLayoutReducer(state, { type: 'saveWorkspaceSnapshot' });
    state = proLayoutReducer(state, { type: 'openPanel', panel: 'history' });
    assert.equal(state.focusedPanel, 'history');
    state = proLayoutReducer(state, { type: 'restoreWorkspaceSnapshot' });
    assert.equal(state.focusedPanel, 'timeline');
    assert.ok(!listPanels(state.layouts.editing).includes('history'));
});

test('closing every ordinary panel leaves one usable panel and still allows recovery', () => {
    let state = createDefaultProLayoutState();
    for (const panel of ALL_PANEL_IDS) state = proLayoutReducer(state, { type: 'closePanel', panel });
    const panels = listPanels(state.layouts.editing);
    assert.equal(panels.length, 1);
    assert.equal(canClosePanel(state.layouts.editing, panels[0]), false);
    assert.equal(proLayoutReducer(state, { type: 'closePanel', panel: panels[0] }), state);
    state = proLayoutReducer(state, { type: 'openPanel', panel: 'timeline' });
    assert.ok(listPanels(state.layouts.editing).includes('timeline'));
    assert.ok(validateNode(state.layouts.editing));
});

test('reopened tools and meter strips restore compact geometry in all workspaces', () => {
    for (const workspace of WORKSPACES) {
        let state = proLayoutReducer(createDefaultProLayoutState(), { type: 'setWorkspace', workspace });
        for (const panel of ['tools', 'meters'] as const) {
            state = proLayoutReducer(state, { type: 'closePanel', panel });
            assert.equal(findGroupOfPanel(state.layouts[workspace], panel), null);
            state = proLayoutReducer(state, { type: 'openPanel', panel });
            const group = findGroupOfPanel(state.layouts[workspace], panel);
            assert.equal(group?.compact, true);
            assert.equal(group?.fixedPx, panel === 'tools' ? 38 : workspace === 'audio' ? 96 : 64);
            assert.deepEqual(group?.tabs, [panel]);
            assert.ok(validateNode(state.layouts[workspace]));
            assert.equal(proLayoutReducer(state, { type: 'openPanel', panel }), state);
        }
    }
});

test('legacy compact-only dock can reopen an ordinary panel without reset', () => {
    const state = createDefaultProLayoutState();
    state.layouts.editing = { kind: 'group', id: 'g-tools', tabs: ['tools'], active: 'tools', compact: true, fixedPx: 38 };
    const next = proLayoutReducer(state, { type: 'openPanel', panel: 'program' });
    assert.deepEqual(listPanels(next.layouts.editing), ['program', 'tools']);
    assert.ok(validateNode(next.layouts.editing));
});

test('opening a panel outside a maximized group restores the dock and focuses it', () => {
    let state = proLayoutReducer(createDefaultProLayoutState(), { type: 'focusPanelFull', panel: 'program' });
    state = proLayoutReducer(state, { type: 'openPanel', panel: 'timeline' });
    assert.equal(state.maximizedGroupId, null);
    assert.equal(state.focusedPanel, 'timeline');
    state = proLayoutReducer(state, { type: 'focusPanelFull', panel: 'program' });
    state = proLayoutReducer(state, { type: 'moveTab', panel: 'program', toGroupId: 'g-controls' });
    assert.equal(state.maximizedGroupId, null);
    assert.equal(findGroupOfPanel(state.layouts.editing, 'program')?.id, 'g-controls');
});

test('repeated close open move and focus operations keep every workspace recoverable', () => {
    let seed = 0x12345;
    const random = (length: number) => {
        seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
        return seed % length;
    };
    for (const workspace of WORKSPACES) {
        let state = proLayoutReducer(createDefaultProLayoutState(), { type: 'setWorkspace', workspace });
        for (let i = 0; i < 400; i++) {
            const panel = ALL_PANEL_IDS[random(ALL_PANEL_IDS.length)];
            const groups = listGroups(state.layouts[workspace]).filter((entry) => !entry.compact);
            switch (random(7)) {
                case 0: state = proLayoutReducer(state, { type: 'closePanel', panel }); break;
                case 1: state = proLayoutReducer(state, { type: 'openPanel', panel }); break;
                case 2: state = proLayoutReducer(state, { type: 'moveTab', panel, toGroupId: groups[random(groups.length)].id }); break;
                case 3: state = proLayoutReducer(state, { type: 'focusPanelFull', panel }); break;
                case 4: state = proLayoutReducer(state, { type: 'restoreDock' }); break;
                case 5: state = proLayoutReducer(state, { type: 'saveWorkspaceSnapshot' }); break;
                case 6: state = proLayoutReducer(state, { type: 'restoreWorkspaceSnapshot' }); break;
            }
            const layout = state.layouts[workspace];
            assert.ok(validateNode(layout), `${workspace} step ${i}`);
            assert.ok(listGroups(layout).some((entry) => !entry.compact));
            if (state.maximizedGroupId) assert.ok(findGroup(layout, state.maximizedGroupId));
        }
    }
});

test('dock resizing maps pixel deltas using flexible space, preserving fixed strips', () => {
    const bottom = (createDefaultLayout('editing') as DockSplit).children[1] as DockSplit;
    const plan = createDockResizePlan(bottom, 1000, 4, 1)!;
    assert.equal(plan.flexPx, 886);
    assert.deepEqual(dockResizeFromPixels(plan, 88.6).map((value) => Math.round(value * 100)), [40, 0, 60, 0]);
    assert.deepEqual(dockResizeFromPixels(plan, 0), bottom.sizes);
    assert.deepEqual(dockResizeFromPixels(plan, NaN), bottom.sizes);
    assert.equal(dockDividerPercent(bottom, 1), 30);
    assert.ok(dockResizeFromPixels(plan, -10000)[0] > 0);
});

test('dock resizing ignores invalid dimensions and unavailable dividers', () => {
    const bottom = (createDefaultLayout('editing') as DockSplit).children[1] as DockSplit;
    assert.equal(createDockResizePlan(bottom, 100, 4, 1), null);
    assert.equal(createDockResizePlan(bottom, NaN, 4, 1), null);
    assert.equal(createDockResizePlan(bottom, 1000, 4, 2), null);
    assert.equal(createDockResizePlan({ ...bottom, sizes: [0, 0, 0, 0] }, 1000, 4, 1), null);
});

test('keyboard resize uses only the relevant axis and larger Shift increments', () => {
    assert.equal(dockResizeKeyDelta('row', 'ArrowLeft'), -12);
    assert.equal(dockResizeKeyDelta('row', 'ArrowRight', true), 48);
    assert.equal(dockResizeKeyDelta('col', 'ArrowUp'), -12);
    assert.equal(dockResizeKeyDelta('col', 'ArrowDown', true), 48);
    assert.equal(dockResizeKeyDelta('row', 'ArrowUp'), undefined);
    assert.equal(dockResizeKeyDelta('col', 'ArrowRight'), undefined);
    assert.equal(dockResizeKeyDelta('col', 'Escape'), undefined);
});

test('stale resize events cannot modify a different workspace, and zero geometry is rejected', () => {
    const state = proLayoutReducer(createDefaultProLayoutState(), { type: 'setWorkspace', workspace: 'color' });
    assert.equal(proLayoutReducer(state, { type: 'resize', workspace: 'editing', splitId: 'top', sizes: [0.2, 0.8] }), state);
    assert.equal(proLayoutReducer(state, { type: 'resize', workspace: 'color', splitId: 'top', sizes: [0, 0] }), state);
    const sizes = ((state.layouts.color as DockSplit).children[0] as DockSplit).sizes;
    assert.equal(proLayoutReducer(state, { type: 'resize', splitId: 'top', sizes }), state);
    const next = proLayoutReducer(state, { type: 'resize', workspace: 'color', splitId: 'top', sizes: [0.2, 0.8] });
    assert.notEqual(next, state);
});

test('focus travels through dock branches without changing geometry or hiding on unknown targets', () => {
    const root = createDefaultLayout('editing') as DockSplit;
    const [top, bottom] = root.children as DockSplit[];
    assert.equal(dockFocusChildIndex(root, 'g-program'), 0);
    assert.equal(dockFocusChildIndex(top, 'g-program'), 1);
    assert.equal(dockFocusChildIndex(bottom, 'g-program'), -1);
    assert.equal(dockFocusChildIndex(root, 'g-timeline'), 1);
    assert.equal(dockFocusChildIndex(bottom, 'g-timeline'), 2);
    assert.equal(dockFocusChildIndex(root, null), -1);
    assert.equal(dockFocusChildIndex(root, 'missing'), -1);
    assert.deepEqual(root, createDefaultLayout('editing'));
});

test('editing focus preserves dock proportions and hides auxiliary groups', () => {
    for (const workspace of WORKSPACES) {
        const original = proLayoutReducer(createDefaultProLayoutState(), { type: 'setWorkspace', workspace });
        const layout = original.layouts[workspace];
        const focused = proLayoutReducer(original, { type: 'toggleEditFocus' });
        assert.equal(focused.editFocus, true);
        assert.equal(focused.layouts, original.layouts);
        const ids = editFocusGroupIds(layout)!;
        assert.deepEqual(ids, ['g-program', 'g-timeline', 'g-tools']);
        assert.deepEqual(listGroups(layout).filter(g => ids.includes(g.id)).map(g => g.active).sort(), ['program', 'timeline', 'tools']);
        const root = layout as DockSplit;
        assert.deepEqual(dockVisibleChildIndexes(root, ids), [0, 1]);
        assert.equal(dockVisibleChildIndexes(root.children[0] as DockSplit, ids).length, 1);
        assert.deepEqual(dockVisibleChildIndexes(root.children[1] as DockSplit, ids), [1, 2]);
        const restored = proLayoutReducer(focused, { type: 'restoreDock' });
        assert.equal(restored.editFocus, false);
        assert.equal(restored.layouts, original.layouts);
    }
});

test('editing focus stays temporary and transitions to single-panel maximize', () => {
    const initial = createDefaultProLayoutState();
    const focused = proLayoutReducer(initial, { type: 'toggleEditFocus' });
    assert.equal(deserializeProLayoutState(serializeProLayoutState(focused)).editFocus, false);
    assert.equal(proLayoutReducer(focused, { type: 'toggleEditFocus' }).editFocus, false);
    assert.equal(proLayoutReducer(focused, { type: 'resize', splitId: 'top', sizes: [0.1, 0.9] }), focused);
    assert.equal(proLayoutReducer(focused, { type: 'activateTab', groupId: 'g-program', panel: 'program' }), focused);
    const max = proLayoutReducer(focused, { type: 'focusPanelFull', panel: 'program' });
    assert.equal(max.editFocus, false);
    assert.equal(max.maximizedGroupId, 'g-program');
    const paired = proLayoutReducer(max, { type: 'toggleEditFocus' });
    assert.equal(paired.editFocus, true);
    assert.equal(paired.maximizedGroupId, null);
});

test('opening, closing or moving a panel exits editing focus safely', () => {
    const focused = proLayoutReducer(createDefaultProLayoutState(), { type: 'toggleEditFocus' });
    for (const action of [
        { type: 'openPanel', panel: 'source' },
        { type: 'closePanel', panel: 'program' },
        { type: 'moveTab', panel: 'timeline', toGroupId: 'g-program' },
        { type: 'setWorkspace', workspace: 'color' },
        { type: 'resetWorkspace' },
    ] as const) {
        assert.equal(proLayoutReducer(focused, action).editFocus, false, action.type);
    }
});

test('editing focus refuses missing or co-docked working panels and classic workspace', () => {
    const initial = createDefaultProLayoutState();
    const missing = proLayoutReducer(initial, { type: 'closePanel', panel: 'program' });
    const combined = proLayoutReducer(initial, { type: 'moveTab', panel: 'timeline', toGroupId: 'g-program' });
    const classic = proLayoutReducer(initial, { type: 'setWorkspace', workspace: 'classic' });
    for (const state of [missing, combined, classic]) {
        assert.equal(proLayoutReducer(state, { type: 'toggleEditFocus' }), state);
    }
});

test('editing focus activates working tabs without closing or resizing other panels', () => {
    let state = createDefaultProLayoutState();
    state = proLayoutReducer(state, { type: 'moveTab', panel: 'source', toGroupId: 'g-program' });
    const before = state.layouts.editing;
    const after = proLayoutReducer(state, { type: 'toggleEditFocus' });
    assert.equal(after.editFocus, true);
    assert.equal(findGroupOfPanel(after.layouts.editing, 'program')?.active, 'program');
    assert.deepEqual(listPanels(after.layouts.editing), listPanels(before));
    assert.deepEqual((after.layouts.editing as DockSplit).sizes, (before as DockSplit).sizes);
});


test('groups can be independently hidden and reopened without changing the dock tree', () => {
    const initial = createDefaultProLayoutState();
    let state = proLayoutReducer(initial, { type: 'toggleGroupHidden', groupId: 'g-controls' });
    state = proLayoutReducer(state, { type: 'toggleGroupHidden', groupId: 'g-project' });
    assert.deepEqual(state.hiddenGroupIds, ['g-controls', 'g-project']);
    assert.equal(state.layouts, initial.layouts);
    assert.deepEqual(visibleDockGroupIds(state.layouts.editing, state), ['g-program', 'g-tools', 'g-timeline', 'g-meters']);
    state = proLayoutReducer(state, { type: 'toggleGroupHidden', groupId: 'g-controls' });
    assert.deepEqual(state.hiddenGroupIds, ['g-project']);
    assert.equal(state.layouts, initial.layouts);
    assert.deepEqual(proLayoutReducer(state, { type: 'restoreDock' }).hiddenGroupIds, []);
});

test('hidden groups are temporary, isolated by workspace, and never permit a blank dock', () => {
    let state = createDefaultProLayoutState();
    for (const id of ['g-controls', 'g-project', 'g-program', 'g-tools', 'g-meters']) {
        state = proLayoutReducer(state, { type: 'toggleGroupHidden', groupId: id });
    }
    assert.equal(canToggleHiddenGroup(state, 'g-timeline'), false);
    assert.equal(proLayoutReducer(state, { type: 'toggleGroupHidden', groupId: 'g-timeline' }), state);
    assert.equal(proLayoutReducer(state, { type: 'toggleGroupHidden', groupId: 'missing' }), state);
    assert.deepEqual(visibleDockGroupIds(state.layouts.editing, state), ['g-timeline']);
    assert.deepEqual(deserializeProLayoutState(serializeProLayoutState(state)).hiddenGroupIds, []);
    assert.deepEqual(proLayoutReducer(state, { type: 'setWorkspace', workspace: 'color' }).hiddenGroupIds, []);
    assert.deepEqual(proLayoutReducer(state, { type: 'resetWorkspace' }).hiddenGroupIds, []);
});

test('opening a panel reveals its hidden group without closing any of its tabs', () => {
    const initial = createDefaultProLayoutState();
    const hidden = proLayoutReducer(initial, { type: 'toggleGroupHidden', groupId: 'g-project' });
    const reopened = proLayoutReducer(hidden, { type: 'openPanel', panel: 'agent' });
    assert.deepEqual(reopened.hiddenGroupIds, []);
    assert.equal(findGroupOfPanel(reopened.layouts.editing, 'agent')?.active, 'agent');
    assert.deepEqual(listPanels(reopened.layouts.editing), listPanels(initial.layouts.editing));
    const moved = proLayoutReducer(hidden, { type: 'moveTab', panel: 'source', toGroupId: 'g-project' });
    assert.deepEqual(moved.hiddenGroupIds, []);
    assert.equal(findGroupOfPanel(moved.layouts.editing, 'source')?.id, 'g-project');
});

test('removing the final visible normal group recovers hidden groups instead of leaving an empty dock', () => {
    let state = createDefaultProLayoutState();
    for (const id of ['g-controls', 'g-project', 'g-program']) {
        state = proLayoutReducer(state, { type: 'toggleGroupHidden', groupId: id });
    }
    const closed = proLayoutReducer(state, { type: 'closePanel', panel: 'timeline' });
    assert.deepEqual(closed.hiddenGroupIds, []);
    assert.equal(visibleDockGroupIds(closed.layouts.editing, closed), null);
    assert.deepEqual(normalizeHiddenGroups(closed.layouts.editing, ['missing', 'g-controls', 'g-controls']), ['g-controls']);
});

test('editing focus temporarily overrides independently hidden groups and restores them on exit', () => {
    let state = createDefaultProLayoutState();
    state = proLayoutReducer(state, { type: 'toggleGroupHidden', groupId: 'g-timeline' });
    assert.notEqual(state.focusedPanel, 'timeline');
    const focused = proLayoutReducer(state, { type: 'toggleEditFocus' });
    assert.deepEqual(visibleDockGroupIds(focused.layouts.editing, focused), ['g-program', 'g-timeline', 'g-tools']);
    assert.equal(canToggleHiddenGroup(focused, 'g-program'), false);
    const restored = proLayoutReducer(focused, { type: 'toggleEditFocus' });
    assert.deepEqual(restored.hiddenGroupIds, ['g-timeline']);
    assert.notEqual(restored.focusedPanel, 'timeline');
    assert.equal(proLayoutReducer(restored, { type: 'resize', splitId: 'top', sizes: [0.2, 0.8] }), restored);
    const fullscreen = proLayoutReducer(restored, { type: 'focusPanelFull', panel: 'timeline' });
    assert.deepEqual(fullscreen.hiddenGroupIds, []);
    assert.deepEqual(visibleDockGroupIds(fullscreen.layouts.editing, fullscreen), ['g-timeline']);
});


test('compact-only rows do not waste workspace and reopening a utility strip restores its working neighbor', () => {
    let state = createDefaultProLayoutState();
    for (const id of ['g-project', 'g-timeline']) state = proLayoutReducer(state, { type: 'toggleGroupHidden', groupId: id });
    assert.deepEqual(visibleDockGroupIds(state.layouts.editing, state), ['g-controls', 'g-program']);
    assert.deepEqual(dockVisibleChildIndexes(state.layouts.editing as DockSplit, visibleDockGroupIds(state.layouts.editing, state)), [0]);
    const opened = proLayoutReducer(state, { type: 'openPanel', panel: 'meters' });
    assert.ok(visibleDockGroupIds(opened.layouts.editing, opened)?.includes('g-meters'));
    assert.ok(!opened.hiddenGroupIds?.includes('g-timeline'));
    const toggled = proLayoutReducer(state, { type: 'toggleGroupHidden', groupId: 'g-tools' });
    assert.ok(visibleDockGroupIds(toggled.layouts.editing, toggled)?.includes('g-tools'));
    assert.ok(!toggled.hiddenGroupIds?.includes('g-timeline'));
});


test('remembering collapsed groups is opt-in and survives restart per workspace', () => {
    let state = proLayoutReducer(createDefaultProLayoutState(), { type: 'toggleGroupHidden', groupId: 'g-project' });
    assert.deepEqual(deserializeProLayoutState(serializeProLayoutState(state)).hiddenGroupIds, []);
    state = proLayoutReducer(state, { type: 'toggleRememberHiddenGroups' });
    assert.equal(state.rememberHiddenGroups, true);
    assert.deepEqual(state.hiddenGroupsByWorkspace?.editing, ['g-project']);
    state = proLayoutReducer(state, { type: 'setWorkspace', workspace: 'color' });
    assert.deepEqual(state.hiddenGroupIds, []);
    state = proLayoutReducer(state, { type: 'toggleGroupHidden', groupId: 'g-controls' });
    assert.deepEqual(state.hiddenGroupsByWorkspace?.color, ['g-controls']);
    state = proLayoutReducer(state, { type: 'setWorkspace', workspace: 'editing' });
    assert.deepEqual(state.hiddenGroupIds, ['g-project']);
    const restored = deserializeProLayoutState(serializeProLayoutState(state));
    assert.deepEqual(restored.hiddenGroupIds, ['g-project']);
    assert.deepEqual(proLayoutReducer(restored, { type: 'setWorkspace', workspace: 'color' }).hiddenGroupIds, ['g-controls']);
});

test('restore all clears the remembered current layout, opt-out clears all saved groups', () => {
    let state = proLayoutReducer(createDefaultProLayoutState(), { type: 'toggleRememberHiddenGroups' });
    state = proLayoutReducer(state, { type: 'toggleGroupHidden', groupId: 'g-project' });
    state = proLayoutReducer(state, { type: 'setWorkspace', workspace: 'audio' });
    state = proLayoutReducer(state, { type: 'toggleGroupHidden', groupId: 'g-meters' });
    state = proLayoutReducer(state, { type: 'restoreDock' });
    assert.equal(state.hiddenGroupsByWorkspace?.audio, undefined);
    assert.deepEqual(state.hiddenGroupsByWorkspace?.editing, ['g-project']);
    state = proLayoutReducer(state, { type: 'setWorkspace', workspace: 'editing' });
    state = proLayoutReducer(state, { type: 'toggleRememberHiddenGroups' });
    assert.equal(state.rememberHiddenGroups, false);
    assert.deepEqual(state.hiddenGroupIds, ['g-project']); // unchanged for the current session
    assert.deepEqual(state.hiddenGroupsByWorkspace, {});
    assert.deepEqual(deserializeProLayoutState(serializeProLayoutState(state)).hiddenGroupIds, []);
});

test('damaged remembered group IDs cannot hide the entire working layout', () => {
    const raw = JSON.parse(serializeProLayoutState(createDefaultProLayoutState()));
    raw.rememberHiddenGroups = true;
    raw.hiddenGroupsByWorkspace = {
        editing: ['g-controls', 'g-program', 'g-project', 'g-timeline', 'g-tools', 'g-meters'],
        color: ['missing', 'g-project', 'g-project', 42],
        effects: { bad: true },
    };
    const state = deserializeProLayoutState(JSON.stringify(raw));
    assert.deepEqual(state.hiddenGroupIds, []);
    assert.deepEqual(state.hiddenGroupsByWorkspace, { color: ['g-project'] });
});

test('remembered preferences do not persist temporary editing focus', () => {
    let state = proLayoutReducer(createDefaultProLayoutState(), { type: 'toggleRememberHiddenGroups' });
    state = proLayoutReducer(state, { type: 'toggleGroupHidden', groupId: 'g-timeline' });
    state = proLayoutReducer(state, { type: 'toggleEditFocus' });
    const restored = deserializeProLayoutState(serializeProLayoutState(state));
    assert.equal(restored.editFocus, false);
    assert.deepEqual(restored.hiddenGroupIds, ['g-timeline']);
    assert.notEqual(restored.focusedPanel, 'timeline');
});

test('backup recovers the last valid layout after the primary becomes invalid JSON', () => {
    const data = new Map<string, string>();
    const storage = { getItem: (key: string) => data.get(key) ?? null, setItem: (key: string, value: string) => { data.set(key, value); } };
    const custom = proLayoutReducer(createDefaultProLayoutState(), { type: 'resize', splitId: 'top', sizes: [0.35, 0.65] });
    saveProLayoutState(storage, custom);
    assert.equal(data.get(PRO_LAYOUT_BACKUP_KEY), data.get(PRO_LAYOUT_STORAGE_KEY));
    const later = proLayoutReducer(custom, { type: 'setSafeMargins', value: true });
    saveProLayoutState(storage, later);
    assert.deepEqual(loadProLayoutState(storage), later);
    data.set(PRO_LAYOUT_STORAGE_KEY, 'truncated{');
    assert.deepEqual(loadProLayoutState(storage), custom);
    saveProLayoutState(storage, later);
    assert.equal(data.get(PRO_LAYOUT_BACKUP_KEY), serializeProLayoutState(custom));
});

test('partial corruption recovers only the broken workspace from backup', () => {
    let backup = proLayoutReducer(createDefaultProLayoutState(), { type: 'resize', splitId: 'top', sizes: [0.25, 0.75] });
    const raw = JSON.parse(serializeProLayoutState(backup));
    raw.layouts.editing = { kind: 'group', id: 'broken', tabs: ['not-a-panel'] };
    raw.safeMargins = true;
    const recovered = deserializeProLayoutState(JSON.stringify(raw), serializeProLayoutState(backup));
    assert.deepEqual(recovered.layouts.editing, backup.layouts.editing);
    assert.equal(recovered.safeMargins, true);
    assert.deepEqual(recovered.layouts.color, backup.layouts.color);
});

test('backup storage failure does not block the primary write or reset the current state', () => {
    const data = new Map<string, string>();
    const storage = { getItem: (key: string) => data.get(key) ?? null, setItem: (key: string, value: string) => {
        if (key === PRO_LAYOUT_BACKUP_KEY) throw Error('quota');
        data.set(key, value);
    } };
    const state = proLayoutReducer(createDefaultProLayoutState(), { type: 'setSafeMargins', value: true });
    saveProLayoutState(storage, state);
    assert.deepEqual(loadProLayoutState(storage), state);
    assert.equal(data.has(PRO_LAYOUT_BACKUP_KEY), false);
});

test('damaged compact-only dock restores a normal working layout and zero ratios are repaired', () => {
    const raw = JSON.parse(serializeProLayoutState(createDefaultProLayoutState()));
    raw.layouts.editing = { kind: 'group', id: 'g-tools', tabs: ['tools'], active: 'tools', compact: true, fixedPx: 38 };
    const restored = deserializeProLayoutState(JSON.stringify(raw));
    assert.deepEqual(restored.layouts.editing, createDefaultLayout('editing'));
    const layout = createDefaultLayout('editing') as DockSplit;
    const broken = { ...layout, sizes: [0, 0] };
    const repaired = validateNode(broken) as DockSplit;
    assert.deepEqual(repaired.sizes, [1, 1]);
    assert.equal(validateNode({ kind: 'group', id: 'broken', tabs: ['program'], active: 'program', compact: true }), null);
});
