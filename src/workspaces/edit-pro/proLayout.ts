/**
 * Pro editing layout (NLE-style dockable panel groups) for the EDIT workspace.
 *
 * Pure, serialisable state + reducer. No React / DOM imports so it can be
 * unit-tested with `node --test` and driven by agents through plain JSON.
 * Layout and behaviour are modelled on common professional NLE editing
 * workspaces; all labels, icons and styling are our own.
 */

export type ProPanelId =
    | 'source'
    | 'program'
    | 'timeline'
    | 'tools'
    | 'meters'
    | 'project'
    | 'effects'
    | 'markers'
    | 'history'
    | 'info'
    | 'effectControls'
    | 'audioMixer'
    | 'inspector'
    | 'titles'
    | 'transitions'
    | 'lookbook'
    | 'music'
    | 'autocut'
    | 'agent';

export type ProWorkspaceId = 'editing' | 'color' | 'effects' | 'audio' | 'classic';
export type DockWorkspaceId = Exclude<ProWorkspaceId, 'classic'>;

export type EditorToolId = 'selection' | 'trackForward' | 'ripple' | 'razor' | 'slip' | 'pen' | 'hand' | 'type';
export type TrimModeId = 'normal' | 'ripple' | 'roll' | 'slip' | 'slide';

export type DockGroup = {
    kind: 'group';
    id: string;
    tabs: ProPanelId[];
    active: ProPanelId;
    /** Fixed pixel size along the parent split's axis (tool strip, meters). */
    fixedPx?: number;
    /** Compact groups render without a tab strip and do not accept dropped tabs. */
    compact?: boolean;
};

export type DockSplit = {
    kind: 'split';
    id: string;
    dir: 'row' | 'col';
    /** Relative sizes of the children (fixed children keep a placeholder value). */
    sizes: number[];
    children: DockNode[];
};

export type DockNode = DockGroup | DockSplit;

export type MonitorZoom = 'fit' | 25 | 50 | 75 | 100 | 150 | 200;

export type ProLayoutState = {
    version: 1;
    workspace: ProWorkspaceId;
    layouts: Record<DockWorkspaceId, DockNode>;
    /** Optional personal checkpoint per dock workspace, independent of automatic layout saving. */
    savedLayouts?: Partial<Record<DockWorkspaceId, DockNode>>;
    tool: EditorToolId;
    maximizedGroupId: string | null;
    /** Temporary monitor + timeline focus; never persisted. */
    editFocus?: boolean;
    /** Independently hidden groups in the current workspace. */
    hiddenGroupIds?: string[];
    /** Opt-in only: remember collapsed groups separately for each dock workspace. */
    rememberHiddenGroups?: boolean;
    hiddenGroupsByWorkspace?: Partial<Record<DockWorkspaceId, string[]>>;
    focusedPanel: ProPanelId | null;
    /** Track ids hidden in the program monitor (eye toggle). UI-only, not exported. */
    hiddenTrackIds: string[];
    safeMargins: boolean;
    monitorZoom: MonitorZoom;
    projectView: 'icon' | 'list';
};

export const PRO_LAYOUT_STORAGE_KEY = 'edit_workspace_pro_layout_v1';
export const PRO_LAYOUT_BACKUP_KEY = PRO_LAYOUT_STORAGE_KEY + '_backup';

export const PRO_PANELS: Record<ProPanelId, { label: string; hint: string }> = {
    source: { label: 'Quelle', hint: 'Quellmonitor: Medium sichten, In/Out setzen, einfügen' },
    program: { label: 'Programm', hint: 'Programmmonitor der Sequenz' },
    timeline: { label: 'Timeline', hint: 'Sequenz mit Video- und Audiospuren' },
    tools: { label: 'Werkzeuge', hint: 'Werkzeugleiste' },
    meters: { label: 'Pegel', hint: 'Audiopegel der Sequenz' },
    project: { label: 'Projekt', hint: 'Projektmedien' },
    effects: { label: 'Effekte', hint: 'Effekte, Übergänge und Titel' },
    markers: { label: 'Marken', hint: 'In/Out-Marken und Schnittpunkte' },
    history: { label: 'Verlauf', hint: 'Änderungen in dieser Sitzung' },
    info: { label: 'Info', hint: 'Details zur Auswahl' },
    effectControls: { label: 'Effekteinstellungen', hint: 'Bewegung, Deckkraft und GPU-Effekte des Clips' },
    audioMixer: { label: 'Audio-Mixer', hint: 'Clip-Lautstärke pro Spur an der Abspielposition' },
    inspector: { label: 'Eigenschaften', hint: 'Vollständiger Clip-Inspektor' },
    titles: { label: 'Titel', hint: 'Titel, Bauchbinden, Untertitel' },
    transitions: { label: 'Übergänge', hint: 'Übergangsbibliothek' },
    lookbook: { label: 'Lookbook', hint: 'Referenzen, Figuren, Umgebungen' },
    music: { label: 'Musik', hint: 'Musik-Assistent' },
    autocut: { label: 'Auto-Cut', hint: 'KI-Segmentauswahl' },
    agent: { label: 'Agent', hint: 'KI-Schnittvorschläge planen und anwenden' },
};

export const ALL_PANEL_IDS = Object.keys(PRO_PANELS) as ProPanelId[];

/** Panels that are not docked as normal tabs. */
export const COMPACT_PANELS: ProPanelId[] = ['tools', 'meters'];

export const PRO_WORKSPACES: Array<{ id: ProWorkspaceId; label: string; hint: string }> = [
    { id: 'editing', label: 'Schnitt', hint: 'Quelle, Programm, Projekt und Timeline' },
    { id: 'color', label: 'Farbe', hint: 'Großer Programmmonitor mit Effekteinstellungen' },
    { id: 'effects', label: 'Effekte', hint: 'Effektbrowser und Effekteinstellungen im Vordergrund' },
    { id: 'audio', label: 'Audio', hint: 'Audio-Mixer und Pegel im Vordergrund' },
    { id: 'classic', label: 'Klassisch', hint: 'Bisheriges Layout mit Browser, Monitor und Inspektor' },
];

