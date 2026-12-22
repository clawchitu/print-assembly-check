// 选中一个动作、展开一条问题以后，3D 里摆哪些件、什么颜色、标哪里。
import { type Action, type Issue, type Model, failText, forHumans, partLabel, slight } from './model';
import { cutOut } from './cut';
import { callAll, callIt, fastenerOf } from './fastener';
import { entryLayer, fitText, playText } from './detail';
import { type Finish, INTERIM_EXPLODE, interimFinish } from './interim';
import { lotBase, lotsOf } from './lots';
import type { Pose, RawStep, Vec3 } from './types';

/** along：跟着关节转的；dim：和这一处无关，淡下去 */
export type Role = 'plain' | 'new' | 'fail' | 'blocker' | 'ok' | 'along' | 'dim';

export interface ScenePart {
  name: string;
  label: string;
  mesh: string;
  closed: boolean;
  finish: Finish;
  role: Role;
  /** 展开的那条没查或通过的说的就是它：描一圈虚线，不上颜色 */
  about: boolean;
  /** 相对装好位置的偏移 */
  offset: Vec3;
  /** 件自己转过、挪过时的姿态（拼装页）；报告里的件都画在装好的位置，没有这一项 */
  pose?: Pose;
  /** 剖面开着也不切它（拼装页里和这一处无关的件） */
  whole?: boolean;
  /** 播放时从哪里进来，和 offset 一样是相对的；null：引擎没给方向，原地淡入 */
  from: Vec3 | null;
  /** 这个动作新装的 */
  isNew: boolean;
  /** 「拆开看」时挪开多远；这一步以前就装好的不动 */
  explode: Vec3;
}

export interface Label {
  at: Vec3;
  lines: string[];
  tone: 'bad' | 'bad slight' | 'ink';
  /** 有它就画成两点之间的尺寸线 */
  to?: Vec3;
}

export interface SceneSpec {
  parts: ScenePart[];
  labels: Label[];
  /** 切面过这根轴线。of：是谁的（销、螺丝、铜螺母），说不出就没有 */
  axis: { point: Vec3; dir: Vec3; of?: string } | null;
  /** 切面离开销轴、朝镜头让了多少毫米，让标出来的地方露得出来 */
  out: number;
  /** 该画却没有模型的件 */
  missing: string[];
  /** 镜头对着哪几个件；空的就是看全部 */
  frame: string[];
}

const add = (a: Vec3, b: Vec3, k = 1): Vec3 => [a[0] + b[0] * k, a[1] + b[1] * k, a[2] + b[2] * k];
const mid = (a: Vec3, b: Vec3): Vec3 => [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2, (a[2] + b[2]) / 2];
/** 牌子的颜色：不通过是红的，余量小轻一档 */
const toneOf = (i: Issue): Label['tone'] => (i.status !== 'fail' ? 'ink' : slight(i) ? 'bad slight' : 'bad');
const HOME: Vec3 = [0, 0, 0];

/** 装进来的方向：销沿轴，别的件按说明写的「从哪边放」。都没写就是没有，不编 */
const wayOf = (s: RawStep): { dir: Vec3; far: number } | null =>
  s.axis ? { dir: s.axis.dir, far: s.approach_mm ?? 20 } : s.path ? { dir: s.path.dir, far: s.path.approach_mm } : null;

/** 齿轮和估的尺寸，引擎是等整套装完再算的，不只看这个动作做完的样子 */
const seenWhole = (i: Issue) => i.check === 'stackup' || i.check === 'float' || i.check === 'mesh';

/** 数里提到、但和这一条说的地方无关的件：一写就是几十个 */
const ASIDE = new Set(['installed_later', 'moves_along', 'holds_both', 'tied_to_neither', 'not_a_stop', 'located_by', 'rough_stops', 'in_front', 'around']);

