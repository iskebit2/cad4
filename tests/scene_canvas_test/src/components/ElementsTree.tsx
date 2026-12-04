import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  Check,
  ChevronDown,
  ChevronRight,
  Copy,
  Crosshair,
  HelpCircle,
  MoreVertical,
  Search,
  X,
} from 'lucide-react';
import { CadElement, ElementType } from '../types/cad';
import {
  _element_label,
  _matches,
  _parse_filter,
  _scene_groups,
  _unique_id,
} from '../utils/filterParser';

interface ElementsTreeProps {
  elements: CadElement[];
  selectedIds: number[];
  filterText: string;
  onFilterChange: (val: string) => void;
  onSelectOnly: (el: CadElement) => void;
  onFocusInScene: (el: CadElement) => void;
  onCopyId: (id: number) => void;
  scrollToId: number | null;
  onScrollHandled: () => void;
}

export const ElementsTree: React.FC<ElementsTreeProps> = ({
  elements,
  selectedIds,
  filterText,
  onFilterChange,
  onSelectOnly,
  onFocusInScene,
  onCopyId,
  scrollToId,
  onScrollHandled,
}) => {
  const [openGroups, setOpenGroups] = useState<Record<ElementType, boolean>>({
    Node: true,
    Frame: true,
    Polygon: true,
    Support: true,
  });
  const [showFilterHelp, setShowFilterHelp] = useState(false);
  const [menuElement, setMenuElement] = useState<CadElement | null>(null);
  const itemRefs = useRef<Map<number, HTMLDivElement>>(new Map());

  const parsed = useMemo(() => _parse_filter(filterText), [filterText]);
  const groups = useMemo(() => _scene_groups(elements), [elements]);
  const forceOpen = filterText.trim().length > 0;

  useEffect(() => {
    if (scrollToId === null) return;
    const targetEl = elements.find((e) => e.unique_id === scrollToId);
    if (targetEl) {
      setOpenGroups((prev) => ({ ...prev, [targetEl.type]: true }));
    }
    const domNode = itemRefs.current.get(scrollToId);
    if (domNode) {
      domNode.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
    }
    onScrollHandled();
  }, [scrollToId, elements, onScrollHandled]);

  const handleKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Enter') {
      for (const [typeName, groupItems] of groups) {
        if (parsed.typeHint && typeName.toLowerCase() !== parsed.typeHint) continue;
        const match = groupItems.find((el) =>
          _matches(el, typeName, parsed.textHint, parsed.idHint)
        );
        if (match) {
          onSelectOnly(match);
          return;
        }
      }
    }
  };

  const toggleGroup = (typeName: ElementType) => {
    setOpenGroups((prev) => ({ ...prev, [typeName]: !prev[typeName] }));
  };

  if (elements.length === 0) {
    return (
      <div className="flex h-full items-center justify-center p-6 text-sm text-slate-500 dark:text-slate-400">
        Sahne verisi bulunamadı (scene yok)
      </div>
    );
  }

  return (
    <div className="relative flex h-full flex-col bg-white dark:bg-[#131A24]">
      {/* Search Bar & Syntax Helper */}
      <div className="border-b border-slate-200/80 p-3 dark:border-slate-800/80">
        <div className="flex items-center gap-2">
          <div className="relative flex-1">
            <Search className="pointer-events-none absolute top-1/2 left-3.5 h-4 w-4 -translate-y-1/2 text-slate-400" />
            <input
              type="text"
              value={filterText}
              onChange={(e) => onFilterChange(e.target.value)}
              onKeyDown={handleKeyDown}
              placeholder="Ara: n104, node:n1, #207, frame:"
              aria-label="Eleman ağacı filtresi"
              className="min-h-[44px] w-full rounded-2xl border border-slate-200 bg-slate-50 pr-9 pl-10 text-sm text-slate-900 placeholder:text-slate-400 focus:border-[#0F52BA] focus:bg-white focus:outline-none dark:border-slate-700/80 dark:bg-[#1B2432] dark:text-slate-100 dark:placeholder:text-slate-500 dark:focus:border-[#60A5FA]"
            />
            {filterText && (
              <button
                type="button"
                onClick={() => onFilterChange('')}
                aria-label="Filtreyi temizle"
                className="absolute top-1/2 right-1.5 flex h-9 w-9 -translate-y-1/2 items-center justify-center rounded-full text-slate-400 hover:bg-slate-200/70 hover:text-slate-700 dark:hover:bg-slate-700 dark:hover:text-slate-200"
              >
                <X className="h-4 w-4" />
              </button>
            )}
          </div>
          <button
            type="button"
            onClick={() => setShowFilterHelp((v) => !v)}
            aria-label="Filtre sözdizimi yardımı"
            aria-expanded={showFilterHelp}
            className={`flex min-h-[44px] min-w-[44px] items-center justify-center rounded-2xl transition-colors ${
              showFilterHelp
                ? 'bg-[#0F52BA]/10 text-[#0F52BA] dark:bg-[#60A5FA]/15 dark:text-[#60A5FA]'
                : 'text-slate-500 hover:bg-slate-100 dark:text-slate-400 dark:hover:bg-slate-800'
            }`}
          >
            <HelpCircle className="h-4 w-4" />
          </button>
        </div>

        {showFilterHelp && (
          <div className="mt-2.5 rounded-2xl border border-slate-200 bg-slate-50 p-3 text-xs text-slate-600 dark:border-slate-700/80 dark:bg-[#1A222E] dark:text-slate-300">
            <p className="mb-1.5 font-medium text-slate-900 dark:text-slate-100">
              Hızlı Filtre Söz Dizimi (Enter ile ilk eşleşeni seç)
            </p>
            <div className="grid grid-cols-2 gap-1.5 font-mono text-[11px]">
              <span>n104 → etiket içerir</span>
              <span>node:n1 → tür + etiket</span>
              <span>#207 → unique_id</span>
              <span>frame: → tüm Frame</span>
            </div>
          </div>
        )}
      </div>

      {/* Grouped Collapsible List */}
      <div className="flex-1 overflow-y-auto px-2 py-2">
        {groups.map(([typeName, groupItems]) => {
          if (parsed.typeHint && typeName.toLowerCase() !== parsed.typeHint) {
            return null;
          }
          if (groupItems.length === 0) return null;

          const filtered = groupItems.filter((el) =>
            _matches(el, typeName, parsed.textHint, parsed.idHint)
          );
          if (filtered.length === 0) return null;

          const isOpen = forceOpen ? true : openGroups[typeName];

          return (
            <div key={typeName} className="mb-2">
              <button
                type="button"
                onClick={() => toggleGroup(typeName)}
                className="flex min-h-[44px] w-full items-center justify-between rounded-xl px-3 py-2 text-left text-xs font-semibold text-slate-700 transition-colors hover:bg-slate-100 dark:text-slate-200 dark:hover:bg-slate-800/70"
              >
                <span className="flex items-center gap-2">
                  {isOpen ? (
                    <ChevronDown className="h-4 w-4 text-slate-400" />
                  ) : (
                    <ChevronRight className="h-4 w-4 text-slate-400" />
                  )}
                  <span>{typeName}</span>
                </span>
                <span className="font-mono text-[11px] font-medium tabular-nums text-slate-500 dark:text-slate-400">
                  {filtered.length}/{groupItems.length}
                </span>
              </button>

              {isOpen && (
                <div className="mt-0.5 space-y-0.5 pl-2">
                  {filtered.slice(0, 200).map((el) => {
                    const uid = _unique_id(el);
                    const isSelected = selectedIds.includes(uid);
                    return (
                      <div
                        key={uid}
                        ref={(node) => {
                          if (node) itemRefs.current.set(uid, node);
                          else itemRefs.current.delete(uid);
                        }}
                        className={`group flex min-h-[48px] items-center justify-between rounded-2xl pr-1 pl-3 transition-colors ${
                          isSelected
                            ? 'bg-[#0F52BA]/10 text-[#0F52BA] dark:bg-[#2563EB]/20 dark:text-[#93C5FD]'
                            : 'text-slate-700 hover:bg-slate-100/80 dark:text-slate-300 dark:hover:bg-slate-800/60'
                        }`}
                      >
                        <button
                          type="button"
                          onClick={() => onSelectOnly(el)}
                          className="flex min-h-[44px] min-w-0 flex-1 items-center gap-2.5 text-left"
                        >
                          <span
                            className="h-2.5 w-2.5 shrink-0 rounded-full border border-black/10 dark:border-white/20"
                            style={{ backgroundColor: el.color }}
                          />
                          <div className="min-w-0 flex-1">
                            <div className="truncate text-sm font-medium">
                              {_element_label(el)}
                            </div>
                            <div className="flex items-center gap-1.5 text-[11px] text-slate-500 dark:text-slate-400">
                              <span className="font-mono tabular-nums">#{uid}</span>
                              <span aria-hidden="true">·</span>
                              <span className="truncate">{el.layer}</span>
                            </div>
                          </div>
                          {isSelected && <Check className="mr-1 h-4 w-4 shrink-0" />}
                        </button>

                        <button
                          type="button"
                          onClick={() => setMenuElement(el)}
                          aria-label={`${_element_label(el)} seçenekleri`}
                          className="flex min-h-[44px] min-w-[44px] shrink-0 items-center justify-center rounded-xl text-slate-400 transition-colors hover:bg-slate-200/70 hover:text-slate-700 dark:hover:bg-slate-700 dark:hover:text-slate-200"
                        >
                          <MoreVertical className="h-4 w-4" />
                        </button>
                      </div>
                    );
                  })}
                  {filtered.length > 200 && (
                    <p className="px-4 py-2 text-xs text-slate-500 dark:text-slate-400">
                      ...ve {filtered.length - 200} tane daha
                    </p>
                  )}
                </div>
              )}
            </div>
          );
        })}
      </div>

      {/* Material 3 Modal Action Sheet for Tree Context Menu */}
      {menuElement && (
        <div
          className="fixed inset-0 z-50 flex items-end justify-center bg-black/45 backdrop-blur-[2px] sm:items-center"
          onClick={() => setMenuElement(null)}
        >
          <div
            className="w-full max-w-md rounded-t-3xl bg-white p-4 pb-6 shadow-xl sm:rounded-3xl dark:bg-[#18202C]"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="mx-auto mb-3 h-1.5 w-10 rounded-full bg-slate-300 sm:hidden dark:bg-slate-700" />
            <div className="mb-3 border-b border-slate-100 px-2 pb-3 dark:border-slate-800">
              <p className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                {_element_label(menuElement)}
              </p>
              <p className="mt-0.5 text-xs text-slate-500 dark:text-slate-400">
                {menuElement.type} · #{menuElement.unique_id} · {menuElement.layer}
              </p>
            </div>

            <div className="space-y-1">
              <button
                type="button"
                onClick={() => {
                  onFocusInScene(menuElement);
                  setMenuElement(null);
                }}
                className="flex min-h-[48px] w-full items-center gap-3 rounded-2xl px-3 text-sm font-medium text-slate-800 transition-colors hover:bg-slate-100 dark:text-slate-100 dark:hover:bg-slate-800"
              >
                <Crosshair className="h-4 w-4 text-[#0F52BA] dark:text-[#60A5FA]" />
                <span>Sahneye odakla</span>
              </button>

              <button
                type="button"
                onClick={() => {
                  onCopyId(menuElement.unique_id);
                  setMenuElement(null);
                }}
                className="flex min-h-[48px] w-full items-center gap-3 rounded-2xl px-3 text-sm font-medium text-slate-800 transition-colors hover:bg-slate-100 dark:text-slate-100 dark:hover:bg-slate-800"
              >
                <Copy className="h-4 w-4 text-slate-500 dark:text-slate-400" />
                <span>ID kopyala (#{menuElement.unique_id})</span>
              </button>

              <div className="my-1 border-t border-slate-100 dark:border-slate-800" />

              <button
                type="button"
                onClick={() => {
                  onSelectOnly(menuElement);
                  setMenuElement(null);
                }}
                className="flex min-h-[48px] w-full items-center gap-3 rounded-2xl px-3 text-sm font-medium text-slate-800 transition-colors hover:bg-slate-100 dark:text-slate-100 dark:hover:bg-slate-800"
              >
                <Check className="h-4 w-4 text-emerald-600 dark:text-emerald-400" />
                <span>Sadece bunu seç</span>
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