export const EDITOR_TOOLS: Array<{ id: EditorToolId; key: string; label: string; hint: string; status: 'ready' | 'partial' | 'planned' }> = [
    { id: 'selection', key: 'V', label: 'Auswahl', hint: 'Clips auswählen, verschieben und trimmen', status: 'ready' },
    { id: 'trackForward', key: 'A', label: 'Spur vorwärts auswählen', hint: 'Klicken und ziehen verschiebt alle Clips der Spur ab dem Klickpunkt', status: 'ready' },
    { id: 'ripple', key: 'B', label: 'Löschen und Lücke schließen (Ripple)', hint: 'Clipkante trimmen, nachfolgende Clips rücken nach', status: 'ready' },
    { id: 'razor', key: 'C', label: 'Rasierklinge', hint: 'Klick auf einen Clip teilt ihn an dieser Stelle', status: 'ready' },
    { id: 'slip', key: 'Y', label: 'Unterschieben (Slip)', hint: 'Clip ziehen verschiebt den Quellausschnitt, Position und Länge bleiben', status: 'ready' },
    { id: 'pen', key: 'P', label: 'Zeichenstift', hint: 'Keyframes auf Spuren zeichnen – noch nicht verfügbar', status: 'planned' },
    { id: 'hand', key: 'H', label: 'Hand', hint: 'Timeline durch Ziehen verschieben', status: 'ready' },
    { id: 'type', key: 'T', label: 'Text', hint: 'In den Programmmonitor klicken legt einen Textclip an der Abspielposition an', status: 'ready' },
];

const TOOL_IDS = EDITOR_TOOLS.map((tool) => tool.id);
const MONITOR_ZOOMS: MonitorZoom[] = ['fit', 25, 50, 75, 100, 150, 200];

/* ─── Default layouts ─── */

const group = (id: string, tabs: ProPanelId[], extra: Partial<DockGroup> = {}): DockGroup => ({ kind: 'group', id, tabs, active: tabs[0], ...extra });
const split = (id: string, dir: 'row' | 'col', sizes: number[], children: DockNode[]): DockSplit => ({ kind: 'split', id, dir, sizes, children });

const bottomRow = (projectTabs: ProPanelId[], projectSize: number, metersPx: number): DockSplit =>
    split('bottom', 'row', [projectSize, 0, 1 - projectSize, 0], [
        group('g-project', projectTabs),
        group('g-tools', ['tools'], { fixedPx: 38, compact: true }),
        group('g-timeline', ['timeline']),
        group('g-meters', ['meters'], { fixedPx: metersPx, compact: true }),
    ]);

export function createDefaultLayout(workspace: DockWorkspaceId): DockNode {
    switch (workspace) {
        case 'color':
            return split('root', 'col', [0.6, 0.4], [
                split('top', 'row', [0.32, 0.68], [
                    group('g-controls', ['effectControls', 'inspector', 'source', 'audioMixer']),
                    group('g-program', ['program']),
                ]),
                bottomRow(['project', 'effects', 'info', 'markers', 'history', 'titles', 'lookbook', 'music', 'autocut', 'agent'], 0.26, 64),
            ]);
        case 'effects':
            return split('root', 'col', [0.58, 0.42], [
                split('top', 'row', [0.3, 0.45, 0.25], [
                    group('g-controls', ['effectControls', 'source', 'inspector', 'audioMixer']),
                    group('g-program', ['program']),
                    group('g-effects', ['effects', 'titles', 'info']),
                ]),
                bottomRow(['project', 'markers', 'history', 'lookbook', 'music', 'autocut', 'agent'], 0.26, 64),
            ]);
        case 'audio':
            return split('root', 'col', [0.55, 0.45], [
                split('top', 'row', [0.45, 0.55], [
                    group('g-controls', ['audioMixer', 'effectControls', 'source', 'inspector']),
                    group('g-program', ['program']),
                ]),
                bottomRow(['project', 'music', 'effects', 'markers', 'history', 'info', 'titles', 'lookbook', 'autocut', 'agent'], 0.24, 96),
            ]);
        case 'editing':
        default:
            return split('root', 'col', [0.55, 0.45], [
                split('top', 'row', [0.5, 0.5], [
                    group('g-controls', ['source', 'effectControls', 'audioMixer', 'inspector']),
                    group('g-program', ['program']),
                ]),
                bottomRow(['project', 'effects', 'markers', 'history', 'info', 'titles', 'lookbook', 'music', 'autocut', 'agent'], 0.3, 64),
            ]);
    }
}

export function createDefaultProLayoutState(): ProLayoutState {
    return {
        version: 1,
        workspace: 'editing',
        layouts: {
            editing: createDefaultLayout('editing'),
            color: createDefaultLayout('color'),
            effects: createDefaultLayout('effects'),
            audio: createDefaultLayout('audio'),
        },
        savedLayouts: {},
        tool: 'selection',
        maximizedGroupId: null,
        editFocus: false,
        hiddenGroupIds: [],
        rememberHiddenGroups: false,
        hiddenGroupsByWorkspace: {},
        focusedPanel: 'timeline',
        hiddenTrackIds: [],
        safeMargins: false,
        monitorZoom: 'fit',
        projectView: 'icon',
    };
}

/** Where a closed panel goes when it is opened again from the window menu. */
const PANEL_HOME: Partial<Record<ProPanelId, ProPanelId[]>> = {
    source: ['effectControls', 'audioMixer', 'inspector'],
    effectControls: ['source', 'inspector', 'audioMixer'],
    audioMixer: ['source', 'effectControls'],
    inspector: ['effectControls', 'source'],
    transitions: ['effects', 'project'],
};
const DEFAULT_HOME: ProPanelId[] = ['project', 'effects'];

/* ─── Tree helpers ─── */

export function listPanels(node: DockNode): ProPanelId[] {
    if (node.kind === 'group') return [...node.tabs];
    return node.children.flatMap(listPanels);
}

export function listGroups(node: DockNode): DockGroup[] {
    if (node.kind === 'group') return [node];
    return node.children.flatMap(listGroups);
}

export function findGroup(node: DockNode, groupId: string): DockGroup | null {
    return listGroups(node).find((entry) => entry.id === groupId) ?? null;
}

/** Locate the branch to expand, leaving every sibling mounted but hidden. */
export function dockFocusChildIndex(node: DockSplit, maximizedGroupId: string | null): number {
    return maximizedGroupId ? node.children.findIndex((child) => Boolean(findGroup(child, maximizedGroupId))) : -1;
}

export function findGroupOfPanel(node: DockNode, panel: ProPanelId): DockGroup | null {
    return listGroups(node).find((entry) => entry.tabs.includes(panel)) ?? null;
}

