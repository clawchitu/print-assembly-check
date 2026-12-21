// 选中一个动作、展开一条问题以后，3D 里摆哪些件、什么颜色、标哪里。
import { type Issue, type Model, forHumans, partLabel } from './model';
import { entryLayer, fitText, playText } from './detail';
import { type Finish, INTERIM_EXPLODE, INTERIM_FINISH } from './interim';
import type { RawStep, Vec3 } from './types';

export type Role = 'plain' | 'new' | 'fail' | 'blocker' | 'ok';

export interface ScenePart {
  name: string;
  label: string;
  mesh: string;
  closed: boolean;
  finish: Finish;
  role: Role;
  /** 相对装好位置的偏移 */
  offset: Vec3;
  /** 播放时从哪里进来；null：引擎没给方向，原地淡入 */
  from: Vec3 | null;
  /** 这个动作新装的 */
  isNew: boolean;
  /** 「拆开看」时挪开多远；这一步以前就装好的不动 */
  explode: Vec3;
}

export interface Label {
  at: Vec3;
  lines: string[];
  tone: 'bad' | 'ink';
  /** 有它就画成两点之间的尺寸线 */
  to?: Vec3;
}

export interface SceneSpec {
  parts: ScenePart[];
  labels: Label[];
  /** 这一步的销轴，切面过它 */
  axis: { point: Vec3; dir: Vec3 } | null;
  /** 该画却没有模型的件 */
  missing: string[];
}

const add = (a: Vec3, b: Vec3, k = 1): Vec3 => [a[0] + b[0] * k, a[1] + b[1] * k, a[2] + b[2] * k];
const mid = (a: Vec3, b: Vec3): Vec3 => [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2, (a[2] + b[2]) / 2];

export function buildScene(m: Model, step: number, actionN: number, focus: Issue | null): SceneSpec {
  const { assembly, meshes } = m.bundle;
  const actions = m.actions.filter((a) => a.step === step);
  const action = actions.find((a) => a.n === actionN) ?? actions[0];
  // 切面过当前动作的轴；这个动作没有轴，就用后面最近要压的那根
  const axis = (action?.raw.axis ?? actions.find((a) => a.n > actionN && a.raw.axis)?.raw.axis ?? actions.findLast((a) => a.raw.axis)?.raw.axis) ?? null;
  if (!action) return { parts: [], labels: [], axis: null, missing: [] };

  // 到这个动作为止装上了哪些件
  const present: string[] = [];
  for (const s of assembly.steps) {
    const names = s.action === 'state' ? (s.installed ?? []) : s.part && s.action !== 'hold' ? [s.part, ...(s.with ?? [])] : [];
    for (const n of names) if (!present.includes(n)) present.push(n);
    if (s.id === action.raw.id) break;
  }

  const own = m.issues.filter((i) => i.raw.step === action.raw.id);
  const roles = new Map<string, Role>();
  for (const i of own) {
    if (i.status !== 'fail') continue;
    for (const p of i.raw.where?.parts ?? []) roles.set(p, 'blocker');
  }
  const main = action.raw.part;
  if (main) {
    roles.set(
      main,
      action.status === 'fail' ? 'fail'
      : action.raw.action === 'place' ? 'new'
      : action.status === 'pass' ? 'ok'
      : action.raw.action === 'insert' ? 'new' : 'plain',
    );
  }

  const stepParts = new Set(actions.map((a) => a.raw.part));
  const stuck = stuckOffset(own, action.raw, focus);
  const missing: string[] = [];
  const parts: ScenePart[] = [];
  for (const name of present) {
    const mesh = meshes[name];
    if (!mesh) {
      missing.push(partLabel(m.bundle, name));
      continue;
    }
    const isNew = name === main && action.raw.action !== 'hold';
    const dir = action.raw.axis?.dir;
    parts.push({
      name,
      label: partLabel(m.bundle, name),
      mesh: mesh.file,
      closed: mesh.closed !== false,
      finish: INTERIM_FINISH[name] ?? kindFinish(assembly.parts[name]?.kind),
      role: roles.get(name) ?? 'plain',
      offset: isNew ? stuck : [0, 0, 0],
      from: isNew && dir ? add([0, 0, 0], dir, -(action.raw.approach_mm ?? 20)) : null,
      isNew,
      explode: stepParts.has(name) ? (INTERIM_EXPLODE[name] ?? [0, 0, 0]) : [0, 0, 0],
    });
  }
  return { parts, labels: focus ? labelsOf(m, focus) : [], axis, missing };
}

