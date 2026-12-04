import { CadElement, ElementType, ParsedFilter } from '../types/cad';

export function _unique_id(el: CadElement | null | undefined): number {
  return el ? el.unique_id : -1;
}

export function _element_label(el: CadElement): string {
  return el.label || `#${el.unique_id}`;
}

/**
 * Mirrors _parse_filter(flt) from window.py:
 *   "n123"     -> textHint: "n123"
 *   "node:n12" -> typeHint: "node", textHint: "n12"
 *   "#123"     -> idHint: 123
 *   "frame:"   -> typeHint: "frame", textHint: ""
 */
export function _parse_filter(raw: string): ParsedFilter {
  const flt = (raw || '').trim().toLowerCase();
  if (!flt) {
    return { typeHint: null, idHint: null, textHint: '' };
  }

  if (flt.startsWith('#')) {
    const num = Number.parseInt(flt.slice(1), 10);
    if (!Number.isNaN(num)) {
      return { typeHint: null, idHint: num, textHint: '' };
    }
  }

  const colonIdx = flt.indexOf(':');
  if (colonIdx > 0) {
    const typeHint = flt.slice(0, colonIdx).trim();
    const rest = flt.slice(colonIdx + 1).trim();
    if (rest.startsWith('#')) {
      const num = Number.parseInt(rest.slice(1), 10);
      return {
        typeHint,
        idHint: Number.isNaN(num) ? null : num,
        textHint: Number.isNaN(num) ? rest : '',
      };
    }
    return { typeHint, idHint: null, textHint: rest };
  }

  return { typeHint: null, idHint: null, textHint: flt };
}

export function _matches(
  el: CadElement,
  typeName: string,
  textHint: string,
  idHint: number | null
): boolean {
  if (idHint !== null) {
    return el.unique_id === idHint;
  }
  if (!textHint) {
    return true;
  }
  const haystack = `${el.label} #${el.unique_id} ${el.layer} ${typeName}`.toLowerCase();
  return haystack.includes(textHint);
}

const GROUP_ORDER: ElementType[] = ['Node', 'Frame', 'Polygon', 'Support'];

export function _scene_groups(elements: CadElement[]): Array<[ElementType, CadElement[]]> {
  const map = new Map<ElementType, CadElement[]>();
  for (const t of GROUP_ORDER) {
    map.set(t, []);
  }
  for (const el of elements) {
    const list = map.get(el.type);
    if (list) {
      list.push(el);
    }
  }
  return GROUP_ORDER.map((t) => [t, map.get(t) ?? []]);
}