/** Focus both editing surfaces, retaining the tool strip only beside the timeline. */
export function editFocusGroupIds(layout: DockNode): string[] | null {
    const program = findGroupOfPanel(layout, 'program');
    const timeline = findGroupOfPanel(layout, 'timeline');
    if (!program || !timeline || program.compact || timeline.compact || program.id === timeline.id) return null;
    const ids = [program.id, timeline.id];
    const tools = findGroupOfPanel(layout, 'tools');
    function hasSiblingTools(node: DockNode): boolean {
        return node.kind === 'split' && (
            (node.children.some(child => child.id === timeline!.id) && node.children.some(child => child.id === tools?.id))
            || node.children.some(hasSiblingTools)
        );
    }
    if (tools?.compact && hasSiblingTools(layout)) ids.push(tools.id);
    return ids;
}

/** Visible branch indices in temporary focus; null means the normal dock. */
export function dockVisibleChildIndexes(node: DockSplit, groupIds: readonly string[] | null): number[] {
    if (!groupIds?.length) return node.children.map((_, index) => index);
    const wanted = new Set(groupIds);
    return node.children.flatMap((child, index) => listGroups(child).some(group => wanted.has(group.id)) ? [index] : []);
}

/** Ignore stale group IDs and recover the dock if its last visible normal group was removed. */
export function normalizeHiddenGroups(layout: DockNode, ids: readonly string[] = []): string[] {
    const groups = listGroups(layout);
    const valid = new Set(groups.map(group => group.id));
    const hidden = [...new Set(ids.filter(id => valid.has(id)))];
    return groups.some(group => !group.compact && !hidden.includes(group.id)) ? hidden : [];
}

/** A compact strip should not reserve a whole empty split when its working neighbors are hidden. */
function compactNeighbors(layout: DockNode, groupId: string): DockGroup[] {
    if (layout.kind !== 'split' || !findGroup(layout, groupId)) return [];
    for (const child of layout.children) {
        if (child.kind === 'split' && findGroup(child, groupId)) {
            const nearby = compactNeighbors(child, groupId);
            if (nearby.length) return nearby;
        }
    }
    return listGroups(layout).filter(group => !group.compact);
}

function isGroupVisible(layout: DockNode, group: DockGroup, hidden: readonly string[]): boolean {
    if (hidden.includes(group.id)) return false;
    if (!group.compact) return true;
    const neighbors = compactNeighbors(layout, group.id);
    return !neighbors.length || neighbors.some(other => !hidden.includes(other.id));
}

function revealDockGroup(layout: DockNode, group: DockGroup, hidden: readonly string[]): string[] {
    let next = hidden.filter(id => id !== group.id);
    if (group.compact && !isGroupVisible(layout, group, next)) {
        const neighbors = compactNeighbors(layout, group.id);
        const partner = neighbors.find(other => other.tabs.includes('timeline')) ?? neighbors[0];
        if (partner) next = next.filter(id => id !== partner.id);
    }
    return normalizeHiddenGroups(layout, next);
}

export function canToggleHiddenGroup(state: ProLayoutState, groupId: string): boolean {
    if (state.workspace === 'classic' || state.editFocus || state.maximizedGroupId) return false;
    const layout = state.layouts[state.workspace];
    const group = findGroup(layout, groupId);
    if (!group) return false;
    const hidden = normalizeHiddenGroups(layout, state.hiddenGroupIds);
    return hidden.includes(groupId) || Boolean(group.compact)
        || listGroups(layout).some(other => !other.compact && other.id !== groupId && !hidden.includes(other.id));
}

/** Shared by the dock and window menu so visibility never disagrees. */
export function visibleDockGroupIds(layout: DockNode, state: ProLayoutState): string[] | null {
    if (state.maximizedGroupId && findGroup(layout, state.maximizedGroupId)) return [state.maximizedGroupId];
    if (state.editFocus) {
        const ids = editFocusGroupIds(layout);
        if (ids) return ids;
    }
    const hidden = normalizeHiddenGroups(layout, state.hiddenGroupIds);
    return hidden.length ? listGroups(layout).filter(group => isGroupVisible(layout, group, hidden)).map(group => group.id) : null;
}

function visibleFocusPanel(layout: DockNode, panel: ProPanelId | null, hidden: readonly string[]): ProPanelId | null {
    const owner = panel ? findGroupOfPanel(layout, panel) : null;
    if (owner && !hidden.includes(owner.id)) return panel;
    const groups = listGroups(layout).filter(group => !group.compact && !hidden.includes(group.id));
    return groups.find(group => group.active === 'timeline')?.active
        ?? groups.find(group => group.active === 'program')?.active ?? groups[0]?.active ?? null;
}

/** Never leave a normal dock stranded with only narrow utility strips. */
export function canClosePanel(layout: DockNode, panel: ProPanelId): boolean {
    const owner = findGroupOfPanel(layout, panel);
    if (!owner) return false;
    return Boolean(owner.compact || listGroups(layout).filter((entry) => !entry.compact).reduce((count, entry) => count + entry.tabs.length, 0) > 1);
}

function uniqueDockId(layout: DockNode, base: string): string {
    const collect = (node: DockNode): string[] => node.kind === 'group' ? [node.id] : [node.id, ...node.children.flatMap(collect)];
    const ids = new Set(collect(layout));
    let id = base;
    let suffix = 2;
    while (ids.has(id)) id = `${base}-${suffix++}`;
    return id;
}

/** Restore compact panels beside the timeline, without moving other tabs. */
function reopenCompactPanel(layout: DockNode, panel: 'tools' | 'meters', workspace: DockWorkspaceId): DockNode {
    const target = findGroupOfPanel(layout, 'timeline') ?? listGroups(layout).find((entry) => !entry.compact);
    const compact = group(uniqueDockId(layout, `g-${panel}`), [panel], {
        compact: true, fixedPx: panel === 'tools' ? 38 : workspace === 'audio' ? 96 : 64,
    });
    const before = panel === 'tools';
    const splitId = uniqueDockId(layout, `reopen-${panel}`);
    const wrap = (node: DockNode): DockSplit => split(splitId, 'row', before ? [0, 1] : [1, 0], before ? [compact, node] : [node, compact]);
    if (!target) return wrap(layout);
    const attach = (node: DockNode): DockNode => {
        if (node.id === target.id) return wrap(node);
        if (node.kind === 'group') return node;
        const index = node.children.findIndex((child) => child.id === target.id);
        if (index >= 0 && node.dir === 'row') {
            const at = index + (before ? 0 : 1);
            const children = [...node.children];
            const sizes = [...node.sizes];
            children.splice(at, 0, compact);
            sizes.splice(at, 0, 0);
            return { ...node, children, sizes };
        }
        const children = node.children.map(attach);
        return children.every((child, i) => child === node.children[i]) ? node : { ...node, children };
    };
    return attach(layout);
}