/** 这一条说的是哪几个件，最要紧的在前 */
export function partsOf(m: Model, i: Issue): string[] {
  const { parts, holes = [], gears = [], stackups = [] } = m.bundle.assembly;
  const out = new Set<string>();
  const put = (p: unknown) => typeof p === 'string' && Object.hasOwn(parts, p) && out.add(p);
  const id = i.raw.id.split('.').slice(1);
  const gear = i.check === 'mesh' || i.check === 'float' ? gears.find((g) => g.id === id.slice(0, -1).join('.')) : undefined;
  const stack = i.check === 'stackup' ? stackups.find((s) => s.id === id.join('.')) : undefined;
  // 这两种挂在某个动作名下，说的却不是那个动作装的件
  if (gear) [gear.a.part, gear.b.part].forEach(put);
  else if (!stack) put(i.raw.subject?.part);
  for (const p of i.raw.where?.parts ?? []) put(p);
  const look = (x: unknown): void => {
    if (typeof x === 'string') put(x);
    else if (Array.isArray(x)) x.forEach(look);
    // 模型不准、但算出来没碰着的，只是顺带一提
    else if (x && typeof x === 'object' && (x as { verdict?: string }).verdict !== 'clear') for (const [k, v] of Object.entries(x)) if (!ASIDE.has(k)) look(v);
  };
  look(i.raw.details);
  if (stack) [stack.moves, stack.relative_to].flat().forEach(put);
  if (!gear && !stack) for (const h of i.raw.subject?.holes ?? []) put(holes.find((x) => String(x.id) === h)?.part);
  if (!out.size) {
    const step = m.actions.find((a) => a.raw.id === i.raw.step)?.raw;
    [step?.part, step?.to, step?.sub && lotBase(m.bundle.assembly, step.sub)].forEach(put);
  }
  return [...out];
}

/** focus：展开的那一条，或者原因一样的一组 */
export function buildScene(m: Model, step: number, actionN: number, focus: Issue | Issue[] | null): SceneSpec {
  const { assembly, meshes } = m.bundle;
  const actions = m.actions.filter((a) => a.step === step);
  const action = actions.find((a) => a.n === actionN) ?? actions[0];
  if (!action) return { parts: [], labels: [], axis: null, out: 0, missing: [], frame: [] };
  const raw = action.raw;
  const items = focus ? [focus].flat() : [];
  const one = items.length === 1 ? items[0] : null;
  const whole = items.some(seenWhole);

  // 分开装的几摊各画各的，和引擎查的时候一样
  const lots = lotsOf(assembly);
  const { brings } = lots.at.get(raw.id)!;
  // 一组里的几条可能在不同的几摊上：说到的都画出来，牌子不能指着没画的件
  const doing = [raw, ...items.map((i) => m.actions.find((a) => a.raw.id === i.raw.step)?.raw)].flatMap((s) => (s ? [lots.at.get(s.id)!] : []));
  const present = whole ? lots.end : [...new Set(doing.flatMap((l) => [...l.there, ...l.brings]))];

  const own = items.length && whole ? items : m.issues.filter((i) => i.raw.step === raw.id && !seenWhole(i));
  const roles = new Map<string, Role>();
  for (const i of own) {
    if (i.status !== 'fail') continue;
    for (const p of i.raw.where?.parts ?? []) roles.set(p, 'blocker');
  }
  // 先擦到的可能是个不准的模型，引擎不算它挡住：停在哪、哪个标红，都照真正挡住的那一对
  const route = own.find((i) => i.check === 'path' && i.status === 'fail')?.raw.details;
  const contact = route?.blocked_by ?? route?.first_contact;
  const main = raw.part;
  if (main && !whole) {
    roles.set(
      main,
      action.status === 'fail' ? 'fail'
      : raw.action === 'place' ? 'new'
      : action.status === 'pass' ? 'ok'
      : raw.action === 'insert' ? 'new' : 'plain',
    );
  }
  // 跟着螺丝的垫片、并进来的一摊：整摊都是新装的，出问题的只有引擎点名的那个件
  if (!whole) for (const p of brings) if (p !== main) roles.set(p, contact?.of === p ? 'fail' : (roles.get(p) ?? 'new'));

  const about = new Set(items.filter((i) => i.status !== 'fail').flatMap((i) => partsOf(m, i)));
  const stuck = whole ? HOME : stuckOffset(contact, raw, one);
  const way = wayOf(raw);
  // 「拆开看」：这一步里装上的件，各自朝来的方向退回去
  const back = new Map<string, Vec3>();
  for (const a of actions) {
    const w = wayOf(a.raw);
    for (const p of lots.at.get(a.raw.id)!.brings) back.set(p, INTERIM_EXPLODE[p] ?? (w ? add(HOME, w.dir, -Math.min(w.far, 40)) : HOME));
  }

  const missing: string[] = [];
  const parts: ScenePart[] = [];
  for (const name of present) {
    const mesh = meshes[name];
    if (!mesh) {
      missing.push(partLabel(m.bundle, name));
      continue;
    }
    const isNew = !whole && brings.includes(name);
    parts.push({
      name,
      label: partLabel(m.bundle, name),
      mesh: mesh.file,
      closed: mesh.closed !== false,
      finish: interimFinish(name) ?? kindFinish(assembly.parts[name]?.kind),
      role: roles.get(name) ?? 'plain',
      about: about.has(name),
      offset: isNew ? stuck : HOME,
      from: isNew && way ? add(HOME, way.dir, -way.far) : null,
      isNew,
      explode: back.get(name) ?? HOME,
    });
  }
  const holeParts = (ids: string[] = []) => ids.flatMap((id) => assembly.holes?.find((h) => String(h.id) === id)?.part ?? []);
  const frame = items.length ? items.flatMap((i) => partsOf(m, i)) : [...brings, ...holeParts(raw.through), ...holeParts(raw.for_holes), ...(raw.located_by ?? []), ...[raw.part, raw.to].filter((p) => p !== undefined)];
  // 停在半路的件，牌子跟着它走，不指它该到的那个空地方
  const off = (p: string): Vec3 => (!whole && brings.includes(p) ? stuck : HOME);
  const labels = one ? labelsOf(m, one, off) : groupLabels(m, items, off);
  const axis = axisOf(m, action, actions, whole ? items : []);
  const seen = [...new Set(frame)].filter((p) => present.includes(p));
  const boxes = (seen.length ? seen : present).flatMap((p) => (meshes[p]?.box ? [meshes[p].box.map((v) => add(v, off(p))) as [Vec3, Vec3]] : []));
  const out = axis && labels.length && boxes.length ? cutOut(axis, labels.flatMap((l) => (l.to ? [l.at, l.to] : [l.at])), boxes) : 0;
  return { parts, labels, axis, out, missing, frame: seen };
}

