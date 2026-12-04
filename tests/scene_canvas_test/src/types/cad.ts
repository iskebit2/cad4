export type ElementType = 'Node' | 'Frame' | 'Polygon' | 'Support';

export enum PolygonType {
  SLAB = 'Slab',
  WALL = 'Wall',
  OPENING = 'Opening',
  DIAPHRAGM = 'Diaphragm',
}

export enum SupportRestraint {
  FIXED = 'Ankastre (Tx, Ty, Rz)',
  PINNED = 'Mafsallı (Tx, Ty)',
  ROLLER_X = 'Kayıcı X (Ty)',
}

export interface SectionProfile {
  id: string;
  name: string;
  material: 'Steel S275' | 'Steel S355' | 'Concrete C30/37' | 'Concrete C35/45';
  areaCm2: number;
  inertiaCm4: number;
  depthMm: number;
  widthMm: number;
}

export interface BaseCadElement {
  unique_id: number;
  label: string;
  type: ElementType;
  color: string; // Hex RGB matching color_edit3
  visible: boolean;
  layer: string;
}

export interface CadNode extends BaseCadElement {
  type: 'Node';
  x: number; // meters
  y: number; // elevation meters
  z: number; // meters
  nodalLoadKn: number;
}

export interface CadFrame extends BaseCadElement {
  type: 'Frame';
  startNodeId: number;
  endNodeId: number;
  sectionId: string;
  role: 'Kolon' | 'Kiriş' | 'Çapraz';
  distributedLoadKnM: number;
  releaseStart: boolean;
  releaseEnd: boolean;
}

export interface CadPolygon extends BaseCadElement {
  type: 'Polygon';
  nodeIds: number[];
  polygonType: PolygonType;
  thicknessMm: number;
  areaLoadKnM2: number;
  material: string;
}

export interface CadSupport extends BaseCadElement {
  type: 'Support';
  nodeId: number;
  restraint: SupportRestraint;
  springK: number;
}

export type CadElement = CadNode | CadFrame | CadPolygon | CadSupport;

export interface ParsedFilter {
  typeHint: string | null;
  idHint: number | null;
  textHint: string;
}

export type FieldKind =
  | 'text'
  | 'number'
  | 'select'
  | 'section_catalog'
  | 'color'
  | 'boolean'
  | 'readonly';

export interface SchemaField {
  key: string;
  label: string;
  kind: FieldKind;
  unit?: string;
  step?: number;
  min?: number;
  max?: number;
  options?: string[];
  description?: string;
}

export interface SchemaGroup {
  title: string;
  defaultOpen: boolean;
  fields: SchemaField[];
}