const mapGroups = (node: DockNode, fn: (entry: DockGroup) => DockGroup | null): DockNode | null => {
    if (node.kind === 'group') return fn(node);
    const children: DockNode[] = [];
    const sizes: number[] = [];
    node.children.forEach((child, index) => {
        const next = mapGroups(child, fn);
        if (next) {
            children.push(next);
            sizes.push(node.sizes[index] ?? 1);
        }
    });
    if (children.length === 0) return null;
    if (children.length === 1) return children[0];
    if (children.length === node.children.length && children.every((child, i) => child === node.children[i])) return node;
    return { ...node, children, sizes };
};

const mapSplit = (node: DockNode, splitId: string, fn: (entry: DockSplit) => DockSplit): DockNode => {
    if (node.kind === 'group') return node;
    if (node.id === splitId) return fn(node);
    const children = node.children.map((child) => mapSplit(child, splitId, fn));
    return children.every((child, i) => child === node.children[i]) ? node : { ...node, children };
};

const isFlexible = (node: DockNode) => node.kind === 'split' || !node.fixedPx;

/**
 * Moves the boundary at divider `index` (between child index and index+1).
 * Fixed children are skipped: the nearest flexible neighbours on each side
 * share the delta. `delta` is in the same units as `sizes`.
 */
export function resizeSizes(sizes: number[], flexible: boolean[], index: number, delta: number, minSize = 0.06): number[] {
    let left = -1;
    for (let i = Math.min(index, sizes.length - 1); i >= 0; i -= 1) if (flexible[i]) { left = i; break; }
    let right = -1;
    for (let i = index + 1; i < sizes.length; i += 1) if (flexible[i]) { right = i; break; }
    if (left < 0 || right < 0 || !Number.isFinite(delta)) return sizes;
    const total = sizes[left] + sizes[right];
    const min = Math.min(minSize, total / 2);
    const nextLeft = Math.max(min, Math.min(total - min, sizes[left] + delta));
    const next = [...sizes];
    next[left] = nextLeft;
    next[right] = total - nextLeft;
    return next;
}

/** Whether the divider between child `index` and `index + 1` can resize anything. */
export function canResizeAt(flexible: boolean[], index: number): boolean {
    return flexible.slice(0, index + 1).some(Boolean) && flexible.slice(index + 1).some(Boolean);
}

export function splitFlexibility(node: DockSplit): boolean[] {
    return node.children.map(isFlexible);
}

/** Snapshot of the geometry at drag start. Fixed utility strips are excluded. */
export type DockResizePlan = {
    sizes: number[];
    flexible: boolean[];
    index: number;
    flexPx: number;
    flexSum: number;
    minSize: number;
};

export function createDockResizePlan(node: DockSplit, axisPx: number, dividerPx: number, index: number): DockResizePlan | null {
    const flexible = splitFlexibility(node);
    if (!Number.isInteger(index) || index < 0 || !canResizeAt(flexible, index)) return null;
    if (!Number.isFinite(axisPx) || !Number.isFinite(dividerPx) || dividerPx < 0 ||
        node.sizes.length !== node.children.length || node.sizes.some((size) => !Number.isFinite(size) || size < 0)) return null;
    const fixedPx = node.children.reduce((sum, child, i) => sum + (flexible[i] ? 0 : (child.kind === 'group' ? child.fixedPx ?? 0 : 0)), 0);
    const flexPx = axisPx - fixedPx - dividerPx * (node.children.length - 1);
    const flexSum = node.sizes.reduce((sum, size, i) => sum + (flexible[i] ? size : 0), 0);
    if (!Number.isFinite(flexPx) || flexPx < 2 || !Number.isFinite(flexSum) || flexSum <= 0) return null;
    return { sizes: [...node.sizes], flexible, index, flexPx, flexSum, minSize: flexSum * Math.min(0.45, 90 / flexPx) };
}

export function dockResizeFromPixels(plan: DockResizePlan, deltaPx: number): number[] {
    if (!Number.isFinite(deltaPx) || deltaPx === 0) return plan.sizes;
    return resizeSizes(plan.sizes, plan.flexible, plan.index, deltaPx / plan.flexPx * plan.flexSum, plan.minSize);
}

export function dockResizeKeyDelta(dir: DockSplit['dir'], key: string, shift = false): number | undefined {
    const step = shift ? 48 : 12;
    if (dir === 'row') return key === 'ArrowLeft' ? -step : key === 'ArrowRight' ? step : undefined;
    return key === 'ArrowUp' ? -step : key === 'ArrowDown' ? step : undefined;
}

export function dockDividerPercent(node: DockSplit, index: number): number {
    const flexible = splitFlexibility(node);
    let left = index;
    while (left >= 0 && !flexible[left]) left--;
    let right = index + 1;
    while (right < flexible.length && !flexible[right]) right++;
    if (left < 0 || right >= flexible.length) return 50;
    const total = node.sizes[left] + node.sizes[right];
    return Number.isFinite(total) && total > 0 ? Math.max(0, Math.min(100, Math.round(node.sizes[left] / total * 100))) : 50;
}

/* ─── Reducer ─── */

export type ProLayoutAction =
    | { type: 'setWorkspace'; workspace: ProWorkspaceId }
    | { type: 'resetWorkspace'; workspace?: DockWorkspaceId }
    | { type: 'saveWorkspaceSnapshot' }
    | { type: 'restoreWorkspaceSnapshot' }
    | { type: 'resize'; splitId: string; sizes: number[]; workspace?: DockWorkspaceId }
    | { type: 'activateTab'; groupId: string; panel: ProPanelId }
    | { type: 'moveTab'; panel: ProPanelId; toGroupId: string; index?: number }
    | { type: 'closePanel'; panel: ProPanelId }
    | { type: 'openPanel'; panel: ProPanelId; groupId?: string }
    | { type: 'toggleMaximize'; groupId?: string }
    | { type: 'focusPanelFull'; panel: ProPanelId }
    | { type: 'toggleEditFocus' }
    | { type: 'toggleGroupHidden'; groupId: string }
    | { type: 'toggleRememberHiddenGroups' }
    | { type: 'restoreDock' }
    | { type: 'setTool'; tool: EditorToolId }
    | { type: 'focusPanel'; panel: ProPanelId | null }
    | { type: 'toggleTrackHidden'; trackId: string }
    | { type: 'setSafeMargins'; value: boolean }
    | { type: 'setMonitorZoom'; zoom: MonitorZoom }
    | { type: 'setProjectView'; view: 'icon' | 'list' };

