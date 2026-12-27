/**
 * Renders a ProLayoutState dock tree: resizable splits and tabbed panel
 * groups. Tabs can be dragged onto another group's tab strip to re-dock them,
 * double-clicked (or `) to maximise, and closed / reopened via the window menu.
 */
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Maximize2, Menu, Minimize2, X } from 'lucide-react';
import {
    canResizeAt,
    canClosePanel,
    findGroup,
    listGroups,
    PRO_PANELS,
    createDockResizePlan,
    dockResizeFromPixels,
    dockResizeKeyDelta,
    dockDividerPercent,
    splitFlexibility,
    type DockResizePlan,
    type DockWorkspaceId,
    type DockGroup,
    type DockNode,
    type DockSplit,
    type ProLayoutAction,
    type ProLayoutState,
    type ProPanelId,
} from './proLayout';

const PANEL_DRAG_TYPE = 'application/x-pp-panel';
const DIVIDER_PX = 4;

type DockContext = {
    state: ProLayoutState;
    dispatch: (action: ProLayoutAction) => void;
    renderPanel: (panel: ProPanelId) => React.ReactNode;
    /** Optional per-panel header extras (right side of the tab strip). */
    renderHeaderExtras?: (panel: ProPanelId) => React.ReactNode;
};

type DividerProps = {
    dir: 'row' | 'col';
    enabled: boolean;
    value: number;
    onDragStart: (event: React.PointerEvent<HTMLDivElement>) => void;
    onDragMove: (event: React.PointerEvent<HTMLDivElement>) => void;
    onDragEnd: (event: React.PointerEvent<HTMLDivElement>) => void;
    onKey: (event: React.KeyboardEvent<HTMLDivElement>) => void;
    automationId: string;
};

const Divider: React.FC<DividerProps> = ({ dir, enabled, value, onDragStart, onDragMove, onDragEnd, onKey, automationId }) => (
    <div
        className={`ppx-divider ppx-divider--${dir} ${enabled ? '' : 'ppx-divider--static'}`}
        onPointerDown={enabled ? onDragStart : undefined}
        onPointerMove={enabled ? onDragMove : undefined}
        onPointerUp={onDragEnd}
        onPointerCancel={onDragEnd}
        onLostPointerCapture={onDragEnd}
        onKeyDown={enabled ? onKey : undefined}
        data-automation-id={automationId}
        role={enabled ? 'separator' : undefined}
        tabIndex={enabled ? 0 : undefined}
        aria-label={enabled ? 'Thay đổi kích thước panel' : undefined}
        aria-orientation={enabled ? (dir === 'row' ? 'vertical' : 'horizontal') : undefined}
        aria-valuemin={enabled ? 0 : undefined}
        aria-valuemax={enabled ? 100 : undefined}
        aria-valuenow={enabled ? value : undefined}
        title={enabled ? 'Kéo hoặc dùng phím mũi tên · Shift để điều chỉnh nhanh' : undefined}
        style={{ flex: `0 0 ${DIVIDER_PX}px` }}
    />
);

type DockDrag = { pointerId: number; element: HTMLDivElement; start: number; workspace: DockWorkspaceId; topology: string; plan: DockResizePlan };

