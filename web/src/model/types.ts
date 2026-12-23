// 引擎写出来的东西（pac.report/2、pac.assembly/2，字段见仓库的 docs/report-format.md）。只写页面用到的字段；
// 都当成可能缺，缺了按「未查」或「没写」处理，不猜。

export type Vec3 = [number, number, number];
/** 刚体变换，3 行 4 列按行写 */
export type Pose = readonly [number, number, number, number, number, number, number, number, number, number, number, number];

export interface RawItem {
  id: string;
  step: string;
  /** 属于计划里哪一步，对应 plan.steps[].id */
  plan_step?: string;
  title: string;
  status: string;
  summary: string;
  details?: Record<string, any>;
  category?: string | null;
  /** 引擎给的叫法，页面还不认识的类别照它写 */
  category_zh?: string | null;
  /** 没查的原因；查过的是 null */
  reason?: string | null;
  suggestions?: { kind: string; text: string; verified?: boolean }[];
  /** 不通过的这一条还有什么不知道 */
  unknowns?: string[];
  /** 这一条的剖面图，报告里 images 的名字 */
  images?: string[];
  /** 用到了说明里的哪些内容：holes.X、tools.X、limits、before.<动作> …… */
  depends_on?: string[];
  /** 不通过时：挡路的件、出问题的孔 */
  /** 查的是谁：哪个件，和它要穿过、对准的孔 */
  subject?: { part?: string | null; holes?: string[] } | null;
  where?: { parts?: string[]; holes?: string[] } | null;
  measurements?: { key: string; label: string; value?: number; range?: [number, number]; unit: string; source: string; at_least?: boolean }[];
  limits?: { key: string; label: string; op: string; value: number; unit: string; basis_zh?: string; looser_than_default?: boolean; measurement?: string | null }[];
  /** 出问题的点，毫米；有 to 就是一段尺寸 */
  anchors?: { at: Vec3; to?: Vec3; text: string; measurement?: string | null; part?: string | null }[];
}

export interface RawReport {
  schema: string;
  report_id?: string;
  versions?: { engine?: string; rules?: number; assembly_schema?: string };
  package: { name: string; source?: Record<string, unknown>; version?: { name: string; note?: string } };
  inputs?: Record<string, { file?: string; usable?: boolean; problem?: string | null }>;
  counts?: Record<string, number>;
  items: RawItem[];
  /** 这次检查按的要求，键和 depends_on 一样 */
  requirements?: { entries?: Record<string, any> };
  /** 要求有没有人确认过 */
  baseline?: { status: string; accepted_by?: string | null; accepted_at?: string | null; changes?: Change[] };
  fingerprints?: { baseline?: string | null };
  /** 说明里的每个动作，成组的一颗一个 */
  actions?: Record<string, {
    action: string;
    repeat_of?: string | null;
    /** 这个动作碰到的、位置靠估的尺寸定的件；动作只按画的位置查 */
    as_drawn?: { id: string; label: string; value: number; range?: [number, number] | null }[];
    /** 旁边的标准件里，说明写了尺寸、没和模型核对的 */
    not_compared?: Record<string, string[]>;
  }>;
  notes?: string[];
  images?: string[];
  /** known：装配包写没写完整计划。没写时 steps 里只有说明里有动作的那几步 */
  plan?: { known?: boolean; steps: PlanRow[] };
  verdict?: { first_line?: string; why_not_pass?: string[] };
}

export interface Change {
  ref: string;
  kind: string;
  before: unknown;
  after: unknown;
}

export interface PlanRow {
  id: string;
  name: string;
  desc?: string;
  /** 说明里属于这一步的动作 */
  actions?: string[];
  /** 这一步的一句话结论，页面照抄 */
  conclusion?: string;
  /** 为什么没查；查过的是 null */
  reason?: string | null;
}

export interface RawAssembly {
  /** 没画进来的东西。没有这一栏就是没人说过 */
  not_drawn?: { by: string; name?: string; items: { kind: string; label: string; at: string[]; note?: string }[] };
  parts: Record<string, { label: string; kind: string; spec?: string; sha256?: string }>;
  standard_parts?: Record<string, { label?: string; length?: Quantity; diameter?: Quantity }>;
  gears?: { id: string; a: { part: string }; b: { part: string } }[];
  stackups?: { id: string; label: string; moves: string | string[]; relative_to: string }[];
  tools?: Record<string, { label?: string; diameter?: Quantity; reach?: Quantity }>;
  fit_rules?: Record<string, number>;
  rules?: Record<string, number>;
  holes?: { id: string; part: string; label: string; from: Vec3; to: Vec3; fit?: string; diameter?: Quantity; purpose?: string; repeat?: string }[];
  /** 成组的螺丝：一组偏移，毫米 */
  patterns?: Record<string, Vec3[]>;
  steps: RawStep[];
}

export interface Quantity {
  value: number;
  source?: string;
  range?: [number, number];
}

export interface RawStep {
  /** 靠哪一步对位 */
  aligned_by?: string | string[] | null;
  id: string;
  action: string;
  part?: string;
  title: string;
  installed?: string[];
  axis?: { point: Vec3; dir: Vec3 };
  approach_mm?: number;
  /** 在哪一摊上做，不写是 main；并进来的是哪一摊 */
  in?: string;
  sub?: string;
  /** 从哪边放进去 */
  path?: { dir: Vec3; approach_mm: number };
  located_by?: string[];
  /** 拧它的工具 */
  tool?: string;
  /** 插插头：哪一种、插到哪个件、口在哪 */
  plug?: string;
  to?: string;
  port?: { point: Vec3; dir: Vec3 };
  through?: string[];
  /** 跟着一起装上的件，比如垫片 */
  with?: string[];
  for_holes?: string[];
  /** 按 patterns 里哪一组重复 */
  repeat?: string;
}

/** 零件名 → 网格文件。没有的零件不画。 */
export type MeshMap = Record<string, { file: string; step?: string; closed?: boolean; box?: [Vec3, Vec3] }>;

export interface Bundle {
  id: string;
  report: RawReport;
  assembly: RawAssembly;
  meshes: MeshMap;
  /** 样例表里的版本名；按编号打开的没有 */
  version?: { name: string; note?: string; fixing?: string };
  /** 在这台电脑上查的：什么时候 */
  here?: string;
}
