import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Box,
  ListTree,
  Moon,
  PanelLeft,
  SlidersHorizontal,
  Smartphone,
  Sun,
  Tablet,
} from 'lucide-react';
import { ComposeMappingModal } from './components/ComposeMappingModal';
import { ElementsTree } from './components/ElementsTree';
import { InspectorForm } from './components/InspectorForm';
import { SceneCanvas } from './components/SceneCanvas';
import { INITIAL_CAD_ELEMENTS } from './data/mockScene';
import { CadElement, ElementType } from './types/cad';
import { _element_label } from './utils/filterParser';

type MobileTab = 'scene' | 'tree' | 'inspector';
type LayoutPreviewMode = 'adaptive' | 'phone';

interface SnackbarMessage {
  text: string;
  actionLabel?: string;
  onAction?: () => void;
}

export default function App() {
  const [elements, setElements] = useState<CadElement[]>(INITIAL_CAD_ELEMENTS);
  const [selectedIds, setSelectedIds] = useState<number[]>([207]);
  const [filterType, setFilterType] = useState<ElementType | null>(null);
  const [treeFilter, setTreeFilter] = useState('');
  const [showLeftPanel, setShowLeftPanel] = useState(true);
  const [multiSelectMode, setMultiSelectMode] = useState(false);
  const [scrollToId, setScrollToId] = useState<number | null>(null);
  const [focusedElementId, setFocusedElementId] = useState<number | null>(null);

  const [mobileTab, setMobileTab] = useState<MobileTab>('scene');
  const [layoutMode, setLayoutMode] = useState<LayoutPreviewMode>('adaptive');
  const [darkMode, setDarkMode] = useState(false);
  const [mappingOpen, setMappingOpen] = useState(false);
  const [snackbar, setSnackbar] = useState<SnackbarMessage | null>(null);

  useEffect(() => {
    const root = document.documentElement;
    if (darkMode) {
      root.classList.add('dark');
    } else {
      root.classList.remove('dark');
    }
  }, [darkMode]);

  useEffect(() => {
    if (!snackbar) return;
    const timer = window.setTimeout(() => setSnackbar(null), 3200);
    return () => window.clearTimeout(timer);
  }, [snackbar]);

  const showSnack = useCallback((msg: SnackbarMessage) => {
    setSnackbar(msg);
  }, []);

  const selectedElements = useMemo(
    () => elements.filter((el) => selectedIds.includes(el.unique_id)),
    [elements, selectedIds]
  );

  // Sync filterType automatically if selection narrows to 1 type or becomes empty
  useEffect(() => {
    const types = new Set(selectedElements.map((e) => e.type));
    if (types.size <= 1) {
      setFilterType(null);
    } else if (filterType && !types.has(filterType)) {
      setFilterType(null);
    }
  }, [selectedElements, filterType]);

  const handleSelectElement = useCallback((id: number, additive: boolean) => {
    setSelectedIds((prev) => {
      if (!additive) {
        return [id];
      }
      if (prev.includes(id)) {
        return prev.filter((item) => item !== id);
      }
      return [...prev, id];
    });
    setScrollToId(id);
  }, []);

  const handleSelectOnly = useCallback(
    (el: CadElement) => {
      setSelectedIds([el.unique_id]);
      setScrollToId(el.unique_id);
      if (layoutMode === 'phone') {
        showSnack({
          text: `${_element_label(el)} seçildi`,
          actionLabel: 'Özellikler',
          onAction: () => setMobileTab('inspector'),
        });
      }
    },
    [layoutMode, showSnack]
  );

  const handleClearSelection = useCallback(() => {
    setSelectedIds([]);
    setFilterType(null);
  }, []);

  const handleFocusInScene = useCallback(
    (el: CadElement) => {
      setSelectedIds([el.unique_id]);
      setFocusedElementId(el.unique_id);
      setMobileTab('scene');
      showSnack({ text: `${_element_label(el)} sahnede odaklandı` });
    },
    [showSnack]
  );

  const handleCopyId = useCallback(
    (id: number) => {
      const text = String(id);
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).catch(() => {});
      }
      showSnack({ text: `#${text} panoya kopyalandı` });
    },
    [showSnack]
  );

  const handleApplyChanges = useCallback(
    (ids: number[], patch: Record<string, unknown>) => {
      setElements((prev) =>
        prev.map((el) => {
          if (!ids.includes(el.unique_id)) return el;
          return { ...el, ...patch } as CadElement;
        })
      );
      showSnack({
        text: `${ids.length} eleman güncellendi · Geometri yenilendi`,
      });
    },
    [showSnack]
  );

  const handleRefreshGeometry = useCallback(() => {
    showSnack({ text: 'Sahne geometrisi ve düğüm bağlantıları yenilendi' });
  }, [showSnack]);

  const handleResetDemo = useCallback(() => {
    setElements(INITIAL_CAD_ELEMENTS);
    setSelectedIds([207]);
    setFilterType(null);
    setTreeFilter('');
    showSnack({ text: 'Varsayılan yapısal model geri yüklendi' });
  }, [showSnack]);

  const activeSceneCount = elements.length;

  return (
    <div className="flex min-h-screen flex-col bg-[#F6F8FB] text-[#111827] dark:bg-[#0E131B] dark:text-[#EDF2F7]">
      {/* Desktop 3-Zone Top Bar Contract (hidden on mobile < lg where Android App Bar takes over) */}
      <header className="hidden items-center justify-between gap-8 border-b border-slate-200/90 bg-white px-6 py-3.5 lg:flex dark:border-slate-800 dark:bg-[#131A24]">
        <a
          href="#top"
          className="font-display text-lg font-bold tracking-tight text-slate-900 whitespace-nowrap shrink-0 dark:text-white"
        >
          StructCAD Inspector
        </a>

        <nav className="flex items-center gap-6 text-sm font-medium text-slate-600 dark:text-slate-300">
          <button
            type="button"
            onClick={() => {
              if (layoutMode === 'phone') setMobileTab('scene');
              else setFocusedElementId(207);
            }}
            className="transition-colors whitespace-nowrap shrink-0 hover:text-slate-900 dark:hover:text-white"
          >
            Sahne
          </button>
          <button
            type="button"
            onClick={() => {
              if (layoutMode === 'phone') setMobileTab('tree');
              else setShowLeftPanel(true);
            }}
            className="transition-colors whitespace-nowrap shrink-0 hover:text-slate-900 dark:hover:text-white"
          >
            Elemanlar
          </button>
          <button
            type="button"
            onClick={() => {
              if (layoutMode === 'phone') setMobileTab('inspector');
              else handleSelectElement(207, false);
            }}
            className="transition-colors whitespace-nowrap shrink-0 hover:text-slate-900 dark:hover:text-white"
          >
            Özellikler
          </button>
          <button
            type="button"
            onClick={handleResetDemo}
            className="transition-colors whitespace-nowrap shrink-0 hover:text-slate-900 dark:hover:text-white"
          >
            Modeli Sıfırla
          </button>
        </nav>

        <div className="flex items-center gap-3 shrink-0">
          <button
            type="button"
            onClick={() => setMappingOpen(true)}
            className="rounded-xl bg-[#0F52BA] px-4 py-2 text-xs font-semibold text-white transition-colors hover:bg-[#0D47A1] whitespace-nowrap shrink-0 dark:bg-[#2563EB] dark:hover:bg-[#1D4ED8]"
          >
            Android Compose Özeti
          </button>
        </div>
      </header>

      {/* Desktop Workspace Toolbar (controls below top bar per Top Bar Contract) */}
      <div className="hidden items-center justify-between border-b border-slate-200/80 bg-[#F8FAFC] px-6 py-2 lg:flex dark:border-slate-800/80 dark:bg-[#101620]">
        <div className="flex items-center gap-3 text-xs text-slate-600 dark:text-slate-400">
          {layoutMode === 'adaptive' && (
            <button
              type="button"
              onClick={() => setShowLeftPanel((v) => !v)}
              className={`inline-flex min-h-[36px] items-center gap-1.5 rounded-xl px-3 py-1.5 text-xs font-medium transition-colors whitespace-nowrap shrink-0 ${
                showLeftPanel
                  ? 'bg-[#0F52BA]/10 text-[#0F52BA] dark:bg-[#2563EB]/20 dark:text-[#93C5FD]'
                  : 'bg-white text-slate-700 border border-slate-200 hover:bg-slate-100 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200'
              }`}
            >
              <PanelLeft className="h-3.5 w-3.5" />
              <span>Eleman Ağacı</span>
            </button>
          )}
          <span className="tabular-nums">
            Material 3 Adaptive · {activeSceneCount} yapısal eleman
          </span>
        </div>

        <div className="flex items-center gap-2">
          <div className="flex items-center rounded-xl bg-slate-200/70 p-1 dark:bg-slate-800">
            <button
              type="button"
              onClick={() => setLayoutMode('adaptive')}
              className={`inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1 text-xs font-medium transition-colors whitespace-nowrap shrink-0 ${
                layoutMode === 'adaptive'
                  ? 'bg-white text-slate-900 shadow-sm dark:bg-slate-700 dark:text-white'
                  : 'text-slate-600 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-200'
              }`}
            >
              <Tablet className="h-3.5 w-3.5" />
              <span>Geniş Tablet</span>
            </button>
            <button
              type="button"
              onClick={() => setLayoutMode('phone')}
              className={`inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1 text-xs font-medium transition-colors whitespace-nowrap shrink-0 ${
                layoutMode === 'phone'
                  ? 'bg-white text-slate-900 shadow-sm dark:bg-slate-700 dark:text-white'
                  : 'text-slate-600 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-200'
              }`}
            >
              <Smartphone className="h-3.5 w-3.5" />
              <span>Android Telefon</span>
            </button>
          </div>

          <button
            type="button"
            onClick={() => setDarkMode((d) => !d)}
            aria-label={darkMode ? 'Açık temaya geç' : 'Koyu temaya geç'}
            className="inline-flex min-h-[36px] items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 transition-colors hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200 dark:hover:bg-slate-700"
          >
            {darkMode ? <Sun className="h-3.5 w-3.5" /> : <Moon className="h-3.5 w-3.5" />}
            <span>{darkMode ? 'Açık Tema' : 'Koyu Tema'}</span>
          </button>
        </div>
      </div>

      {/* Main Content Area: Adaptive Tablet/Desktop OR Android Phone Compact Layout */}
      {layoutMode === 'adaptive' ? (
        <>
          {/* Desktop Expanded 3-Pane Material 3 Layout */}
          <main className="hidden flex-1 overflow-hidden lg:flex lg:h-[calc(100vh-110px)]">
            {showLeftPanel && (
              <aside className="w-80 shrink-0 border-r border-slate-200/90 dark:border-slate-800">
                <ElementsTree
                  elements={elements}
                  selectedIds={selectedIds}
                  filterText={treeFilter}
                  onFilterChange={setTreeFilter}
                  onSelectOnly={handleSelectOnly}
                  onFocusInScene={handleFocusInScene}
                  onCopyId={handleCopyId}
                  scrollToId={scrollToId}
                  onScrollHandled={() => setScrollToId(null)}
                />
              </aside>
            )}

            <section className="min-w-0 flex-1">
              <SceneCanvas
                elements={elements}
                selectedIds={selectedIds}
                multiSelectMode={multiSelectMode}
                onToggleMultiSelect={() => setMultiSelectMode((m) => !m)}
                onSelectElement={handleSelectElement}
                onClearSelection={handleClearSelection}
                focusedElementId={focusedElementId}
                onFocusHandled={() => setFocusedElementId(null)}
                onRefreshGeometry={handleRefreshGeometry}
              />
            </section>

            <aside className="w-[380px] shrink-0 border-l border-slate-200/90 dark:border-slate-800">
              <InspectorForm
                selectedElements={selectedElements}
                filterType={filterType}
                onSetFilterType={setFilterType}
                onApplyChanges={handleApplyChanges}
                onFocusInScene={handleFocusInScene}
              />
            </aside>
          </main>

          {/* Native Mobile Viewport (< lg): Authentic Android Material 3 Compact Layout */}
          <div className="flex h-[100dvh] flex-col lg:hidden">
            <AndroidCompactShell
              elements={elements}
              selectedIds={selectedIds}
              selectedElements={selectedElements}
              filterType={filterType}
              onSetFilterType={setFilterType}
              treeFilter={treeFilter}
              onTreeFilterChange={setTreeFilter}
              multiSelectMode={multiSelectMode}
              onToggleMultiSelect={() => setMultiSelectMode((m) => !m)}
              onSelectElement={handleSelectElement}
              onSelectOnly={handleSelectOnly}
              onClearSelection={handleClearSelection}
              onFocusInScene={handleFocusInScene}
              onCopyId={handleCopyId}
              onApplyChanges={handleApplyChanges}
              onRefreshGeometry={handleRefreshGeometry}
              scrollToId={scrollToId}
              onScrollHandled={() => setScrollToId(null)}
              focusedElementId={focusedElementId}
              onFocusHandled={() => setFocusedElementId(null)}
              mobileTab={mobileTab}
              onTabChange={setMobileTab}
              darkMode={darkMode}
              onToggleDark={() => setDarkMode((d) => !d)}
              onOpenMapping={() => setMappingOpen(true)}
            />
          </div>
        </>
      ) : (
        /* Desktop Android Phone Preview Mode */
        <main className="flex flex-1 flex-col items-center justify-center bg-slate-200/60 p-4 sm:p-6 dark:bg-[#080B10]">
          <div className="relative flex h-[780px] w-full max-w-[412px] flex-col overflow-hidden rounded-[36px] border-[8px] border-slate-900 bg-white shadow-2xl dark:border-slate-700 dark:bg-[#131A24]">
            <AndroidCompactShell
              elements={elements}
              selectedIds={selectedIds}
              selectedElements={selectedElements}
              filterType={filterType}
              onSetFilterType={setFilterType}
              treeFilter={treeFilter}
              onTreeFilterChange={setTreeFilter}
              multiSelectMode={multiSelectMode}
              onToggleMultiSelect={() => setMultiSelectMode((m) => !m)}
              onSelectElement={handleSelectElement}
              onSelectOnly={handleSelectOnly}
              onClearSelection={handleClearSelection}
              onFocusInScene={handleFocusInScene}
              onCopyId={handleCopyId}
              onApplyChanges={handleApplyChanges}
              onRefreshGeometry={handleRefreshGeometry}
              scrollToId={scrollToId}
              onScrollHandled={() => setScrollToId(null)}
              focusedElementId={focusedElementId}
              onFocusHandled={() => setFocusedElementId(null)}
              mobileTab={mobileTab}
              onTabChange={setMobileTab}
              darkMode={darkMode}
              onToggleDark={() => setDarkMode((d) => !d)}
              onOpenMapping={() => setMappingOpen(true)}
            />
          </div>
        </main>
      )}

      {/* Material 3 Snackbar */}
      {snackbar && (
        <div className="fixed bottom-20 left-1/2 z-50 flex w-[calc(100%-2rem)] max-w-md -translate-x-1/2 items-center justify-between gap-3 rounded-2xl bg-slate-900 px-4 py-3 text-sm text-white shadow-lg lg:bottom-6 dark:bg-slate-100 dark:text-slate-900">
          <span className="truncate">{snackbar.text}</span>
          {snackbar.actionLabel && snackbar.onAction && (
            <button
              type="button"
              onClick={() => {
                snackbar.onAction?.();
                setSnackbar(null);
              }}
              className="font-semibold text-[#93C5FD] whitespace-nowrap shrink-0 dark:text-[#0F52BA]"
            >
              {snackbar.actionLabel}
            </button>
          )}
        </div>
      )}

      <ComposeMappingModal open={mappingOpen} onClose={() => setMappingOpen(false)} />
    </div>
  );
}