const withLayout = (state: ProLayoutState, fn: (layout: DockNode) => DockNode): ProLayoutState => {
    if (state.workspace === 'classic') return state;
    const current = state.layouts[state.workspace];
    const next = fn(current);
    if (next === current) return state;
    return {
        ...state,
        layouts: { ...state.layouts, [state.workspace]: next },
        maximizedGroupId: state.maximizedGroupId && !findGroup(next, state.maximizedGroupId) ? null : state.maximizedGroupId,
        editFocus: false,
        hiddenGroupIds: normalizeHiddenGroups(next, state.hiddenGroupIds),
    };
};

export function proLayoutReducer(state: ProLayoutState, action: ProLayoutAction): ProLayoutState {
    const next = reduceProLayout(state, action);
    if (next === state || !next.rememberHiddenGroups || next.workspace === 'classic') return next;
    const ids = normalizeHiddenGroups(next.layouts[next.workspace], next.hiddenGroupIds);
    const previous = next.hiddenGroupsByWorkspace?.[next.workspace] ?? [];
    if (ids.length === previous.length && ids.every((id, i) => id === previous[i])) return next;
    const byWorkspace = { ...next.hiddenGroupsByWorkspace };
    if (ids.length) byWorkspace[next.workspace] = ids;
    else delete byWorkspace[next.workspace];
    return { ...next, hiddenGroupsByWorkspace: byWorkspace };
}