/** 整套装完的样子，总览用 */
export function wholeScene(m: Model): SceneSpec {
  const { assembly, meshes } = m.bundle;
  const end = lotsOf(assembly).end;
  const parts = end.flatMap((name): ScenePart[] => {
    const mesh = meshes[name];
    if (!mesh) return [];
    return [{ name, label: partLabel(m.bundle, name), mesh: mesh.file, closed: mesh.closed !== false, finish: interimFinish(name) ?? kindFinish(assembly.parts[name]?.kind), role: 'plain', about: false, offset: HOME, from: null, isNew: false, explode: HOME }];
  });
  return { parts, labels: [], axis: null, out: 0, missing: end.filter((p) => !meshes[p]).map((p) => partLabel(m.bundle, p)), frame: [] };
}

/** 画面的说明：和引擎剖面图的标题一个说法 */
export const cutText = ({ axis, out }: SceneSpec) => (!axis ? '' : out ? '，剖开到标出来的地方' : `，沿${axis.of ? `${axis.of}的` : ''}轴线剖开`);

const centerOf = (m: Model, part?: string): Vec3 | null => {
  const box = part === undefined ? undefined : m.bundle.meshes[part]?.box;
  return box ? mid(box[0], box[1]) : null;
};

/** 切面过哪里：当前动作的轴，没有就用后面最近要压的那根。整步都没有轴的，过装进来的那个件的中间 */
function axisOf(m: Model, action: Action, actions: Action[], whole: Issue[]): SceneSpec['axis'] {
  const { raw } = action;
  if (whole.length) {
    const point = whole[0].raw.anchors?.[0]?.at ?? centerOf(m, partsOf(m, whole[0])[0]);
    return point ? { point, dir: wayOf(raw)?.dir ?? [0, 0, 1] } : null;
  }
  if (!raw.axis && raw.port) return { point: raw.port.point, dir: raw.port.dir };
  const by = raw.axis ? raw : (actions.find((a) => a.n > action.n && a.raw.axis) ?? actions.findLast((a) => a.raw.axis))?.raw;
  if (by?.axis) return { ...by.axis, ...(by.action === 'insert' && { of: fastenerOf(m.bundle.assembly, by) ?? '销' }) };
  const point = centerOf(m, raw.part ?? (raw.sub && lotBase(m.bundle.assembly, raw.sub)) ?? undefined);
  return point && raw.path ? { point, dir: raw.path.dir } : null;
}

const kindFinish = (kind?: string): Finish => (kind === 'printed' ? 'printed' : kind === 'standard' ? 'steel' : 'bought');