interface AndroidCompactShellProps {
  elements: CadElement[];
  selectedIds: number[];
  selectedElements: CadElement[];
  filterType: ElementType | null;
  onSetFilterType: (t: ElementType | null) => void;
  treeFilter: string;
  onTreeFilterChange: (v: string) => void;
  multiSelectMode: boolean;
  onToggleMultiSelect: () => void;
  onSelectElement: (id: number, additive: boolean) => void;
  onSelectOnly: (el: CadElement) => void;
  onClearSelection: () => void;
  onFocusInScene: (el: CadElement) => void;
  onCopyId: (id: number) => void;
  onApplyChanges: (ids: number[], patch: Record<string, unknown>) => void;
  onRefreshGeometry: () => void;
  scrollToId: number | null;
  onScrollHandled: () => void;
  focusedElementId: number | null;
  onFocusHandled: () => void;
  mobileTab: MobileTab;
  onTabChange: (t: MobileTab) => void;
  darkMode: boolean;
  onToggleDark: () => void;
  onOpenMapping: () => void;
}

const AndroidCompactShell: React.FC<AndroidCompactShellProps> = ({
  elements,
  selectedIds,
  selectedElements,
  filterType,
  onSetFilterType,
  treeFilter,
  onTreeFilterChange,
  multiSelectMode,
  onToggleMultiSelect,
  onSelectElement,
  onSelectOnly,
  onClearSelection,
  onFocusInScene,
  onCopyId,
  onApplyChanges,
  onRefreshGeometry,
  scrollToId,
  onScrollHandled,
  focusedElementId,
  onFocusHandled,
  mobileTab,
  onTabChange,
  darkMode,
  onToggleDark,
  onOpenMapping,
}) => {
  const titleMap: Record<MobileTab, string> = {
    scene: 'Yapısal Sahne',
    tree: 'Eleman Ağacı',
    inspector: 'Inspector',
  };

  return (
    <div className="flex h-full flex-col bg-[#F6F8FB] dark:bg-[#0E131B]">
      {/* Compact 56px Android Material 3 Top App Bar */}
      <header className="sticky top-0 z-30 flex h-14 shrink-0 items-center justify-between border-b border-slate-200/90 bg-white/95 px-2 backdrop-blur-md dark:border-slate-800 dark:bg-[#131A24]/95">
        <button
          type="button"
          onClick={onOpenMapping}
          aria-label="Mimari Dönüşüm Haritası"
          className="flex h-11 w-11 items-center justify-center rounded-full text-slate-700 hover:bg-slate-100 dark:text-slate-200 dark:hover:bg-slate-800"
        >
          <PanelLeft className="h-5 w-5" />
        </button>

        <h1 className="font-display truncate text-base font-semibold text-slate-900 dark:text-white">
          {titleMap[mobileTab]}
        </h1>

        <button
          type="button"
          onClick={onToggleDark}
          aria-label={darkMode ? 'Açık tema' : 'Koyu tema'}
          className="flex h-11 w-11 items-center justify-center rounded-full text-slate-700 hover:bg-slate-100 dark:text-slate-200 dark:hover:bg-slate-800"
        >
          {darkMode ? <Sun className="h-5 w-5" /> : <Moon className="h-5 w-5" />}
        </button>
      </header>

      {/* Active Tab Content */}
      <div className="min-h-0 flex-1 overflow-hidden">
        {mobileTab === 'scene' && (
          <SceneCanvas
            elements={elements}
            selectedIds={selectedIds}
            multiSelectMode={multiSelectMode}
            onToggleMultiSelect={onToggleMultiSelect}
            onSelectElement={onSelectElement}
            onClearSelection={onClearSelection}
            focusedElementId={focusedElementId}
            onFocusHandled={onFocusHandled}
            onRefreshGeometry={onRefreshGeometry}
          />
        )}

        {mobileTab === 'tree' && (
          <ElementsTree
            elements={elements}
            selectedIds={selectedIds}
            filterText={treeFilter}
            onFilterChange={onTreeFilterChange}
            onSelectOnly={onSelectOnly}
            onFocusInScene={onFocusInScene}
            onCopyId={onCopyId}
            scrollToId={scrollToId}
            onScrollHandled={onScrollHandled}
          />
        )}

        {mobileTab === 'inspector' && (
          <InspectorForm
            selectedElements={selectedElements}
            filterType={filterType}
            onSetFilterType={onSetFilterType}
            onApplyChanges={onApplyChanges}
            onFocusInScene={onFocusInScene}
          />
        )}
      </div>

      {/* Android Material 3 Bottom Navigation Bar (64px) */}
      <nav
        aria-label="Android alt gezinme"
        className="grid h-16 shrink-0 grid-cols-3 items-center border-t border-slate-200/90 bg-white/95 backdrop-blur-md dark:border-slate-800 dark:bg-[#131A24]/95"
      >
        <button
          type="button"
          onClick={() => onTabChange('scene')}
          className="flex h-full flex-col items-center justify-center gap-1"
        >
          <span
            className={`flex h-7 w-14 items-center justify-center rounded-full transition-colors ${
              mobileTab === 'scene'
                ? 'bg-[#0F52BA]/15 text-[#0F52BA] dark:bg-[#2563EB]/25 dark:text-[#93C5FD]'
                : 'text-slate-500 dark:text-slate-400'
            }`}
          >
            <Box className="h-5 w-5" />
          </span>
          <span
            className={`text-[11px] font-medium tracking-tight ${
              mobileTab === 'scene'
                ? 'text-[#0F52BA] dark:text-[#93C5FD]'
                : 'text-slate-500 dark:text-slate-400'
            }`}
          >
            Sahne
          </span>
        </button>

        <button
          type="button"
          onClick={() => onTabChange('tree')}
          className="flex h-full flex-col items-center justify-center gap-1"
        >
          <span
            className={`flex h-7 w-14 items-center justify-center rounded-full transition-colors ${
              mobileTab === 'tree'
                ? 'bg-[#0F52BA]/15 text-[#0F52BA] dark:bg-[#2563EB]/25 dark:text-[#93C5FD]'
                : 'text-slate-500 dark:text-slate-400'
            }`}
          >
            <ListTree className="h-5 w-5" />
          </span>
          <span
            className={`text-[11px] font-medium tracking-tight ${
              mobileTab === 'tree'
                ? 'text-[#0F52BA] dark:text-[#93C5FD]'
                : 'text-slate-500 dark:text-slate-400'
            }`}
          >
            Elemanlar
          </span>
        </button>

        <button
          type="button"
          onClick={() => onTabChange('inspector')}
          className="flex h-full flex-col items-center justify-center gap-1"
        >
          <span
            className={`relative flex h-7 w-14 items-center justify-center rounded-full transition-colors ${
              mobileTab === 'inspector'
                ? 'bg-[#0F52BA]/15 text-[#0F52BA] dark:bg-[#2563EB]/25 dark:text-[#93C5FD]'
                : 'text-slate-500 dark:text-slate-400'
            }`}
          >
            <SlidersHorizontal className="h-5 w-5" />
            {selectedIds.length > 0 && (
              <span className="absolute -top-0.5 right-2 min-w-[16px] rounded-full bg-[#0F52BA] px-1 text-center font-mono text-[10px] font-semibold leading-4 text-white tabular-nums dark:bg-[#2563EB]">
                {selectedIds.length}
              </span>
            )}
          </span>
          <span
            className={`text-[11px] font-medium tracking-tight ${
              mobileTab === 'inspector'
                ? 'text-[#0F52BA] dark:text-[#93C5FD]'
                : 'text-slate-500 dark:text-slate-400'
            }`}
          >
            Özellikler ({selectedIds.length})
          </span>
        </button>
      </nav>
    </div>
  );
};