function reduceProLayout(state: ProLayoutState, action: ProLayoutAction): ProLayoutState {
    switch (action.type) {
        case 'setWorkspace':
            if (state.workspace === action.workspace) return state;
            if (action.workspace === 'classic') return { ...state, workspace: 'classic', maximizedGroupId: null, editFocus: false, hiddenGroupIds: [] };
            const layout = state.layouts[action.workspace];
            const hiddenGroupIds = state.rememberHiddenGroups ? normalizeHiddenGroups(layout, state.hiddenGroupsByWorkspace?.[action.workspace]) : [];
            return { ...state, workspace: action.workspace, maximizedGroupId: null, editFocus: false, hiddenGroupIds,
                focusedPanel: hiddenGroupIds.length ? visibleFocusPanel(layout, state.focusedPanel, hiddenGroupIds) : state.focusedPanel };
        case 'resetWorkspace': {
            const target = action.workspace ?? (state.workspace === 'classic' ? null : state.workspace);
            if (!target) return state;
            const hiddenGroupsByWorkspace = { ...state.hiddenGroupsByWorkspace };
            delete hiddenGroupsByWorkspace[target];
            const next = { ...state, layouts: { ...state.layouts, [target]: createDefaultLayout(target) }, hiddenGroupsByWorkspace };
            return target === state.workspace ? { ...next, maximizedGroupId: null, editFocus: false, hiddenGroupIds: [] } : next;
        }
        case 'saveWorkspaceSnapshot': {
            if (state.workspace === 'classic') return state;
            const snapshot = validateNode(state.layouts[state.workspace]);
            if (!snapshot) return state;
            return { ...state, savedLayouts: { ...state.savedLayouts, [state.workspace]: snapshot } };
        }
        case 'restoreWorkspaceSnapshot': {
            if (state.workspace === 'classic') return state;
            const snapshot = validateNode(state.savedLayouts?.[state.workspace]);
            if (!snapshot) return state;
            const focusedPanel = state.focusedPanel && findGroupOfPanel(snapshot, state.focusedPanel)
                ? state.focusedPanel
                : findGroupOfPanel(snapshot, 'timeline') ? 'timeline' : null;
            return { ...state, layouts: { ...state.layouts, [state.workspace]: snapshot }, maximizedGroupId: null, editFocus: false, hiddenGroupIds: [], focusedPanel };
        }
        case 'resize':
            if (state.editFocus || state.hiddenGroupIds?.length) return state;
            if (action.workspace && action.workspace !== state.workspace) return state;
            return withLayout(state, (layout) => mapSplit(layout, action.splitId, (entry) => {
                if (action.sizes.length !== entry.children.length || action.sizes.some((value) => !Number.isFinite(value) || value < 0)) return entry;
                const flexSum = action.sizes.reduce((sum, value, i) => sum + (isFlexible(entry.children[i]) ? value : 0), 0);
                if (!Number.isFinite(flexSum) || flexSum <= 0 || action.sizes.every((value, i) => value === entry.sizes[i])) return entry;
                return { ...entry, sizes: [...action.sizes] };
            }));
        case 'activateTab':
            return withLayout(state, (layout) => mapGroups(layout, (entry) => (
                entry.id === action.groupId && entry.tabs.includes(action.panel) && entry.active !== action.panel ? { ...entry, active: action.panel } : entry
            )) ?? layout);
        case 'moveTab': {
            const next = withLayout(state, (layout) => {
                const target = findGroup(layout, action.toGroupId);
                const source = findGroupOfPanel(layout, action.panel);
                if (!target || !source || target.compact || source.compact) return layout;
                if (source.id === target.id) {
                    if (action.index === undefined) return layout;
                    return mapGroups(layout, (entry) => {
                        if (entry.id !== target.id) return entry;
                        const tabs = entry.tabs.filter((tab) => tab !== action.panel);
                        tabs.splice(Math.max(0, Math.min(tabs.length, action.index ?? tabs.length)), 0, action.panel);
                        return { ...entry, tabs };
                    }) ?? layout;
                }
                return mapGroups(layout, (entry) => {
                    if (entry.id === source.id) {
                        const tabs = entry.tabs.filter((tab) => tab !== action.panel);
                        if (tabs.length === 0) return null;
                        return { ...entry, tabs, active: entry.active === action.panel ? tabs[0] : entry.active };
                    }
                    if (entry.id === target.id) {
                        const tabs = [...entry.tabs];
                        tabs.splice(Math.max(0, Math.min(tabs.length, action.index ?? tabs.length)), 0, action.panel);
                        return { ...entry, tabs, active: action.panel };
                    }
                    return entry;
                }) ?? layout;
            });
            if (next === state || !next.hiddenGroupIds?.includes(action.toGroupId)) return next;
            return { ...next, hiddenGroupIds: next.hiddenGroupIds.filter(id => id !== action.toGroupId) };
        }
        case 'closePanel': {
            const next = withLayout(state, (layout) => {
                if (!canClosePanel(layout, action.panel)) return layout;
                return mapGroups(layout, (entry) => {
                    if (!entry.tabs.includes(action.panel)) return entry;
                    const tabs = entry.tabs.filter((tab) => tab !== action.panel);
                    if (tabs.length === 0) return null;
                    return { ...entry, tabs, active: entry.active === action.panel ? tabs[0] : entry.active };
                }) ?? layout;
            });
            if (next === state) return state;
            const layout = next.workspace === 'classic' ? null : next.layouts[next.workspace];
            return {
                ...next,
                focusedPanel: next.focusedPanel === action.panel ? null : next.focusedPanel,
                maximizedGroupId: layout && next.maximizedGroupId && !findGroup(layout, next.maximizedGroupId) ? null : next.maximizedGroupId,
            };
        }
        case 'openPanel': {
            if (state.workspace === 'classic') return state;
            const workspace = state.workspace;
            const next = withLayout(state, (layout) => {
                const existing = findGroupOfPanel(layout, action.panel);
                if (existing) {
                    return existing.active === action.panel ? layout : (mapGroups(layout, (entry) => (entry.id === existing.id ? { ...entry, active: action.panel } : entry)) ?? layout);
                }
                if (action.panel === 'tools' || action.panel === 'meters') return reopenCompactPanel(layout, action.panel, workspace);
                const groups = listGroups(layout).filter((entry) => !entry.compact);
                const explicit = action.groupId ? groups.find((entry) => entry.id === action.groupId) : undefined;
                const homes = PANEL_HOME[action.panel] ?? DEFAULT_HOME;
                const home = explicit
                    ?? homes.map((panel) => groups.find((entry) => entry.tabs.includes(panel))).find(Boolean)
                    ?? DEFAULT_HOME.map((panel) => groups.find((entry) => entry.tabs.includes(panel))).find(Boolean)
                    ?? groups[0];
                if (!home) {
                    const normal = group(uniqueDockId(layout, 'g-recovered'), [action.panel]);
                    return split(uniqueDockId(layout, 'recovered-dock'), 'row', [1, isFlexible(layout) ? 1 : 0], [normal, layout]);
                }
                return mapGroups(layout, (entry) => (entry.id === home.id ? { ...entry, tabs: [...entry.tabs, action.panel], active: action.panel } : entry)) ?? layout;
            });
            const owner = findGroupOfPanel(next.layouts[workspace], action.panel);
            if (!owner) return state;
            const maximizedGroupId = next.maximizedGroupId === owner.id ? next.maximizedGroupId : null;
            if (next === state && next.focusedPanel === action.panel && next.maximizedGroupId === maximizedGroupId && !state.editFocus && isGroupVisible(next.layouts[workspace], owner, state.hiddenGroupIds ?? [])) return state;
            return { ...next, focusedPanel: action.panel, maximizedGroupId, editFocus: false, hiddenGroupIds: revealDockGroup(next.layouts[workspace], owner, next.hiddenGroupIds ?? []) };
        }
        case 'toggleRememberHiddenGroups':
            if (state.workspace === 'classic') return state;
            return { ...state, rememberHiddenGroups: !state.rememberHiddenGroups, hiddenGroupsByWorkspace: {} };
        case 'toggleGroupHidden': {
            if (state.workspace === 'classic' || !canToggleHiddenGroup(state, action.groupId)) return state;
            const layout = state.layouts[state.workspace];
            const current = normalizeHiddenGroups(layout, state.hiddenGroupIds);
            const group = findGroup(layout, action.groupId)!;
            const hiddenGroupIds = !isGroupVisible(layout, group, current)
                ? revealDockGroup(layout, group, current) : [...current, action.groupId];
            return { ...state, hiddenGroupIds, focusedPanel: visibleFocusPanel(layout, state.focusedPanel, hiddenGroupIds) };
        }
        case 'restoreDock':
            return state.maximizedGroupId || state.editFocus || state.hiddenGroupIds?.length
                ? { ...state, maximizedGroupId: null, editFocus: false, hiddenGroupIds: [] } : state;
        case 'toggleEditFocus': {
            if (state.workspace === 'classic') return state;
            if (state.editFocus) return { ...state, editFocus: false, focusedPanel: visibleFocusPanel(state.layouts[state.workspace], state.focusedPanel, state.hiddenGroupIds ?? []) };
            const layout = state.layouts[state.workspace];
            if (!editFocusGroupIds(layout)) return state;
            // Select the two working tabs if they were docked behind another
            // tab. Do not remove groups or change any saved split ratios.
            const program = findGroupOfPanel(layout, 'program')!;
            const timeline = findGroupOfPanel(layout, 'timeline')!;
            let next = state;
            if (program.active !== 'program') next = proLayoutReducer(next, { type: 'activateTab', groupId: program.id, panel: 'program' });
            if (timeline.active !== 'timeline') next = proLayoutReducer(next, { type: 'activateTab', groupId: timeline.id, panel: 'timeline' });
            return { ...next, maximizedGroupId: null, editFocus: true, focusedPanel: 'timeline' };
        }
        case 'focusPanelFull': {
            if (state.workspace === 'classic') return state;
            const layout = state.layouts[state.workspace];
            const group = findGroupOfPanel(layout, action.panel);
            if (!group || group.compact) return state;
            if (state.maximizedGroupId === group.id && group.active === action.panel) {
                return { ...state, maximizedGroupId: null };
            }
            const next = group.active === action.panel ? state : proLayoutReducer(state, { type: 'activateTab', groupId: group.id, panel: action.panel });
            return { ...next, focusedPanel: action.panel, maximizedGroupId: group.id, editFocus: false, hiddenGroupIds: (next.hiddenGroupIds ?? []).filter(id => id !== group.id) };
        }
        case 'toggleMaximize': {
            if (state.workspace === 'classic') return state;
            if (state.maximizedGroupId) return { ...state, maximizedGroupId: null };
            const layout = state.layouts[state.workspace];
            const targetId = action.groupId ?? (state.focusedPanel ? findGroupOfPanel(layout, state.focusedPanel)?.id : undefined);
            const target = targetId ? findGroup(layout, targetId) : null;
            if (!target || target.compact) return state;
            return { ...state, maximizedGroupId: target.id, editFocus: false, hiddenGroupIds: (state.hiddenGroupIds ?? []).filter(id => id !== target.id) };
        }
        case 'setTool':
            return TOOL_IDS.includes(action.tool) && state.tool !== action.tool ? { ...state, tool: action.tool } : state;
        case 'focusPanel':
            return state.focusedPanel === action.panel ? state : { ...state, focusedPanel: action.panel };
        case 'toggleTrackHidden': {
            const hidden = state.hiddenTrackIds.includes(action.trackId)
                ? state.hiddenTrackIds.filter((id) => id !== action.trackId)
                : [...state.hiddenTrackIds, action.trackId];
            return { ...state, hiddenTrackIds: hidden };
        }
        case 'setSafeMargins':
            return state.safeMargins === action.value ? state : { ...state, safeMargins: action.value };
        case 'setMonitorZoom':
            return MONITOR_ZOOMS.includes(action.zoom) ? { ...state, monitorZoom: action.zoom } : state;
        case 'setProjectView':
            return { ...state, projectView: action.view === 'list' ? 'list' : 'icon' };
        default:
            return state;
    }
}

