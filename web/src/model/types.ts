// 引擎写出来的东西（pac.report/1、pac.assembly/1）。只写页面用到的字段；
// 都当成可能缺，缺了按「未查」或「没写」处理，不猜。

export type Vec3 = [number, number, number];

export interface RawItem {
  id: string;
  step: string;
  title: string;
  status: string;
  summary: string;
  details?: Record<string, any>;
  // 下面三个引擎还没给，给了就用它的
  category?: string | null;
  suggestions?: { kind: string; text: string; verified?: boolean }[];
  /** 不通过的这一条还有什么不知道（pac.report/2） */
  unknowns?: string[];
  anchors?: { at: Vec3; text: string }[];
}

export interface RawReport {
  schema: string;
  report_id?: string;
  engine?: string;
  /** pac.report/2 的版本写在这里 */
  versions?: { engine?: string; rules?: number };
  package: { name: string; source?: Record<string, unknown>; version?: { name: string; note?: string } };
  inputs?: Record<string, { file?: string; usable?: boolean; problem?: string | null }>;
  counts?: Record<string, number>;
  items: RawItem[];
  notes?: string[];
  images?: string[];
  headline?: string;
  plan?: { steps: PlanStep[] };
}

export interface PlanStep {
  n: number;
  name: string;
  desc: string;
}

export interface RawAssembly {
  parts: Record<string, { label: string; kind: string; spec?: string; sha256?: string }>;
  standard_parts?: Record<string, { label?: string; length?: Quantity; diameter?: Quantity }>;
  tools?: Record<string, { label?: string; diameter?: Quantity; reach?: Quantity }>;
  fit_rules?: Record<string, number>;
  /** name 是引擎在句子里用的叫法：没写 label 就是编号 */
  holes?: { id: string; part: string; label: string; name?: string; from: Vec3; to: Vec3; fit?: string; diameter?: Quantity; purpose?: string }[];
  steps: RawStep[];
}

export interface Quantity {
  value: number;
  source?: string;
  range?: [number, number];
}

export interface RawStep {
  id: string;
  action: string;
  part?: string;
  title: string;
  installed?: string[];
  axis?: { point: Vec3; dir: Vec3 };
  approach_mm?: number;
  through?: string[];
  for_holes?: string[];
}

/** 零件名 → 网格文件。没有的零件不画。 */
export type MeshMap = Record<string, { file: string; step?: string; closed?: boolean; box?: [Vec3, Vec3] }>;

export interface Bundle {
  id: string;
  report: RawReport;
  assembly: RawAssembly;
  meshes: MeshMap;
  /** 样例表里的版本名；按编号打开的没有 */
  version?: { name: string; note?: string };
}
