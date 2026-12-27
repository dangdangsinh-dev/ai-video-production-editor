/**
 * Renders a ProLayoutState dock tree: resizable splits and tabbed panel
 * groups. Tabs can be dragged onto another group's tab strip to re-dock them,
 * double-clicked (or `) to maximise, and closed / reopened via the window menu.
 */
import React, { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { Maximize2, Menu, Minimize2, Minus, X } from 'lucide-react';
import {
    canResizeAt,
    canClosePanel,
    canToggleHiddenGroup,
    listGroups,
    PRO_PANELS,
    createDockResizePlan,
    dockResizeFromPixels,
    dockResizeKeyDelta,
    dockDividerPercent,
    dockVisibleChildIndexes,
    visibleDockGroupIds,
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

import { nextWorkspaceMenuIndex, placePanelMenu, type PanelMenuPlacement } from './workspaceBarControls';

const PANEL_DRAG_TYPE = 'application/x-pp-panel';
const DIVIDER_PX = 4;

type DockContext = {
    state: ProLayoutState;
    dispatch: (action: ProLayoutAction) => void;
    renderPanel: (panel: ProPanelId) => React.ReactNode;
    focusGroupIds?: string[] | null;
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
    const focusIds = ctx.focusGroupIds ?? null;
    const visibleIndexes = dockVisibleChildIndexes(node, focusIds);
    const focusActive = Boolean(focusIds?.length);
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
    useEffect(() => endResize, [ctx.state.workspace, ctx.state.maximizedGroupId, ctx.state.editFocus, JSON.stringify(ctx.state.hiddenGroupIds ?? []), topology, endResize]);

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
                        {index > 0 && !focusActive && (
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
                            hidden={!visibleIndexes.includes(index)}
                            style={focusActive && visibleIndexes.length === 1 && visibleIndexes[0] === index ? { flex: '1 1 0px' } : fixed ? { flex: `0 0 ${fixed}px` } : { flex: `${Math.max(0.0001, node.sizes[index] ?? 1)} 1 0px` }}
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
    const [pos, setPos] = useState<PanelMenuPlacement | null>(null);
    const trigger = useRef<HTMLButtonElement>(null);
    const menu = useRef<HTMLDivElement>(null);
    const layout = ctx.state.workspace === 'classic' ? null : ctx.state.layouts[ctx.state.workspace];
    const targets = layout ? listGroups(layout).filter((group) => group.id !== node.id && !group.compact) : [];
    const canClose = Boolean(layout && canClosePanel(layout, node.active));
    const dismiss = useCallback((returnFocus = false) => {
        setOpen(false);
        if (returnFocus) trigger.current?.focus({ preventScroll: true });
    }, []);

    const groupVisible = !ctx.focusGroupIds || ctx.focusGroupIds.includes(node.id);
    useEffect(() => { dismiss(); }, [ctx.state.workspace, ctx.state.editFocus, node.active, groupVisible, dismiss]);
    useEffect(() => {
        if (ctx.state.maximizedGroupId && ctx.state.maximizedGroupId !== node.id) dismiss();
    }, [ctx.state.maximizedGroupId, node.id, dismiss]);

    useLayoutEffect(() => {
        if (!open) return;
        const update = () => {
            if (!trigger.current || !menu.current) return;
            const rect = trigger.current.getBoundingClientRect();
            const placed = placePanelMenu(rect, menu.current.scrollHeight + 2, window.innerWidth, window.innerHeight);
            setPos(placed);
        };
        update();
        const onScroll = (event: Event) => {
            if (event.target instanceof Node && menu.current?.contains(event.target)) return;
            update();
        };
        window.addEventListener('resize', update);
        window.addEventListener('scroll', onScroll, true);
        return () => { window.removeEventListener('resize', update); window.removeEventListener('scroll', onScroll, true); };
    }, [open, targets.length]);

    useEffect(() => {
        if (!open) return;
        menu.current?.querySelector<HTMLButtonElement>('button:not(:disabled)')?.focus({ preventScroll: true });
        const outside = (event: PointerEvent) => {
            const target = event.target as Node;
            if (!trigger.current?.contains(target) && !menu.current?.contains(target)) dismiss();
        };
        const key = (event: KeyboardEvent) => { if (event.key === 'Escape') dismiss(true); };
        const blur = () => dismiss();
        window.addEventListener('pointerdown', outside);
        window.addEventListener('keydown', key);
        window.addEventListener('blur', blur);
        return () => { window.removeEventListener('pointerdown', outside); window.removeEventListener('keydown', key); window.removeEventListener('blur', blur); };
    }, [open, dismiss]);

    const run = (fn: () => void) => () => { dismiss(true); fn(); };
    return (
        <div className="ppx-panelmenu" onBlur={(event) => {
            const next = event.relatedTarget as Node | null;
            if (!trigger.current?.contains(next) && !menu.current?.contains(next)) dismiss();
        }}>
            <button
                ref={trigger}
                type="button"
                className="ppx-panelmenu__btn"
                onClick={() => {
                    if (open) dismiss(true);
                    else { setPos(null); setOpen(true); }
                }}
                aria-haspopup="menu"
                aria-expanded={open}
                title={`Menü: ${PRO_PANELS[node.active].label}`}
                data-automation-id={`pp.panel.${node.active}.menu`}
            >
                <Menu size={12} />
            </button>
            {open && createPortal(
                <div ref={menu} className="ppx-menu__list ppx-panelmenu__list" role="menu" aria-label="Thao tác panel"
                    style={{ position: 'fixed', left: pos?.left ?? 8, top: pos?.top ?? 8, width: pos?.width ?? 'min(252px, calc(100vw - 16px))',
                        maxHeight: pos?.maxHeight ?? 'none', right: 'auto', visibility: pos ? 'visible' : 'hidden' }}
                    onKeyDown={(event) => {
                        if (event.key === 'Escape') { event.preventDefault(); event.stopPropagation(); dismiss(true); return; }
                        if (event.key === 'Tab') { dismiss(true); return; }
                        const items = Array.from(event.currentTarget.querySelectorAll<HTMLButtonElement>('button:not(:disabled)'));
                        const next = nextWorkspaceMenuIndex(items.indexOf(document.activeElement as HTMLButtonElement), items.length, event.key);
                        if (next !== undefined) { event.preventDefault(); event.stopPropagation(); items[next]?.focus(); }
                    }}>
                    <button type="button" role="menuitem" tabIndex={-1} className="ppx-menu__item" onClick={run(() => ctx.dispatch({ type: 'toggleMaximize', groupId: node.id }))} data-automation-id={`pp.panel.${node.active}.menu.maximize`}>
                        <span className="ppx-menu__check" />{ctx.state.maximizedGroupId === node.id ? 'Wiederherstellen' : 'Bedienfeld maximieren'}
                    </button>
                    <button type="button" role="menuitem" tabIndex={-1} className="ppx-menu__item" disabled={!canClose} title={!canClose ? 'Hãy mở một panel khác trước khi đóng panel cuối cùng' : undefined} onClick={run(() => ctx.dispatch({ type: 'closePanel', panel: node.active }))} data-automation-id={`pp.panel.${node.active}.menu.close`}>
                        <span className="ppx-menu__check" />Bedienfeld schließen
                    </button>
                    {targets.length > 0 && <div className="ppx-menu__sep" />}
                    {targets.map((group) => (
                        <button
                            key={group.id}
                            type="button"
                            role="menuitem"
                            tabIndex={-1}
                            className="ppx-menu__item"
                            onClick={run(() => ctx.dispatch({ type: 'moveTab', panel: node.active, toGroupId: group.id }))}
                            data-automation-id={`pp.panel.${node.active}.menu.move.${group.id}`}
                        >
                            <span className="ppx-menu__check" />Verschieben zu „{PRO_PANELS[group.active].label}“
                        </button>
                    ))}
                </div>, document.body
            )}
        </div>
    );
};

const GroupView: React.FC<{ node: DockGroup; ctx: DockContext }> = ({ node, ctx }) => {
    const { state, dispatch } = ctx;
    const [dropActive, setDropActive] = useState(false);
    const focused = state.focusedPanel !== null && node.tabs.includes(state.focusedPanel);
    const maximized = state.maximizedGroupId === node.id;
    const canHideGroup = canToggleHiddenGroup(state, node.id);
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
                        <button type="button" className="ppx-icon" disabled={!canHideGroup}
                            aria-label="Thu gọn nhóm panel" title={canHideGroup ? 'Thu gọn cả nhóm (mở lại từ Mở/ẩn panel)' : 'Không thể thu gọn nhóm này trong bố cục hiện tại'}
                            data-automation-id={`pp.group.${node.id}.hide`}
                            onClick={(event) => {
                                dispatch({ type: 'toggleGroupHidden', groupId: node.id });
                                if (event.detail === 0) requestAnimationFrame(() =>
                                    document.querySelector<HTMLButtonElement>('[data-automation-id="pp.focus.restore"]')?.focus());
                            }}>
                            <Minus size={12} />
                        </button>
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
    return (
        <div className="ppx-dock" data-automation-id="pp.dock">
            <NodeView node={layout} ctx={{ ...ctx, focusGroupIds: visibleDockGroupIds(layout, ctx.state) }} />
        </div>
    );
};

export default ProDock;