/* ─── Serialisation ─── */

const isPanelId = (value: unknown): value is ProPanelId => typeof value === 'string' && (ALL_PANEL_IDS as string[]).includes(value);

/** Validates a stored node; returns null when anything is off (caller falls back to the default). */
export function validateNode(raw: unknown, seenPanels = new Set<ProPanelId>(), seenIds = new Set<string>(), depth = 0): DockNode | null {
    if (depth > 32 || !raw || typeof raw !== 'object') return null;
    const node = raw as Record<string, unknown>;
    if (typeof node.id !== 'string' || !node.id || seenIds.has(node.id)) return null;
    seenIds.add(node.id);
    if (node.kind === 'group') {
        if (!Array.isArray(node.tabs) || node.tabs.length === 0 || node.tabs.length > ALL_PANEL_IDS.length) return null;
        const tabs: ProPanelId[] = [];
        for (const tab of node.tabs) {
            if (!isPanelId(tab) || seenPanels.has(tab)) return null;
            seenPanels.add(tab);
            tabs.push(tab);
        }
        const active = isPanelId(node.active) && tabs.includes(node.active) ? node.active : tabs[0];
        const result: DockGroup = { kind: 'group', id: node.id, tabs, active };
        if (typeof node.fixedPx === 'number' && Number.isFinite(node.fixedPx) && node.fixedPx > 0) result.fixedPx = Math.round(Math.min(400, node.fixedPx));
        if (node.compact === true) {
            if (tabs.length !== 1 || !COMPACT_PANELS.includes(tabs[0])) return null;
            result.compact = true;
        }
        return result;
    }
    if (node.kind === 'split') {
        if (node.dir !== 'row' && node.dir !== 'col') return null;
        if (!Array.isArray(node.children) || node.children.length < 2 || node.children.length > ALL_PANEL_IDS.length) return null;
        if (!Array.isArray(node.sizes) || node.sizes.length !== node.children.length) return null;
        const children: DockNode[] = [];
        for (const child of node.children) {
            const parsed = validateNode(child, seenPanels, seenIds, depth + 1);
            if (!parsed) return null;
            children.push(parsed);
        }
        let sizes = node.sizes.map((value) => (typeof value === 'number' && Number.isFinite(value) && value >= 0 ? value : 1));
        const flexSum = sizes.reduce((sum, size, i) => sum + (isFlexible(children[i]) ? size : 0), 0);
        if (!Number.isFinite(flexSum) || (children.some(isFlexible) && flexSum <= 0)) {
            sizes = children.map(child => isFlexible(child) ? 1 : 0);
        }
        return { kind: 'split', id: node.id, dir: node.dir, sizes, children };
    }
    return null;
}

function parseLayoutEnvelope(raw: string | null | undefined): Record<string, unknown> | null {
    if (!raw) return null;
    try {
        const value = JSON.parse(raw);
        return value && typeof value === 'object' && !Array.isArray(value) && value.version === 1 ? value : null;
    } catch { return null; }
}

function storedLayout(raw: unknown): DockNode | null {
    const layout = validateNode(raw);
    return layout && listGroups(layout).some(group => !group.compact) ? layout : null;
}

function record(value: unknown): Record<string, unknown> {
    return value && typeof value === 'object' && !Array.isArray(value) ? value as Record<string, unknown> : {};
}

function fullLayoutEnvelope(raw: string | null | undefined): boolean {
    const parsed = parseLayoutEnvelope(raw);
    const layouts = record(parsed?.layouts);
    return (['editing', 'color', 'effects', 'audio'] as const).every(id => Boolean(storedLayout(layouts[id])));
}

export function serializeProLayoutState(state: ProLayoutState): string {
    // Focus is temporary; the collapsed-group preference is opt-in and is
    // stored per workspace instead of leaking current session visibility.
    return JSON.stringify({ ...state, editFocus: false, hiddenGroupIds: [],
        hiddenGroupsByWorkspace: state.rememberHiddenGroups ? state.hiddenGroupsByWorkspace ?? {} : {} });
}

export function deserializeProLayoutState(raw: string | null | undefined, backupRaw?: string | null): ProLayoutState {
    const fallback = createDefaultProLayoutState();
    const backup = parseLayoutEnvelope(backupRaw);
    const parsed = parseLayoutEnvelope(raw) ?? backup;
    if (!parsed) return fallback;
    const rawLayouts = record(parsed.layouts);
    const backupLayouts = record(backup?.layouts);
    const rawSaved = record(parsed.savedLayouts);
    const layouts = { ...fallback.layouts };
    (Object.keys(layouts) as DockWorkspaceId[]).forEach((workspace) => {
        const node = storedLayout(rawLayouts[workspace]) ?? storedLayout(backupLayouts[workspace]) ?? storedLayout(rawSaved[workspace]);
        if (node) layouts[workspace] = node;
    });
    const savedLayouts: Partial<Record<DockWorkspaceId, DockNode>> = {};
    (Object.keys(layouts) as DockWorkspaceId[]).forEach((workspace) => {
        const node = storedLayout(rawSaved[workspace]);
        if (node) savedLayouts[workspace] = node;
    });
    const workspace = PRO_WORKSPACES.some((entry) => entry.id === parsed.workspace) ? parsed.workspace as ProWorkspaceId : fallback.workspace;
    const tool = TOOL_IDS.includes(parsed.tool as EditorToolId) ? parsed.tool as EditorToolId : fallback.tool;
    const zoom = MONITOR_ZOOMS.includes(parsed.monitorZoom as MonitorZoom) ? parsed.monitorZoom as MonitorZoom : fallback.monitorZoom;
    const maximized = typeof parsed.maximizedGroupId === 'string' && workspace !== 'classic' && findGroup(layouts[workspace], parsed.maximizedGroupId)
        ? parsed.maximizedGroupId
        : null;
    const rememberHiddenGroups = parsed.rememberHiddenGroups === true;
    const hiddenGroupsByWorkspace: Partial<Record<DockWorkspaceId, string[]>> = {};
    if (rememberHiddenGroups) {
        const stored = record(parsed.hiddenGroupsByWorkspace);
        (Object.keys(layouts) as DockWorkspaceId[]).forEach(id => {
            const ids = stored[id];
            if (!Array.isArray(ids)) return;
            const valid = normalizeHiddenGroups(layouts[id], ids.slice(0, ALL_PANEL_IDS.length).filter((value): value is string => typeof value === 'string'));
            if (valid.length) hiddenGroupsByWorkspace[id] = valid;
        });
    }
    const hiddenGroupIds = workspace === 'classic' ? [] : hiddenGroupsByWorkspace[workspace] ?? [];
    const panel = isPanelId(parsed.focusedPanel) ? parsed.focusedPanel : fallback.focusedPanel;
    return {
        version: 1,
        workspace,
        layouts,
        savedLayouts,
        tool,
        maximizedGroupId: maximized,
        editFocus: false,
        hiddenGroupIds,
        rememberHiddenGroups,
        hiddenGroupsByWorkspace,
        focusedPanel: hiddenGroupIds.length && workspace !== 'classic' && !maximized
            ? visibleFocusPanel(layouts[workspace], panel, hiddenGroupIds) : panel,
        hiddenTrackIds: Array.isArray(parsed.hiddenTrackIds) ? parsed.hiddenTrackIds.filter((id): id is string => typeof id === 'string').slice(0, 64) : [],
        safeMargins: parsed.safeMargins === true,
        monitorZoom: zoom,
        projectView: parsed.projectView === 'list' ? 'list' : 'icon',
    };
}

