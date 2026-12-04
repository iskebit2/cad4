import React, { useEffect, useMemo, useState } from 'react';
import {
  AlertCircle,
  Check,
  ChevronDown,
  ChevronRight,
  Layers,
  RotateCcw,
  SlidersHorizontal,
  X,
} from 'lucide-react';
import { getSchemaForType, SECTION_CATALOG } from '../data/mockScene';
import { CadElement, ElementType, SchemaField } from '../types/cad';
import { _element_label } from '../utils/filterParser';

interface InspectorFormProps {
  selectedElements: CadElement[];
  filterType: ElementType | null;
  onSetFilterType: (t: ElementType | null) => void;
  onApplyChanges: (ids: number[], patch: Record<string, unknown>) => void;
  onFocusInScene: (el: CadElement) => void;
}

const COLOR_PRESETS = [
  '#0F52BA',
  '#1D4ED8',
  '#0D9488',
  '#D97706',
  '#DC2626',
  '#64748B',
  '#7C3AED',
  '#059669',
];

export const InspectorForm: React.FC<InspectorFormProps> = ({
  selectedElements,
  filterType,
  onSetFilterType,
  onApplyChanges,
  onFocusInScene,
}) => {
  const [draft, setDraft] = useState<Record<string, unknown>>({});
  const [openGroups, setOpenGroups] = useState<Record<string, boolean>>({});
  const [catalogPickerField, setCatalogPickerField] = useState<string | null>(null);

  const typeCounts = useMemo(() => {
    const counts = new Map<ElementType, number>();
    for (const el of selectedElements) {
      counts.set(el.type, (counts.get(el.type) ?? 0) + 1);
    }
    return counts;
  }, [selectedElements]);

  const distinctTypes = useMemo(() => Array.from(typeCounts.keys()).sort(), [typeCounts]);

  const activeObjects = useMemo(() => {
    if (selectedElements.length === 0) return [];
    if (distinctTypes.length === 1) return selectedElements;
    if (!filterType) return [];
    return selectedElements.filter((el) => el.type === filterType);
  }, [selectedElements, distinctTypes, filterType]);

  const commonType: ElementType | null = useMemo(() => {
    if (activeObjects.length === 0) return null;
    const firstType = activeObjects[0].type;
    return activeObjects.every((el) => el.type === firstType) ? firstType : null;
  }, [activeObjects]);

  const schemas = useMemo(() => {
    if (!commonType) return [];
    return getSchemaForType(commonType);
  }, [commonType]);

  // Reset draft whenever active selection changes
  const selectionSignature = activeObjects.map((e) => e.unique_id).join(',');
  useEffect(() => {
    setDraft({});
  }, [selectionSignature, commonType]);

  // Initialize default open states when schema changes
  useEffect(() => {
    setOpenGroups((prev) => {
      const next = { ...prev };
      for (const grp of schemas) {
        if (next[grp.title] === undefined) {
          next[grp.title] = grp.defaultOpen;
        }
      }
      return next;
    });
  }, [schemas]);

  const isDirty = Object.keys(draft).length > 0;

  const getFieldState = (key: string): { value: unknown; isMixed: boolean } => {
    if (Object.prototype.hasOwnProperty.call(draft, key)) {
      return { value: draft[key], isMixed: false };
    }
    if (activeObjects.length === 0) return { value: '', isMixed: false };
    const firstVal = (activeObjects[0] as unknown as Record<string, unknown>)[key];
    const allEqual = activeObjects.every(
      (obj) => (obj as unknown as Record<string, unknown>)[key] === firstVal
    );
    return {
      value: allEqual ? firstVal : undefined,
      isMixed: !allEqual,
    };
  };

  const updateDraft = (key: string, value: unknown) => {
    setDraft((prev) => ({ ...prev, [key]: value }));
  };

  const handleApply = () => {
    if (!isDirty || activeObjects.length === 0) return;
    onApplyChanges(
      activeObjects.map((e) => e.unique_id),
      draft
    );
    setDraft({});
  };

  const handleReset = () => {
    setDraft({});
  };

  if (selectedElements.length === 0) {
    return (
      <div className="flex h-full flex-col items-center justify-center p-8 text-center">
        <div className="mb-3 flex h-14 w-14 items-center justify-center rounded-2xl bg-slate-100 text-slate-400 dark:bg-slate-800/80 dark:text-slate-500">
          <SlidersHorizontal className="h-6 w-6" />
        </div>
        <h3 className="text-base font-semibold text-slate-900 dark:text-slate-100">
          Eleman seçilmedi
        </h3>
        <p className="mt-1.5 max-w-xs text-sm text-slate-500 dark:text-slate-400">
          Özellikleri düzenlemek için yapısal sahneden veya eleman ağacından bir öğeye dokunun.
        </p>
      </div>
    );
  }

  return (
    <div className="relative flex h-full flex-col bg-[#F8FAFC] dark:bg-[#0F151E]">
      {/* Multi-Type Filter Bar (_draw_type_selector) */}
      {distinctTypes.length > 1 && (
        <div className="border-b border-slate-200/80 bg-white px-4 py-3 dark:border-slate-800/80 dark:bg-[#131A24]">
          <div className="mb-2 flex items-center justify-between">
            <span className="flex items-center gap-1.5 text-xs font-semibold text-slate-700 dark:text-slate-200">
              <Layers className="h-3.5 w-3.5 text-[#0F52BA] dark:text-[#60A5FA]" />
              Karışık Seçim Tipi
            </span>
            <span className="text-xs text-slate-500 dark:text-slate-400">
              {selectedElements.length} toplam eleman
            </span>
          </div>
          <div className="flex flex-wrap gap-1.5">
            {distinctTypes.map((t) => {
              const count = typeCounts.get(t) ?? 0;
              const active = filterType === t;
              return (
                <button
                  key={t}
                  type="button"
                  onClick={() => onSetFilterType(active ? null : t)}
                  className={`min-h-[40px] rounded-xl px-3 py-1.5 text-xs font-medium transition-colors tabular-nums ${
                    active
                      ? 'bg-[#0F52BA] text-white dark:bg-[#2563EB]'
                      : 'border border-slate-200 bg-slate-50 text-slate-700 hover:bg-slate-100 dark:border-slate-700 dark:bg-slate-800/70 dark:text-slate-200 dark:hover:bg-slate-800'
                  }`}
                >
                  {t} ({count})
                </button>
              );
            })}
          </div>
        </div>
      )}

      {/* Prompt to pick a type when mixed selection has no filterType chosen */}
      {distinctTypes.length > 1 && activeObjects.length === 0 && (
        <div className="flex flex-1 flex-col items-center justify-center p-8 text-center">
          <AlertCircle className="mb-2.5 h-8 w-8 text-amber-500" />
          <p className="text-sm font-semibold text-slate-900 dark:text-slate-100">
            Tip seç
          </p>
          <p className="mt-1 max-w-xs text-xs text-slate-500 dark:text-slate-400">
            Farklı tipler seçili. Özellik formunu açmak için yukarıdan incelemek istediğiniz eleman
            tipini seçin.
          </p>
        </div>
      )}

      {/* Active Form Header & Schema Groups */}
      {activeObjects.length > 0 && commonType && (
        <>
          <div className="flex items-center justify-between gap-3 border-b border-slate-200/80 bg-white px-4 py-3 dark:border-slate-800/80 dark:bg-[#131A24]">
            <div className="min-w-0">
              <div className="flex items-center gap-2 text-sm font-semibold text-slate-900 dark:text-slate-100">
                <span className="text-[#0F52BA] dark:text-[#60A5FA]">{commonType}</span>
                <span aria-hidden="true" className="text-slate-300 dark:text-slate-700">
                  ·
                </span>
                <span className="truncate">
                  {activeObjects.length === 1
                    ? _element_label(activeObjects[0])
                    : `${activeObjects.length} eleman`}
                </span>
              </div>
              <div className="mt-0.5 flex items-center gap-2 text-xs text-slate-500 dark:text-slate-400">
                <span className="font-mono tabular-nums">
                  {activeObjects.length === 1
                    ? `#${activeObjects[0].unique_id}`
                    : `${activeObjects.length} seçili öğe`}
                </span>
                {isDirty && (
                  <>
                    <span aria-hidden="true">·</span>
                    <span className="font-medium text-amber-600 dark:text-amber-400">
                      Kaydedilmemiş değişiklik
                    </span>
                  </>
                )}
              </div>
            </div>

            {activeObjects.length === 1 && (
              <button
                type="button"
                onClick={() => onFocusInScene(activeObjects[0])}
                className="min-h-[40px] rounded-xl bg-slate-100 px-3 py-1.5 text-xs font-medium text-slate-700 transition-colors hover:bg-slate-200 whitespace-nowrap shrink-0 dark:bg-slate-800 dark:text-slate-200 dark:hover:bg-slate-700"
              >
                Odakla
              </button>
            )}
          </div>

          <div className="flex-1 space-y-3 overflow-y-auto p-3 pb-24">
            {schemas.map((grp) => {
              const isOpen = openGroups[grp.title] ?? grp.defaultOpen;
              return (
                <section
                  key={grp.title}
                  className="overflow-hidden rounded-2xl border border-slate-200/90 bg-white dark:border-slate-800 dark:bg-[#131A24]"
                >
                  <button
                    type="button"
                    onClick={() =>
                      setOpenGroups((prev) => ({ ...prev, [grp.title]: !isOpen }))
                    }
                    className="flex min-h-[48px] w-full items-center justify-between px-4 py-3 text-left transition-colors hover:bg-slate-50 dark:hover:bg-slate-800/50"
                  >
                    <span className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                      {grp.title}
                    </span>
                    {isOpen ? (
                      <ChevronDown className="h-4 w-4 text-slate-400" />
                    ) : (
                      <ChevronRight className="h-4 w-4 text-slate-400" />
                    )}
                  </button>

                  {isOpen && (
                    <div className="divide-y divide-slate-100 border-t border-slate-100 px-4 dark:divide-slate-800/80 dark:border-slate-800/80">
                      {grp.fields.map((field) => (
                        <SchemaFieldRow
                          key={field.key}
                          field={field}
                          state={getFieldState(field.key)}
                          onChange={(val) => updateDraft(field.key, val)}
                          onOpenCatalog={() => setCatalogPickerField(field.key)}
                        />
                      ))}
                    </div>
                  )}
                </section>
              );
            })}
          </div>

          {/* Material 3 Sticky Bottom Action Bar when Dirty */}
          {isDirty && (
            <div className="border-t border-slate-200 bg-white/95 px-4 py-3 backdrop-blur-md dark:border-slate-800 dark:bg-[#131A24]/95">
              <div className="flex items-center gap-2.5">
                <button
                  type="button"
                  onClick={handleReset}
                  className="inline-flex min-h-[48px] items-center justify-center gap-2 rounded-2xl border border-slate-200 bg-white px-4 text-sm font-medium text-slate-700 transition-colors hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200 dark:hover:bg-slate-700"
                >
                  <RotateCcw className="h-4 w-4" />
                  <span>Geri Al</span>
                </button>
                <button
                  type="button"
                  onClick={handleApply}
                  className="inline-flex min-h-[48px] flex-1 items-center justify-center gap-2 rounded-2xl bg-[#0F52BA] px-5 text-sm font-semibold text-white transition-transform hover:bg-[#0D47A1] active:scale-[0.98] dark:bg-[#2563EB] dark:hover:bg-[#1D4ED8]"
                >
                  <Check className="h-4 w-4" />
                  <span>Uygula ({Object.keys(draft).length})</span>
                </button>
              </div>
            </div>
          )}
        </>
      )}

      {/* Section Catalog Picker Bottom Sheet / Dialog */}
      {catalogPickerField && (
        <div
          className="fixed inset-0 z-50 flex items-end justify-center bg-black/45 backdrop-blur-[2px] sm:items-center"
          onClick={() => setCatalogPickerField(null)}
        >
          <div
            className="flex max-h-[80vh] w-full max-w-lg flex-col rounded-t-3xl bg-white p-4 pb-6 shadow-xl sm:rounded-3xl dark:bg-[#18202C]"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="mx-auto mb-3 h-1.5 w-10 rounded-full bg-slate-300 sm:hidden dark:bg-slate-700" />
            <div className="mb-3 flex items-center justify-between border-b border-slate-100 pb-3 dark:border-slate-800">
              <div>
                <h3 className="text-base font-semibold text-slate-900 dark:text-slate-100">
                  Kesit Kataloğu
                </h3>
                <p className="text-xs text-slate-500 dark:text-slate-400">
                  Uygulanacak yapısal profili seçin
                </p>
              </div>
              <button
                type="button"
                onClick={() => setCatalogPickerField(null)}
                aria-label="Kataloğu kapat"
                className="flex h-10 w-10 items-center justify-center rounded-full text-slate-500 hover:bg-slate-100 dark:text-slate-400 dark:hover:bg-slate-800"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <div className="space-y-1.5 overflow-y-auto">
              {SECTION_CATALOG.map((sec) => {
                const currentId = getFieldState(catalogPickerField).value;
                const isSelected = currentId === sec.id;
                return (
                  <button
                    key={sec.id}
                    type="button"
                    onClick={() => {
                      updateDraft(catalogPickerField, sec.id);
                      setCatalogPickerField(null);
                    }}
                    className={`flex min-h-[56px] w-full items-center justify-between rounded-2xl border px-4 py-2.5 text-left transition-colors ${
                      isSelected
                        ? 'border-[#0F52BA] bg-[#0F52BA]/8 dark:border-[#60A5FA] dark:bg-[#60A5FA]/10'
                        : 'border-slate-200/80 hover:bg-slate-50 dark:border-slate-800 dark:hover:bg-slate-800/60'
                    }`}
                  >
                    <div>
                      <div className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                        {sec.name}
                      </div>
                      <div className="text-xs text-slate-500 dark:text-slate-400">
                        {sec.material} · A = {sec.areaCm2} cm² · Iy = {sec.inertiaCm4} cm⁴
                      </div>
                    </div>
                    {isSelected && (
                      <Check className="h-5 w-5 shrink-0 text-[#0F52BA] dark:text-[#60A5FA]" />
                    )}
                  </button>
                );
              })}
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

interface SchemaFieldRowProps {
  field: SchemaField;
  state: { value: unknown; isMixed: boolean };
  onChange: (val: unknown) => void;
  onOpenCatalog: () => void;
}

const SchemaFieldRow: React.FC<SchemaFieldRowProps> = ({
  field,
  state,
  onChange,
  onOpenCatalog,
}) => {
  const { value, isMixed } = state;

  if (field.kind === 'readonly') {
    return (
      <div className="flex min-h-[48px] items-center justify-between py-2.5">
        <span className="text-xs font-medium text-slate-500 dark:text-slate-400">
          {field.label}
        </span>
        <span className="font-mono text-sm font-medium tabular-nums text-slate-800 dark:text-slate-200">
          {isMixed ? 'Karışık' : `#${String(value ?? '')}`}
        </span>
      </div>
    );
  }

  if (field.kind === 'boolean') {
    const checked = !isMixed && Boolean(value);
    return (
      <label className="flex min-h-[52px] cursor-pointer items-center justify-between py-2.5">
        <span className="text-sm font-medium text-slate-800 dark:text-slate-200">
          {field.label}
        </span>
        <button
          type="button"
          role="switch"
          aria-checked={checked}
          onClick={() => onChange(!checked)}
          className={`relative inline-flex h-8 w-13 shrink-0 items-center rounded-full border-2 transition-colors ${
            checked
              ? 'border-[#0F52BA] bg-[#0F52BA] dark:border-[#2563EB] dark:bg-[#2563EB]'
              : 'border-slate-300 bg-slate-200 dark:border-slate-600 dark:bg-slate-700'
          }`}
        >
          <span
            className={`inline-block h-5 w-5 transform rounded-full bg-white shadow-sm transition-transform ${
              checked ? 'translate-x-6' : 'translate-x-1'
            }`}
          />
        </button>
      </label>
    );
  }

  if (field.kind === 'section_catalog') {
    const profile = SECTION_CATALOG.find((s) => s.id === value);
    return (
      <div className="py-2.5">
        <span className="mb-1.5 block text-xs font-medium text-slate-500 dark:text-slate-400">
          {field.label}
        </span>
        <button
          type="button"
          onClick={onOpenCatalog}
          className="flex min-h-[48px] w-full items-center justify-between rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2 text-left transition-colors hover:border-[#0F52BA] dark:border-slate-700 dark:bg-[#1A222E] dark:hover:border-[#60A5FA]"
        >
          <div>
            <div className="text-sm font-medium text-slate-900 dark:text-slate-100">
              {isMixed ? 'Karışık kesitler' : profile?.name ?? String(value ?? 'Seç')}
            </div>
            {profile && !isMixed && (
              <div className="text-[11px] text-slate-500 dark:text-slate-400">
                {profile.material} · A={profile.areaCm2} cm²
              </div>
            )}
          </div>
          <ChevronDown className="h-4 w-4 text-slate-400" />
        </button>
      </div>
    );
  }

  if (field.kind === 'color') {
    const hex = typeof value === 'string' ? value : '#0F52BA';
    return (
      <div className="py-3">
        <div className="mb-2 flex items-center justify-between">
          <span className="text-xs font-medium text-slate-500 dark:text-slate-400">
            {field.label}
          </span>
          <span className="font-mono text-xs text-slate-600 dark:text-slate-300">
            {isMixed ? 'Karışık' : hex.toUpperCase()}
          </span>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {COLOR_PRESETS.map((preset) => (
            <button
              key={preset}
              type="button"
              onClick={() => onChange(preset)}
              aria-label={`Renk ${preset}`}
              className={`h-9 w-9 rounded-full border-2 transition-transform active:scale-95 ${
                !isMixed && hex.toLowerCase() === preset.toLowerCase()
                  ? 'border-slate-900 scale-105 dark:border-white'
                  : 'border-transparent'
              }`}
              style={{ backgroundColor: preset }}
            />
          ))}
          <label className="relative flex h-9 cursor-pointer items-center gap-1.5 rounded-xl border border-slate-200 bg-slate-50 px-2.5 text-xs font-medium text-slate-700 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200">
            <input
              type="color"
              value={hex}
              onChange={(e) => onChange(e.target.value)}
              className="h-5 w-5 cursor-pointer border-0 bg-transparent p-0"
            />
            <span>Özel</span>
          </label>
        </div>
      </div>
    );
  }

  if (field.kind === 'select') {
    return (
      <div className="py-2.5">
        <label className="mb-1.5 block text-xs font-medium text-slate-500 dark:text-slate-400">
          {field.label}
        </label>
        <select
          value={isMixed ? '' : String(value ?? '')}
          onChange={(e) => onChange(e.target.value)}
          className="min-h-[46px] w-full rounded-xl border border-slate-200 bg-slate-50 px-3 text-sm font-medium text-slate-900 focus:border-[#0F52BA] focus:bg-white focus:outline-none dark:border-slate-700 dark:bg-[#1A222E] dark:text-slate-100 dark:focus:border-[#60A5FA]"
        >
          {isMixed && (
            <option value="" disabled>
              Karışık değer
            </option>
          )}
          {(field.options ?? []).map((opt) => (
            <option key={opt} value={opt}>
              {opt}
            </option>
          ))}
        </select>
      </div>
    );
  }

  if (field.kind === 'number') {
    const numVal = isMixed ? '' : Number(value ?? 0);
    const step = field.step ?? 1;
    return (
      <div className="py-2.5">
        <div className="mb-1.5 flex items-center justify-between">
          <label className="text-xs font-medium text-slate-500 dark:text-slate-400">
            {field.label}
          </label>
          {field.unit && (
            <span className="font-mono text-[11px] text-slate-400 dark:text-slate-500">
              {field.unit}
            </span>
          )}
        </div>
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => {
              const base = typeof numVal === 'number' ? numVal : 0;
              const next = Number((base - step).toFixed(2));
              if (field.min !== undefined && next < field.min) return;
              onChange(next);
            }}
            aria-label={`${field.label} azalt`}
            className="flex min-h-[44px] min-w-[44px] items-center justify-center rounded-xl border border-slate-200 bg-slate-50 text-base font-medium text-slate-700 hover:bg-slate-100 dark:border-slate-700 dark:bg-[#1A222E] dark:text-slate-200 dark:hover:bg-slate-800"
          >
            −
          </button>
          <input
            type="number"
            step={step}
            min={field.min}
            max={field.max}
            value={numVal}
            placeholder={isMixed ? 'Karışık' : undefined}
            onChange={(e) => {
              const parsed = parseFloat(e.target.value);
              if (!Number.isNaN(parsed)) {
                onChange(parsed);
              }
            }}
            className="min-h-[44px] w-full rounded-xl border border-slate-200 bg-slate-50 px-3 text-center font-mono text-sm font-medium tabular-nums text-slate-900 focus:border-[#0F52BA] focus:bg-white focus:outline-none dark:border-slate-700 dark:bg-[#1A222E] dark:text-slate-100 dark:focus:border-[#60A5FA]"
          />
          <button
            type="button"
            onClick={() => {
              const base = typeof numVal === 'number' ? numVal : 0;
              const next = Number((base + step).toFixed(2));
              if (field.max !== undefined && next > field.max) return;
              onChange(next);
            }}
            aria-label={`${field.label} artır`}
            className="flex min-h-[44px] min-w-[44px] items-center justify-center rounded-xl border border-slate-200 bg-slate-50 text-base font-medium text-slate-700 hover:bg-slate-100 dark:border-slate-700 dark:bg-[#1A222E] dark:text-slate-200 dark:hover:bg-slate-800"
          >
            +
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="py-2.5">
      <label className="mb-1.5 block text-xs font-medium text-slate-500 dark:text-slate-400">
        {field.label}
      </label>
      <input
        type="text"
        value={isMixed ? '' : String(value ?? '')}
        placeholder={isMixed ? 'Karışık değer' : undefined}
        onChange={(e) => onChange(e.target.value)}
        className="min-h-[44px] w-full rounded-xl border border-slate-200 bg-slate-50 px-3 text-sm text-slate-900 focus:border-[#0F52BA] focus:bg-white focus:outline-none dark:border-slate-700 dark:bg-[#1A222E] dark:text-slate-100 dark:focus:border-[#60A5FA]"
      />
    </div>
  );
};
