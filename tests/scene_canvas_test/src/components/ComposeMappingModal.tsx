import React from 'react';
import { X } from 'lucide-react';

interface ComposeMappingModalProps {
  open: boolean;
  onClose: () => void;
}

const MAPPINGS = [
  {
    imgui: 'InspectorWindow + TopBar',
    android: 'TopAppBar + BottomAppBar / NavigationBar',
    note: 'Telefonlarda alt sekme çubuğu (Sahne · Elemanlar · Özellikler), tabletlerde ListDetailPaneScaffold.',
  },
  {
    imgui: 'show_left_panel + _draw_tree()',
    android: 'ModalNavigationDrawer / LazyColumn',
    note: 'Dokunmatik 48dp satır yüksekliği; sağ tıklama yerine üç nokta (···) ile ModalBottomSheet menü.',
  },
  {
    imgui: 'input_text("##filter") + _parse_filter',
    android: 'SearchBar + StateFlow Filter',
    note: 'n123, node:n12, #123, frame: söz dizimi anlık arama akışı ile korunur.',
  },
  {
    imgui: '_draw_type_selector()',
    android: 'FilterChip / ExposedDropdownMenuBox',
    note: 'Çoklu tip seçiminde dokunmatik filtre çipleri ile ortak şemaya daraltma.',
  },
  {
    imgui: 'begin_table + draw_schema_field',
    android: 'OutlinedTextField + Switch + Stepper',
    note: '2 sütunlu tablo yerine tek sütunlu dikey Material 3 kart grupları ve +/- adım butonları.',
  },
  {
    imgui: 'on_applied → PropagateGeometryChange',
    android: 'Sticky Bottom Bar + Snackbar',
    note: 'Değişiklik olduğunda alt bölümde Uygula / Geri Al eylem çubuğu belirir.',
  },
];

export const ComposeMappingModal: React.FC<ComposeMappingModalProps> = ({ open, onClose }) => {
  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-end justify-center bg-black/45 backdrop-blur-[2px] sm:items-center sm:p-4"
      onClick={onClose}
    >
      <div
        className="flex max-h-[85vh] w-full max-w-2xl flex-col rounded-t-3xl bg-white p-5 shadow-xl sm:rounded-3xl dark:bg-[#161E2B]"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="mx-auto mb-3 h-1.5 w-10 rounded-full bg-slate-300 sm:hidden dark:bg-slate-700" />
        <div className="flex items-start justify-between gap-4 border-b border-slate-100 pb-4 dark:border-slate-800">
          <div>
            <h2 className="text-lg font-semibold text-slate-900 dark:text-slate-100">
              ImGui → Android Material 3 Dönüşüm Haritası
            </h2>
            <p className="mt-0.5 text-xs text-slate-500 dark:text-slate-400">
              window.py içindeki masaüstü bileşenlerinin dokunmatik Android karşılıkları
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Kapat"
            className="flex h-10 w-10 items-center justify-center rounded-full text-slate-500 hover:bg-slate-100 dark:text-slate-400 dark:hover:bg-slate-800"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="mt-4 space-y-2.5 overflow-y-auto pr-1">
          {MAPPINGS.map((row) => (
            <div
              key={row.imgui}
              className="rounded-2xl border border-slate-200/80 bg-slate-50/70 p-3.5 dark:border-slate-800 dark:bg-[#1B2432]/70"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-mono text-xs text-slate-600 dark:text-slate-400">
                  {row.imgui}
                </span>
                <span className="font-mono text-xs font-semibold text-[#0F52BA] dark:text-[#60A5FA]">
                  {row.android}
                </span>
              </div>
              <p className="mt-1.5 text-xs leading-relaxed text-slate-600 dark:text-slate-300">
                {row.note}
              </p>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
};