const SplitView: React.FC<{ node: DockSplit; ctx: DockContext }> = ({ node, ctx }) => {
    const ref = useRef<HTMLDivElement>(null);
    const drag = useRef<DockDrag | null>(null);
    const flexible = splitFlexibility(node);
    const topology = JSON.stringify([node.id, node.dir, node.children.map((child) => [child.id, child.kind === 'group' ? child.fixedPx : null])]);
    const horizontal = node.dir === 'row';
    const endResize = useCallback(() => {
        const current = drag.current;
        drag.current = null;
        if (!current) return;
        try {
            if (current.element.hasPointerCapture(current.pointerId)) current.element.releasePointerCapture(current.pointerId);
        } catch { /* detached element / already released */ }
    }, []);

    useEffect(() => {
        window.addEventListener('blur', endResize);
        return () => { window.removeEventListener('blur', endResize); endResize(); };
    }, [endResize]);
    useEffect(() => endResize, [ctx.state.workspace, topology, endResize]);

    const planFor = (index: number) => {
        const element = ref.current;
        return element && createDockResizePlan(node, horizontal ? element.clientWidth : element.clientHeight, DIVIDER_PX, index);
    };

    const startResize = (index: number) => (event: React.PointerEvent<HTMLDivElement>) => {
        if (!event.isPrimary || event.button !== 0 || ctx.state.workspace === 'classic') return;
        const plan = planFor(index);
        if (!plan) return;
        event.preventDefault();
        endResize();
        event.currentTarget.focus();
        try { event.currentTarget.setPointerCapture(event.pointerId); } catch { return; }
        drag.current = { pointerId: event.pointerId, element: event.currentTarget, start: horizontal ? event.clientX : event.clientY,
            workspace: ctx.state.workspace, topology, plan };
    };

    const moveResize = (event: React.PointerEvent<HTMLDivElement>) => {
        const current = drag.current;
        if (!current || current.pointerId !== event.pointerId) return;
        if (current.workspace !== ctx.state.workspace || current.topology !== topology || (event.pointerType === 'mouse' && event.buttons === 0)) {
            endResize();
            return;
        }
        const delta = (horizontal ? event.clientX : event.clientY) - current.start;
        ctx.dispatch({ type: 'resize', workspace: current.workspace, splitId: node.id, sizes: dockResizeFromPixels(current.plan, delta) });
    };

    const stopResize = (event: React.PointerEvent<HTMLDivElement>) => {
        if (drag.current?.pointerId === event.pointerId) endResize();
    };

    const keyResize = (index: number) => (event: React.KeyboardEvent<HTMLDivElement>) => {
        if (event.ctrlKey || event.metaKey || event.altKey || ctx.state.workspace === 'classic') return;
        const delta = dockResizeKeyDelta(node.dir, event.key, event.shiftKey);
        if (delta === undefined) return;
        event.preventDefault();
        event.stopPropagation();
        endResize();
        const plan = planFor(index);
        if (plan) ctx.dispatch({ type: 'resize', workspace: ctx.state.workspace, splitId: node.id, sizes: dockResizeFromPixels(plan, delta) });
    };

    return (
        <div ref={ref} className={`ppx-split ppx-split--${node.dir}`} data-automation-id={`pp.split.${node.id}`}>
            {node.children.map((child, index) => {
                const fixed = child.kind === 'group' && child.fixedPx ? child.fixedPx : null;
                return (
                    <React.Fragment key={child.id}>
                        {index > 0 && (
                            <Divider
                                dir={node.dir}
                                enabled={canResizeAt(flexible, index - 1)}
                                value={dockDividerPercent(node, index - 1)}
                                onDragStart={startResize(index - 1)}
                                onDragMove={moveResize}
                                onDragEnd={stopResize}
                                onKey={keyResize(index - 1)}
                                automationId={`pp.divider.${node.id}.${index - 1}`}
                            />
                        )}
                        <div
                            className="ppx-split__cell"
                            style={fixed ? { flex: `0 0 ${fixed}px` } : { flex: `${Math.max(0.0001, node.sizes[index] ?? 1)} 1 0px` }}
                        >
                            <NodeView node={child} ctx={ctx} />
                        </div>
                    </React.Fragment>
                );
            })}
        </div>
    );
};