const kindFinish = (kind?: string): Finish => (kind === 'printed' ? 'printed' : kind === 'standard' ? 'steel' : 'bought');

/** 半路被挡住的件停在被挡的地方，不能画成已经装到位。看拆卸和配合时除外：那几项说的就是装到位以后。 */
function stuckOffset(own: Issue[], step: RawStep, focus: Issue | null): Vec3 {
  const contact = own.find((i) => i.check === 'path' && i.status === 'fail')?.raw.details?.first_contact;
  if (!contact || !step.axis || typeof contact.remaining_mm !== 'number') return [0, 0, 0];
  if (focus && ['removal', 'press', 'fits'].includes(focus.check)) return [0, 0, 0];
  return add([0, 0, 0], step.axis.dir, -contact.remaining_mm);
}

/** 牌子上分两行：冒号前后，没有冒号就在第一个逗号断。数和单位不拆开 */
function twoLines(text: string): string[] {
  const at = text.search(/：/) >= 0 ? text.search(/：/) : text.search(/，/);
  return (at < 0 ? [text] : [text.slice(0, at), text.slice(at + 1)]).map((t) => t.replace(/(\d) mm/g, '$1\u00a0mm'));
}

/** 这一条问题在 3D 上标哪里。不通过的用引擎给的点；通过和未查的它不给，按说明里的孔标。 */
export function labelsOf(m: Model, issue: Issue): Label[] {
  const tone = issue.status === 'fail' ? 'bad' : 'ink';
  if (issue.raw.anchors?.length) {
    // 一条里有几层时，引擎只给出问题的那几处写对应哪个数
    const some = issue.raw.anchors.some((a) => a.measurement);
    return issue.raw.anchors.map((a) => ({ at: a.at, ...(a.to && { to: a.to }), lines: twoLines(forHumans(m.bundle, a.text)), tone: some && !a.measurement ? 'ink' : tone }));
  }

  const d = issue.raw.details ?? {};
  const { assembly } = m.bundle;
  const hole = (id: string) => assembly.holes?.find((h) => h.id === id);

  if (issue.check === 'locating') {
    const h = hole(d.holes?.[0]?.hole);
    if (!h || !d.play) return [];
    const at = mid(h.from, h.to);
    const label = partLabel(m.bundle, h.part);
    return [
      { at, lines: [label, `不扶${issue.status === 'fail' ? '能' : '最多'}跑 ${playText(d.play)}`], tone },
      { at, lines: [`孔只容许偏 ${Number(d.holes[0].allowed_mm).toFixed(2)} mm`], tone },
    ];
  }

  if (issue.check === 'entry') {
    return (d.layers ?? []).flatMap((l: any): Label[] => {
      const h = hole(l.hole);
      if (!h) return [];
      const name = `${h.label}孔入口`;
      const { seen, off, why } = entryLayer(m, l);
      if (seen) return [{ at: h.from, lines: [name, '看得见'], tone: 'ink' }];
      const bad = l.status === 'fail';
      if (off === null) return [{ at: h.from, lines: [name, why], tone: bad ? 'bad' : 'ink' }];
      const blind = l.guide ? '看不见，没有导向' : '看不见';
      return [{ at: h.from, lines: [name, bad ? `${blind}，会偏 ${off}` : blind], tone: bad ? 'bad' : 'ink' }];
    });
  }

  if (issue.check === 'fits' || issue.check === 'holes') {
    const list = issue.check === 'fits' ? d.layers : d.holes;
    return (list ?? []).flatMap((l: any): Label[] => {
      const h = hole(l.hole);
      if (!h) return [];
      const bad = !!l.problems?.length;
      const text =
        issue.check === 'fits' ? `${h.label}孔 Ø${Number(l.diameter).toFixed(2)}，${fitText(l)}`
        : bad ? `${h.label}孔：${forHumans(m.bundle, l.problems[0]).replace(/^孔(?=偏|离|只)/, '')}` : `${h.label}孔`;
      return [{ at: mid(h.from, h.to), lines: [text], tone: bad ? 'bad' : 'ink' }];
    });
  }

  return [];
}
