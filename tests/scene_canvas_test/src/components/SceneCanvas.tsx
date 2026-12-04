import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  Crosshair,
  Layers,
  Minus,
  MousePointerClick,
  Plus,
  RotateCcw,
} from 'lucide-react';
import {
  CadElement,
  CadFrame,
  CadNode,
  CadPolygon,
  CadSupport,
  SupportRestraint,
} from '../types/cad';

interface SceneCanvasProps {
  elements: CadElement[];
  selectedIds: number[];
  multiSelectMode: boolean;
  onToggleMultiSelect: () => void;
  onSelectElement: (id: number, additive: boolean) => void;
  onClearSelection: () => void;
  focusedElementId: number | null;
  onFocusHandled: () => void;
  onRefreshGeometry: () => void;
}

const SCALE = 46; // pixels per meter
const ORIGIN_X = 110;
const ORIGIN_Y = 395;

function toSvgX(xMeters: number): number {
  return ORIGIN_X + xMeters * SCALE;
}

function toSvgY(yMeters: number): number {
  return ORIGIN_Y - yMeters * SCALE;
}

export const SceneCanvas: React.FC<SceneCanvasProps> = ({
  elements,
  selectedIds,
  multiSelectMode,
  onToggleMultiSelect,
  onSelectElement,
  onClearSelection,
  focusedElementId,
  onFocusHandled,
  onRefreshGeometry,
}) => {
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const [isDragging, setIsDragging] = useState(false);
  const dragStartRef = useRef<{ x: number; y: number; panX: number; panY: number } | null>(null);
  const movedRef = useRef(false);

  const nodeMap = useMemo(() => {
    const map = new Map<number, CadNode>();
    for (const el of elements) {
      if (el.type === 'Node') {
        map.set(el.unique_id, el);
      }
    }
    return map;
  }, [elements]);

  const polygons = useMemo(
    () => elements.filter((e): e is CadPolygon => e.type === 'Polygon' && e.visible),
    [elements]
  );
  const frames = useMemo(
    () => elements.filter((e): e is CadFrame => e.type === 'Frame' && e.visible),
    [elements]
  );
  const nodes = useMemo(
    () => elements.filter((e): e is CadNode => e.type === 'Node' && e.visible),
    [elements]
  );
  const supports = useMemo(
    () => elements.filter((e): e is CadSupport => e.type === 'Support' && e.visible),
    [elements]
  );

  useEffect(() => {
    if (focusedElementId === null) return;
    const target = elements.find((e) => e.unique_id === focusedElementId);
    if (!target) {
      onFocusHandled();
      return;
    }

    let cx = 6;
    let cy = 3.4;

    if (target.type === 'Node') {
      cx = target.x;
      cy = target.y;
    } else if (target.type === 'Frame') {
      const n1 = nodeMap.get(target.startNodeId);
      const n2 = nodeMap.get(target.endNodeId);
      if (n1 && n2) {
        cx = (n1.x + n2.x) / 2;
        cy = (n1.y + n2.y) / 2;
      }
    } else if (target.type === 'Polygon') {
      const pts = target.nodeIds.map((id) => nodeMap.get(id)).filter((n): n is CadNode => !!n);
      if (pts.length > 0) {
        cx = pts.reduce((acc, n) => acc + n.x, 0) / pts.length;
        cy = pts.reduce((acc, n) => acc + n.y, 0) / pts.length;
      }
    } else if (target.type === 'Support') {
      const n = nodeMap.get(target.nodeId);
      if (n) {
        cx = n.x;
        cy = n.y;
      }
    }

    const svgCenterX = 385;
    const svgCenterY = 235;
    const targetSvgX = toSvgX(cx);
    const targetSvgY = toSvgY(cy);
    setZoom(1.22);
    setPan({
      x: (svgCenterX - targetSvgX) * 0.85,
      y: (svgCenterY - targetSvgY) * 0.85,
    });
    onFocusHandled();
  }, [focusedElementId, elements, nodeMap, onFocusHandled]);

  const handlePointerDown = (e: React.PointerEvent<SVGSVGElement>) => {
    if ((e.target as HTMLElement).closest('[data-cad-element="true"]')) {
      return;
    }
    movedRef.current = false;
    setIsDragging(true);
    dragStartRef.current = {
      x: e.clientX,
      y: e.clientY,
      panX: pan.x,
      panY: pan.y,
    };
  };

  const handlePointerMove = (e: React.PointerEvent<SVGSVGElement>) => {
    if (!isDragging || !dragStartRef.current) return;
    const dx = e.clientX - dragStartRef.current.x;
    const dy = e.clientY - dragStartRef.current.y;
    if (Math.abs(dx) > 4 || Math.abs(dy) > 4) {
      movedRef.current = true;
    }
    setPan({
      x: dragStartRef.current.panX + dx,
      y: dragStartRef.current.panY + dy,
    });
  };

  const handlePointerUp = () => {
    if (isDragging && !movedRef.current) {
      onClearSelection();
    }
    setIsDragging(false);
    dragStartRef.current = null;
  };

  const resetView = () => {
    setZoom(1);
    setPan({ x: 0, y: 0 });
  };

  return (
    <div className="relative flex h-full w-full flex-col overflow-hidden bg-[#F1F5F9] dark:bg-[#0B1017]">
      {/* Canvas Top Floating Controls (Material 3 Tonal Surface) */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200/80 bg-white/90 px-4 py-2.5 backdrop-blur-md dark:border-slate-800/80 dark:bg-[#131A24]/90">
        <div className="flex items-center gap-3 text-xs text-slate-600 dark:text-slate-300">
          <span className="font-medium text-slate-900 dark:text-slate-100">
            Yapısal Çerçeve Görünümü
          </span>
          <span aria-hidden="true" className="text-slate-300 dark:text-slate-700">
            ·
          </span>
          <span className="tabular-nums text-slate-500 dark:text-slate-400">
            {elements.length} eleman
          </span>
          {selectedIds.length > 0 && (
            <>
              <span aria-hidden="true" className="text-slate-300 dark:text-slate-700">
                ·
              </span>
              <span className="font-medium tabular-nums text-[#0F52BA] dark:text-[#60A5FA]">
                {selectedIds.length} seçili
              </span>
            </>
          )}
        </div>

        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={onToggleMultiSelect}
            className={`inline-flex min-h-[40px] items-center gap-1.5 rounded-xl px-3 py-1.5 text-xs font-medium transition-colors whitespace-nowrap shrink-0 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#0F52BA] ${
              multiSelectMode
                ? 'bg-[#0F52BA] text-white dark:bg-[#2563EB]'
                : 'bg-slate-100 text-slate-700 hover:bg-slate-200 dark:bg-slate-800 dark:text-slate-200 dark:hover:bg-slate-700'
            }`}
            title="Dokunarak çoklu seçim ekle/çıkar"
          >
            <MousePointerClick className="h-3.5 w-3.5" />
            <span>Çoklu Seçim</span>
          </button>

          <button
            type="button"
            onClick={onRefreshGeometry}
            className="inline-flex min-h-[40px] items-center gap-1.5 rounded-xl bg-slate-100 px-3 py-1.5 text-xs font-medium text-slate-700 transition-colors hover:bg-slate-200 whitespace-nowrap shrink-0 dark:bg-slate-800 dark:text-slate-200 dark:hover:bg-slate-700 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#0F52BA]"
            title="Geometriyi Yenile (RefreshGeometry)"
          >
            <RotateCcw className="h-3.5 w-3.5" />
            <span className="hidden sm:inline">Yenile</span>
          </button>
        </div>
      </div>

      {/* Interactive SVG CAD Viewport */}
      <div className="relative flex-1 overflow-hidden touch-none">
        <svg
          viewBox="0 0 770 470"
          className={`h-full w-full select-none ${isDragging ? 'cursor-grabbing' : 'cursor-grab'}`}
          onPointerDown={handlePointerDown}
          onPointerMove={handlePointerMove}
          onPointerUp={handlePointerUp}
          onPointerLeave={handlePointerUp}
        >
          <defs>
            <pattern id="cad-grid-minor" width="23" height="23" patternUnits="userSpaceOnUse">
              <path
                d="M 23 0 L 0 0 0 23"
                fill="none"
                stroke="currentColor"
                strokeWidth="0.6"
                className="text-slate-300/60 dark:text-slate-800/70"
              />
            </pattern>
            <pattern id="cad-grid-major" width="92" height="92" patternUnits="userSpaceOnUse">
              <rect width="92" height="92" fill="url(#cad-grid-minor)" />
              <path
                d="M 92 0 L 0 0 0 92"
                fill="none"
                stroke="currentColor"
                strokeWidth="1"
                className="text-slate-300 dark:text-slate-700/80"
              />
            </pattern>
          </defs>

          <rect width="770" height="470" fill="url(#cad-grid-major)" />

          <g
            transform={`translate(${pan.x}, ${pan.y}) translate(385, 235) scale(${zoom}) translate(-385, -235)`}
          >
            {/* Axis Reference Lines */}
            {[
              { x: 0, label: 'A' },
              { x: 6, label: 'B' },
              { x: 12, label: 'C' },
            ].map((axis) => {
              const sx = toSvgX(axis.x);
              return (
                <g key={axis.label}>
                  <line
                    x1={sx}
                    y1={42}
                    x2={sx}
                    y2={425}
                    stroke="currentColor"
                    strokeDasharray="4 4"
                    strokeWidth="1"
                    className="text-slate-400/70 dark:text-slate-600/70"
                  />
                  <circle
                    cx={sx}
                    cy={28}
                    r={12}
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="1.25"
                    className="text-slate-400 dark:text-slate-600"
                  />
                  <text
                    x={sx}
                    y={32}
                    textAnchor="middle"
                    className="fill-slate-600 text-[11px] font-semibold dark:fill-slate-400"
                  >
                    {axis.label}
                  </text>
                </g>
              );
            })}

            {/* Elevation Markers */}
            {[
              { y: 0, label: '+0.00 m' },
              { y: 3.6, label: '+3.60 m' },
              { y: 6.8, label: '+6.80 m' },
            ].map((lvl) => {
              const sy = toSvgY(lvl.y);
              return (
                <g key={lvl.label}>
                  <line
                    x1={60}
                    y1={sy}
                    x2={700}
                    y2={sy}
                    stroke="currentColor"
                    strokeDasharray="3 5"
                    strokeWidth="1"
                    className="text-slate-300 dark:text-slate-700/70"
                  />
                  <text
                    x={16}
                    y={sy + 4}
                    className="fill-slate-500 font-mono text-[10px] tabular-nums dark:fill-slate-400"
                  >
                    {lvl.label}
                  </text>
                </g>
              );
            })}

            {/* Polygons */}
            {polygons.map((poly) => {
              const pts = poly.nodeIds
                .map((id) => nodeMap.get(id))
                .filter((n): n is CadNode => !!n);
              if (pts.length < 3) return null;
              const pointsAttr = pts.map((n) => `${toSvgX(n.x)},${toSvgY(n.y)}`).join(' ');
              const cx = pts.reduce((a, n) => a + toSvgX(n.x), 0) / pts.length;
              const cy = pts.reduce((a, n) => a + toSvgY(n.y), 0) / pts.length;
              const isSelected = selectedIds.includes(poly.unique_id);

              return (
                <g
                  key={poly.unique_id}
                  data-cad-element="true"
                  className="cursor-pointer"
                  onClick={(e) => {
                    e.stopPropagation();
                    onSelectElement(poly.unique_id, multiSelectMode || e.ctrlKey || e.metaKey);
                  }}
                >
                  <polygon
                    points={pointsAttr}
                    fill={poly.color}
                    fillOpacity={isSelected ? 0.34 : 0.16}
                    stroke={isSelected ? '#0F52BA' : poly.color}
                    strokeWidth={isSelected ? 2.5 : 1.25}
                  />
                  <text
                    x={cx}
                    y={cy}
                    textAnchor="middle"
                    className="pointer-events-none fill-slate-700 font-mono text-[10px] font-medium dark:fill-slate-200"
                  >
                    {poly.label.split(' ')[0]} · {poly.polygonType}
                  </text>
                </g>
              );
            })}

            {/* Frames */}
            {frames.map((frame) => {
              const n1 = nodeMap.get(frame.startNodeId);
              const n2 = nodeMap.get(frame.endNodeId);
              if (!n1 || !n2) return null;
              const x1 = toSvgX(n1.x);
              const y1 = toSvgY(n1.y);
              const x2 = toSvgX(n2.x);
              const y2 = toSvgY(n2.y);
              const mx = (x1 + x2) / 2;
              const my = (y1 + y2) / 2;
              const isSelected = selectedIds.includes(frame.unique_id);
              const dx = x2 - x1;
              const dy = y2 - y1;
              const len = Math.hypot(dx, dy) || 1;
              const ux = dx / len;
              const uy = dy / len;

              return (
                <g
                  key={frame.unique_id}
                  data-cad-element="true"
                  className="cursor-pointer"
                  onClick={(e) => {
                    e.stopPropagation();
                    onSelectElement(frame.unique_id, multiSelectMode || e.ctrlKey || e.metaKey);
                  }}
                >
                  {/* Generous invisible hit area for touch ergonomics */}
                  <line
                    x1={x1}
                    y1={y1}
                    x2={x2}
                    y2={y2}
                    stroke="transparent"
                    strokeWidth={22}
                  />

                  {/* Distributed Load Diagram if present */}
                  {frame.distributedLoadKnM > 0 && Math.abs(dy) < 4 && (
                    <g className="pointer-events-none text-amber-600 dark:text-amber-400">
                      <line
                        x1={x1 + 12}
                        y1={y1 - 16}
                        x2={x2 - 12}
                        y2={y2 - 16}
                        stroke="currentColor"
                        strokeWidth="1.2"
                      />
                      {[0.15, 0.38, 0.62, 0.85].map((t) => {
                        const ax = x1 + (x2 - x1) * t;
                        const ay = y1 + (y2 - y1) * t;
                        return (
                          <line
                            key={t}
                            x1={ax}
                            y1={ay - 16}
                            x2={ax}
                            y2={ay - 4}
                            stroke="currentColor"
                            strokeWidth="1.2"
                          />
                        );
                      })}
                      <text
                        x={mx}
                        y={my - 20}
                        textAnchor="middle"
                        className="fill-amber-700 font-mono text-[9px] tabular-nums dark:fill-amber-300"
                      >
                        {frame.distributedLoadKnM.toFixed(1)} kN/m
                      </text>
                    </g>
                  )}

                  {/* Selection halo */}
                  {isSelected && (
                    <line
                      x1={x1}
                      y1={y1}
                      x2={x2}
                      y2={y2}
                      stroke="#0F52BA"
                      strokeOpacity={0.28}
                      strokeWidth={12}
                      strokeLinecap="round"
                    />
                  )}

                  <line
                    x1={x1}
                    y1={y1}
                    x2={x2}
                    y2={y2}
                    stroke={frame.color}
                    strokeWidth={frame.role === 'Çapraz' ? 3 : 5}
                    strokeDasharray={frame.role === 'Çapraz' ? '6 3' : undefined}
                    strokeLinecap="round"
                  />

                  {/* End releases */}
                  {frame.releaseStart && (
                    <circle
                      cx={x1 + ux * 13}
                      cy={y1 + uy * 13}
                      r={3.5}
                      className="fill-white stroke-slate-700 dark:fill-slate-900 dark:stroke-slate-300"
                      strokeWidth={1.5}
                    />
                  )}
                  {frame.releaseEnd && (
                    <circle
                      cx={x2 - ux * 13}
                      cy={y2 - uy * 13}
                      r={3.5}
                      className="fill-white stroke-slate-700 dark:fill-slate-900 dark:stroke-slate-300"
                      strokeWidth={1.5}
                    />
                  )}

                  <rect
                    x={mx - 20}
                    y={my - 9}
                    width={40}
                    height={16}
                    rx={4}
                    className={
                      isSelected
                        ? 'fill-[#0F52BA] dark:fill-[#2563EB]'
                        : 'fill-white/95 stroke-slate-200 dark:fill-slate-900/95 dark:stroke-slate-700'
                    }
                    strokeWidth={isSelected ? 0 : 1}
                  />
                  <text
                    x={mx}
                    y={my + 2}
                    textAnchor="middle"
                    className={`pointer-events-none font-mono text-[9.5px] font-medium ${
                      isSelected ? 'fill-white' : 'fill-slate-700 dark:fill-slate-200'
                    }`}
                  >
                    {frame.label.split(' ')[0]}
                  </text>
                </g>
              );
            })}

            {/* Supports */}
            {supports.map((sup) => {
              const node = nodeMap.get(sup.nodeId);
              if (!node) return null;
              const sx = toSvgX(node.x);
              const sy = toSvgY(node.y);
              const isSelected = selectedIds.includes(sup.unique_id);
              const isFixed = sup.restraint === SupportRestraint.FIXED;

              return (
                <g
                  key={sup.unique_id}
                  data-cad-element="true"
                  className="cursor-pointer"
                  onClick={(e) => {
                    e.stopPropagation();
                    onSelectElement(sup.unique_id, multiSelectMode || e.ctrlKey || e.metaKey);
                  }}
                >
                  <circle cx={sx} cy={sy + 14} r={20} fill="transparent" />
                  {isFixed ? (
                    <rect
                      x={sx - 13}
                      y={sy + 6}
                      width={26}
                      height={10}
                      rx={2}
                      fill={sup.color}
                      fillOpacity={0.22}
                      stroke={isSelected ? '#0F52BA' : sup.color}
                      strokeWidth={isSelected ? 2.5 : 1.75}
                    />
                  ) : (
                    <polygon
                      points={`${sx},${sy + 6} ${sx - 11},${sy + 21} ${sx + 11},${sy + 21}`}
                      fill={sup.color}
                      fillOpacity={0.22}
                      stroke={isSelected ? '#0F52BA' : sup.color}
                      strokeWidth={isSelected ? 2.5 : 1.75}
                    />
                  )}
                </g>
              );
            })}

            {/* Nodes */}
            {nodes.map((node) => {
              const sx = toSvgX(node.x);
              const sy = toSvgY(node.y);
              const isSelected = selectedIds.includes(node.unique_id);

              return (
                <g
                  key={node.unique_id}
                  data-cad-element="true"
                  className="cursor-pointer"
                  onClick={(e) => {
                    e.stopPropagation();
                    onSelectElement(node.unique_id, multiSelectMode || e.ctrlKey || e.metaKey);
                  }}
                >
                  <circle cx={sx} cy={sy} r={18} fill="transparent" />
                  {isSelected && (
                    <circle
                      cx={sx}
                      cy={sy}
                      r={13}
                      fill="none"
                      stroke="#0F52BA"
                      strokeWidth={2}
                      strokeDasharray="3 2"
                    />
                  )}
                  <circle
                    cx={sx}
                    cy={sy}
                    r={6.5}
                    fill={isSelected ? '#0F52BA' : node.color}
                    stroke="#ffffff"
                    strokeWidth={2}
                  />
                  <text
                    x={sx + 10}
                    y={sy - 9}
                    className={`pointer-events-none font-mono text-[10px] font-semibold ${
                      isSelected
                        ? 'fill-[#0F52BA] dark:fill-[#60A5FA]'
                        : 'fill-slate-700 dark:fill-slate-300'
                    }`}
                  >
                    {node.label}
                  </text>
                </g>
              );
            })}
          </g>
        </svg>

        {/* Bottom-right Material 3 Floating Zoom Controls */}
        <div className="absolute right-3 bottom-3 flex flex-col gap-1.5 rounded-2xl border border-slate-200/90 bg-white/95 p-1.5 shadow-sm backdrop-blur-md dark:border-slate-800 dark:bg-[#161E2B]/95">
          <button
            type="button"
            onClick={() => setZoom((z) => Math.min(2.2, Number((z + 0.15).toFixed(2))))}
            aria-label="Yakınlaştır"
            className="flex h-10 w-10 items-center justify-center rounded-xl text-slate-700 transition-colors hover:bg-slate-100 dark:text-slate-200 dark:hover:bg-slate-800"
          >
            <Plus className="h-4 w-4" />
          </button>
          <button
            type="button"
            onClick={resetView}
            aria-label="Görünümü sıfırla"
            className="flex h-10 w-10 items-center justify-center rounded-xl font-mono text-[11px] font-medium tabular-nums text-slate-600 transition-colors hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800"
          >
            {Math.round(zoom * 100)}%
          </button>
          <button
            type="button"
            onClick={() => setZoom((z) => Math.max(0.65, Number((z - 0.15).toFixed(2))))}
            aria-label="Uzaklaştır"
            className="flex h-10 w-10 items-center justify-center rounded-xl text-slate-700 transition-colors hover:bg-slate-100 dark:text-slate-200 dark:hover:bg-slate-800"
          >
            <Minus className="h-4 w-4" />
          </button>
        </div>

        {/* Bottom-left Quick Hint */}
        <div className="pointer-events-none absolute bottom-3 left-3 hidden items-center gap-2 rounded-xl bg-white/85 px-3 py-1.5 text-[11px] text-slate-600 backdrop-blur-sm sm:flex dark:bg-[#161E2B]/85 dark:text-slate-300">
          <Crosshair className="h-3.5 w-3.5 text-[#0F52BA] dark:text-[#60A5FA]" />
          <span>Seçmek için elemana dokun · Sürükleyerek kaydır</span>
        </div>
      </div>

      {/* Quick Selection Presets Strip for Testing Multi-Type Selection */}
      <div className="flex items-center gap-2 overflow-x-auto border-t border-slate-200/80 bg-white/90 px-4 py-2 dark:border-slate-800/80 dark:bg-[#131A24]/90">
        <span className="flex items-center gap-1.5 text-[11px] font-medium text-slate-500 whitespace-nowrap shrink-0 dark:text-slate-400">
          <Layers className="h-3.5 w-3.5" />
          Hızlı Seçim:
        </span>
        <button
          type="button"
          onClick={() => onSelectElement(207, false)}
          className="min-h-[36px] rounded-lg bg-slate-100 px-2.5 py-1 text-xs font-medium text-slate-700 transition-colors hover:bg-slate-200 whitespace-nowrap shrink-0 dark:bg-slate-800 dark:text-slate-200 dark:hover:bg-slate-700"
        >
          Tek Kiriş (f207)
        </button>
        <button
          type="button"
          onClick={() => {
            onClearSelection();
            [201, 202, 203].forEach((id) => onSelectElement(id, true));
          }}
          className="min-h-[36px] rounded-lg bg-slate-100 px-2.5 py-1 text-xs font-medium text-slate-700 transition-colors hover:bg-slate-200 whitespace-nowrap shrink-0 dark:bg-slate-800 dark:text-slate-200 dark:hover:bg-slate-700"
        >
          3 Kolon (Aynı Tip)
        </button>
        <button
          type="button"
          onClick={() => {
            onClearSelection();
            [104, 105, 207, 208].forEach((id) => onSelectElement(id, true));
          }}
          className="min-h-[36px] rounded-lg bg-slate-100 px-2.5 py-1 text-xs font-medium text-slate-700 transition-colors hover:bg-slate-200 whitespace-nowrap shrink-0 dark:bg-slate-800 dark:text-slate-200 dark:hover:bg-slate-700"
        >
          Karışık Tip (Node + Frame)
        </button>
        {selectedIds.length > 0 && (
          <button
            type="button"
            onClick={onClearSelection}
            className="ml-auto min-h-[36px] rounded-lg px-2.5 py-1 text-xs font-medium text-slate-500 transition-colors hover:bg-slate-100 hover:text-slate-900 whitespace-nowrap shrink-0 dark:text-slate-400 dark:hover:bg-slate-800 dark:hover:text-slate-100"
          >
            Seçimi Temizle
          </button>
        )}
      </div>
    </div>
  );
};