/** Panel menu (≡ next to the active tab): maximise, close, move to another group. */
const PanelMenu: React.FC<{ node: DockGroup; ctx: DockContext }> = ({ node, ctx }) => {
    const [open, setOpen] = useState(false);
    const [pos, setPos] = useState<{ left: number; top: number }>({ left: 0, top: 0 });
    const ref = useRef<HTMLDivElement>(null);
    useEffect(() => {
        if (!open) return;
        const close = (event: MouseEvent) => { if (!ref.current?.contains(event.target as Node)) setOpen(false); };
        const key = (event: KeyboardEvent) => { if (event.key === 'Escape') setOpen(false); };
        window.addEventListener('mousedown', close);
        window.addEventListener('keydown', key);
        return () => { window.removeEventListener('mousedown', close); window.removeEventListener('keydown', key); };
    }, [open]);
    const layout = ctx.state.workspace === 'classic' ? null : ctx.state.layouts[ctx.state.workspace];
    const targets = layout ? listGroups(layout).filter((group) => group.id !== node.id && !group.compact) : [];
    const canClose = Boolean(layout && canClosePanel(layout, node.active));
    const run = (fn: () => void) => () => { setOpen(false); fn(); };
    return (
        <div className="ppx-panelmenu" ref={ref}>
            <button
                type="button"
                className="ppx-panelmenu__btn"
                onClick={(event) => {
                    const rect = event.currentTarget.getBoundingClientRect();
                    setPos({ left: Math.min(rect.left, window.innerWidth - 230), top: rect.bottom + 4 });
                    setOpen((value) => !value);
                }}
                aria-haspopup="menu"
                aria-expanded={open}
                title={`Menü: ${PRO_PANELS[node.active].label}`}
                data-automation-id={`pp.panel.${node.active}.menu`}
            >
                <Menu size={12} />
            </button>
            {open && (
                <div className="ppx-menu__list ppx-panelmenu__list" role="menu" style={{ position: 'fixed', left: pos.left, top: pos.top, right: 'auto' }}>
                    <button type="button" role="menuitem" className="ppx-menu__item" onClick={run(() => ctx.dispatch({ type: 'toggleMaximize', groupId: node.id }))} data-automation-id={`pp.panel.${node.active}.menu.maximize`}>
                        <span className="ppx-menu__check" />{ctx.state.maximizedGroupId === node.id ? 'Wiederherstellen' : 'Bedienfeld maximieren'}
                    </button>
                    <button type="button" role="menuitem" className="ppx-menu__item" disabled={!canClose} title={!canClose ? 'Hãy mở một panel khác trước khi đóng panel cuối cùng' : undefined} onClick={run(() => ctx.dispatch({ type: 'closePanel', panel: node.active }))} data-automation-id={`pp.panel.${node.active}.menu.close`}>
                        <span className="ppx-menu__check" />Bedienfeld schließen
                    </button>
                    {targets.length > 0 && <div className="ppx-menu__sep" />}
                    {targets.map((group) => (
                        <button
                            key={group.id}
                            type="button"
                            role="menuitem"
                            className="ppx-menu__item"
                            onClick={run(() => ctx.dispatch({ type: 'moveTab', panel: node.active, toGroupId: group.id }))}
                            data-automation-id={`pp.panel.${node.active}.menu.move.${group.id}`}
                        >
                            <span className="ppx-menu__check" />Verschieben zu „{PRO_PANELS[group.active].label}“
                        </button>
                    ))}
                </div>
            )}
        </div>
    );
};