export function loadProLayoutState(storage: Pick<Storage, 'getItem'> | null | undefined): ProLayoutState {
    let primary: string | null = null, backup: string | null = null;
    try { primary = storage?.getItem(PRO_LAYOUT_STORAGE_KEY) ?? null; } catch { /* blocked */ }
    try { backup = storage?.getItem(PRO_LAYOUT_BACKUP_KEY) ?? null; } catch { /* blocked */ }
    return deserializeProLayoutState(primary, backup);
}

export function saveProLayoutState(storage: (Pick<Storage, 'setItem'> & Partial<Pick<Storage, 'getItem'>>) | null | undefined, state: ProLayoutState): void {
    if (!storage) return;
    let serialized: string;
    try { serialized = serializeProLayoutState(state); } catch { return; }
    let previous: string | null = null;
    try { previous = storage.getItem?.(PRO_LAYOUT_STORAGE_KEY) ?? null; } catch { /* still try the primary write */ }
    if (previous === serialized) return;
    // Prioritize committing the primary preference. A quota error while
    // rotating the optional recovery copy must not prevent a normal save.
    try { storage.setItem(PRO_LAYOUT_STORAGE_KEY, serialized); } catch { return; }
    if (!storage.getItem) return;
    if (previous && fullLayoutEnvelope(previous)) {
        try { storage.setItem(PRO_LAYOUT_BACKUP_KEY, previous); } catch { /* storage full */ }
    } else if (fullLayoutEnvelope(serialized)) {
        // Never replace an existing good recovery copy with a corrupted primary.
        try {
            if (!fullLayoutEnvelope(storage.getItem(PRO_LAYOUT_BACKUP_KEY))) storage.setItem(PRO_LAYOUT_BACKUP_KEY, serialized);
        } catch { /* optional backup */ }
    }
}

/* ─── Tools ↔ trim modes ─── */

/** Trim mode a tool implies, or null when the tool leaves the trim mode alone. */
export function trimModeForTool(tool: EditorToolId): TrimModeId | null {
    if (tool === 'selection') return 'normal';
    if (tool === 'ripple') return 'ripple';
    if (tool === 'slip') return 'slip';
    return null;
}

/** Keeps the tool strip in sync when the trim mode changes elsewhere (R/O/U keys, Trim page). */
export function toolForTrimMode(trimMode: TrimModeId, current: EditorToolId): EditorToolId {
    if (current !== 'selection' && current !== 'ripple' && current !== 'slip') return current;
    if (trimMode === 'ripple') return 'ripple';
    if (trimMode === 'slip') return 'slip';
    return 'selection';
}

/* ─── Keyboard ─── */

export type ProShortcutAction =
    | { kind: 'tool'; tool: EditorToolId }
    | { kind: 'splitAtPlayhead' }
    | { kind: 'toggleMaximize' }
    | { kind: 'mark'; edge: 'in' | 'out'; target: 'program' }
    | { kind: 'toggleSourcePlayback' };

export type ShortcutKeyEvent = { key: string; metaKey?: boolean; ctrlKey?: boolean; altKey?: boolean; shiftKey?: boolean };

const TOOL_KEYS: Record<string, EditorToolId> = Object.fromEntries(EDITOR_TOOLS.map((tool) => [tool.key.toLowerCase(), tool.id]));

/**
 * Keys owned by the pro layout. Everything else (Space, J/K/L, arrows,
 * Delete, undo, …) stays with the existing App/Timeline handlers.
 * Source-monitor transport keys are handled by the existing source hotkeys
 * while the source panel has focus.
 */
export function resolveProShortcut(event: ShortcutKeyEvent, focusedPanel: ProPanelId | null): ProShortcutAction | null {
    const key = (event.key || '').toLowerCase();
    const mod = Boolean(event.metaKey || event.ctrlKey);
    if (mod) {
        if (key === 'k' && !event.altKey && !event.shiftKey) return { kind: 'splitAtPlayhead' };
        return null;
    }
    if (event.altKey) return null;
    if (key === '`') return { kind: 'toggleMaximize' };
    if (event.shiftKey) return null;
    if (key === ' ' && focusedPanel === 'source') return { kind: 'toggleSourcePlayback' };
    if ((key === 'i' || key === 'o') && focusedPanel !== 'source') return { kind: 'mark', edge: key === 'i' ? 'in' : 'out', target: 'program' };
    const tool = TOOL_KEYS[key];
    if (tool) return { kind: 'tool', tool };
    return null;
}

/* ─── Type tool ─── */

export type TextAnchor = 'center' | 'top-left' | 'top-center' | 'top-right' | 'bottom-left' | 'bottom-center' | 'bottom-right';

/** Maps a click in the program monitor (0..1 fractions) to the nearest text anchor the renderer supports. */
export function textPositionForPoint(xFraction: number, yFraction: number): TextAnchor {
    const col = xFraction < 1 / 3 ? 'left' : xFraction > 2 / 3 ? 'right' : 'center';
    if (yFraction < 1 / 3) return `top-${col}` as TextAnchor;
    if (yFraction > 2 / 3) return `bottom-${col}` as TextAnchor;
    return 'center';
}