/** 半路被挡住的件停在被挡的地方，不能画成已经装到位。看拆卸、配合、到位后碰不碰时除外：那几项说的就是装到位以后。 */
function stuckOffset(contact: { remaining_mm?: unknown } | undefined, step: RawStep, focus: Issue | null): Vec3 {
  const way = wayOf(step);
  if (!contact || !way || typeof contact.remaining_mm !== 'number') return HOME;
  if (focus && ['removal', 'press', 'fits', 'final_clear'].includes(focus.check)) return HOME;
  return add(HOME, way.dir, -contact.remaining_mm);
}

/** 牌子上分两行：冒号前后，没有冒号就在第一个逗号断。数和单位不拆开 */
function twoLines(text: string): string[] {
  const at = text.search(/：/) >= 0 ? text.search(/：/) : text.search(/，/);
  return (at < 0 ? [text] : [text.slice(0, at), text.slice(at + 1)]).map((t) => t.replace(/(\d) mm/g, '$1\u00a0mm'));
}

/** 这一条问题在 3D 上标哪里。不通过的用引擎给的点；通过和未查的它不给，按说明里的孔标。 */
export function labelsOf(m: Model, issue: Issue, off: (part: string) => Vec3 = () => HOME): Label[] {
  const { assembly } = m.bundle;
  const kind = fastenerOf(assembly, m.actions.find((a) => a.raw.id === issue.raw.step)?.raw);
  const tone = toneOf(issue);
  if (issue.raw.anchors?.length) {
    // 先换叫法再分行：分行会动名字里的空格和标点，就认不出来了
    // 一条里有几层时，引擎只给出问题的那几处写对应哪个数
    const some = issue.raw.anchors.some((a) => a.measurement);
    return issue.raw.anchors.map((a) => ({ at: a.at, ...(a.to && { to: a.to }), lines: twoLines(callIt(assembly, kind, forHumans(m.bundle, a.text))), tone: some && !a.measurement ? 'ink' : tone }));
  }
  return callAll(assembly, kind, labelsRaw(m, issue, off));
}
function labelsRaw(m: Model, issue: Issue, off: (part: string) => Vec3): Label[] {
  const tone = toneOf(issue);

  const plain = pointAt(m, issue, off);
  // 没查的，引擎没给位置：只指着说的那个件，不拿说明里的孔当成查出来的地方
  if (issue.status === 'unchecked') return plain;

  const d = issue.raw.details ?? {};
  const { assembly } = m.bundle;
  const hole = (id: string) => assembly.holes?.find((h) => h.id === id);

  if (issue.check === 'locating') {
    const h = hole(d.holes?.[0]?.hole);
    if (!h || !d.play) return plain;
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

  return plain;
}

/** 牌子指着一个件：销和螺丝指头上，插头指插口，别的指中间 */
function pointAt(m: Model, issue: Issue, off: (part: string) => Vec3): Label[] {
  const step = m.actions.find((a) => a.raw.id === issue.raw.step)?.raw;
  const said = issue.status === 'unchecked' ? '没查，引擎没给位置' : issue.category ? failText(issue) : '这一项没问题';
  const tone = toneOf(issue);
  if (step?.port && !seenWhole(issue)) return [{ at: step.port.point, lines: ['插口', said], tone }];
  const part = partsOf(m, issue).find((p) => m.bundle.meshes[p]?.box);
  const at = part && spotOn(m, part, step);
  return at ? [{ at: add(at, off(part)), lines: [partLabel(m.bundle, part), said], tone }] : [];
}

function spotOn(m: Model, part: string, step?: RawStep): Vec3 | null {
  const c = centerOf(m, part);
  if (!c || !step?.axis || step.part !== part) return c;
  const [lo, hi] = m.bundle.meshes[part].box!;
  const { dir } = step.axis;
  const half = dir.reduce((sum, d, i) => sum + (Math.abs(d) * (hi[i] - lo[i])) / 2, 0) / Math.hypot(...dir);
  return add(c, dir, -half / Math.hypot(...dir));
}

/** 原因一样的一组：每个件指一次，最多三个，多的写在最后一块牌子上 */
const MOST = 3;
function groupLabels(m: Model, items: Issue[], off: (part: string) => Vec3): Label[] {
  const first = new Map<string, Label>();
  for (const i of items) for (const l of pointAt(m, i, off)) if (!first.has(l.lines[0])) first.set(l.lines[0], { ...l, lines: [l.lines[0], '没查'] });
  const all = [...first.values()];
  return all.slice(0, MOST).map((l, k) => (k === MOST - 1 && all.length > MOST ? { ...l, lines: [l.lines[0], `没查，还有 ${all.length - MOST} 个件一样`] } : l));
}