const GroupView: React.FC<{ node: DockGroup; ctx: DockContext }> = ({ node, ctx }) => {
    const { state, dispatch } = ctx;
    const [dropActive, setDropActive] = useState(false);
    const focused = state.focusedPanel !== null && node.tabs.includes(state.focusedPanel);
    const maximized = state.maximizedGroupId === node.id;
    const canClose = state.workspace !== 'classic' && canClosePanel(state.layouts[state.workspace], node.active);

    const acceptsDrop = (event: React.DragEvent) => !node.compact && Array.from(event.dataTransfer.types).includes(PANEL_DRAG_TYPE);
    const onDragOver = (event: React.DragEvent) => {
        if (!acceptsDrop(event)) return;
        event.preventDefault();
        event.dataTransfer.dropEffect = 'move';
        if (!dropActive) setDropActive(true);
    };
    const onDrop = (event: React.DragEvent) => {
        setDropActive(false);
        if (!acceptsDrop(event)) return;
        event.preventDefault();
        const panel = event.dataTransfer.getData(PANEL_DRAG_TYPE) as ProPanelId;
        if (panel) dispatch({ type: 'moveTab', panel, toGroupId: node.id });
    };

    return (
        <section
            className={`ppx-group ${focused ? 'ppx-group--focused' : ''} ${node.compact ? 'ppx-group--compact' : ''} ${dropActive ? 'ppx-group--drop' : ''}`}
            data-automation-id={`pp.group.${node.id}`}
            data-active-panel={node.active}
            onMouseDownCapture={() => dispatch({ type: 'focusPanel', panel: node.active })}
            onDragOver={onDragOver}
            onDragLeave={() => setDropActive(false)}
            onDrop={onDrop}
        >
            {!node.compact && (
                <header className="ppx-group__head">
                    <div className="ppx-tabs" role="tablist">
                        {node.tabs.map((panel) => (
                            <React.Fragment key={panel}>
                            <button
                                type="button"
                                role="tab"
                                aria-selected={node.active === panel}
                                className={`ppx-tab ${node.active === panel ? 'ppx-tab--active' : ''}`}
                                draggable
                                onDragStart={(event) => {
                                    event.dataTransfer.setData(PANEL_DRAG_TYPE, panel);
                                    event.dataTransfer.effectAllowed = 'move';
                                }}
                                onClick={() => {
                                    dispatch({ type: 'activateTab', groupId: node.id, panel });
                                    dispatch({ type: 'focusPanel', panel });
                                }}
                                onDoubleClick={() => dispatch({ type: 'toggleMaximize', groupId: node.id })}
                                title={`${PRO_PANELS[panel].hint} · ziehen zum Andocken, Doppelklick maximiert`}
                                data-automation-id={`pp.tab.${panel}`}
                            >
                                {PRO_PANELS[panel].label}
                            </button>
                            {node.active === panel && <PanelMenu node={node} ctx={ctx} />}
                            </React.Fragment>
                        ))}
                    </div>
                    <div className="ppx-group__tools">
                        {ctx.renderHeaderExtras?.(node.active)}
                        <button
                            type="button"
                            className="ppx-icon"
                            onClick={() => dispatch({ type: 'toggleMaximize', groupId: node.id })}
                            title={maximized ? 'Wiederherstellen (`)' : 'Maximieren (`)'}
                            data-automation-id={`pp.group.${node.id}.maximize`}
                        >
                            {maximized ? <Minimize2 size={12} /> : <Maximize2 size={12} />}
                        </button>
                        <button
                            type="button"
                            className="ppx-icon"
                            onClick={() => dispatch({ type: 'closePanel', panel: node.active })}
                            disabled={!canClose}
                            title={canClose ? `${PRO_PANELS[node.active].label} schließen (über „Fenster“ wieder öffnen)` : 'Hãy mở một panel khác trước khi đóng panel cuối cùng'}
                            data-automation-id={`pp.panel.${node.active}.close`}
                        >
                            <X size={12} />
                        </button>
                    </div>
                </header>
            )}
            <div className="ppx-group__body" data-automation-id={`pp.panel.${node.active}`}>
                {ctx.renderPanel(node.active)}
            </div>
        </section>
    );
};

const NodeView: React.FC<{ node: DockNode; ctx: DockContext }> = ({ node, ctx }) => (
    node.kind === 'split' ? <SplitView node={node} ctx={ctx} /> : <GroupView node={node} ctx={ctx} />
);

const ProDock: React.FC<DockContext & { layout: DockNode }> = ({ layout, ...ctx }) => {
    const maximized = ctx.state.maximizedGroupId ? findGroup(layout, ctx.state.maximizedGroupId) : null;
    return (
        <div className="ppx-dock" data-automation-id="pp.dock">
            {maximized ? <GroupView node={maximized} ctx={ctx} /> : <NodeView node={layout} ctx={ctx} />}
        </div>
    );
};

export default ProDock;
