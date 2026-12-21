// 要求：说明里引擎没法从模型核实、要人确认一次的内容（见 docs/report-format.md「要求和基准」）。
// 这里只把报告写的换成人话，不自己判断变没变。
import { fitName } from './detail';
import { type Model, partLabel } from './model';
import type { Change } from './types';
import { SIZE_KEY, STEP_KEY, showSize } from './words';

const quote = (s: string) => `「${s}」`;
const list = (v: unknown, f: (x: string) => string) => (Array.isArray(v) && v.length ? v.map((x) => f(String(x))).join('、') : '没写');

const ACTION: Record<string, string> = { state: '开始时装好', place: '放入', insert: '插入', hold: '扶住对准' };
const KIND: Record<string, string> = { printed: '打印件', bought: '买来的件', standard: '标准件' };
const FIXED: Record<string, string> = { fixed: '固定', wobbly: '只被销或螺丝带着', loose: '没固定' };
const LIMIT: Record<string, string> = {
  tight_max_clearance: '紧配合的间隙最多', slip_max_clearance: '滑配合的间隙最多', tight_max_interference: '紧配合的过盈最多', self_tap_max_interference: '自攻螺丝的过盈最多',
};
/** 只说得出「改了」的几样：写出来是坐标和文件指纹，没人看得懂 */
const CHANGED_ONLY: Record<string, string> = {
  bore: '指的是哪一段孔', reaches: '指的是哪一段孔', ends: '孔两头通不通', beyond: '孔写了多长', at: '孔的位置',
  direction: '插入的方向', off_axis: '孔和销对不对得上', file: '零件文件', sha256: '零件文件', fixed: '怎么装上的',
};

interface Said {
  /** 说的是哪一样 */
  what: string;
  /** 每个字段：叫什么、写的是什么。没有第二项的只说得出改没改 */
  fields: Record<string, [string, ((v: any) => string)?]>;
}

function say(m: Model, ref: string, value: any): Said {
  const a = m.bundle.assembly;
  const at = ref.indexOf('.');
  const [table, id] = at < 0 ? [ref, ''] : [ref.slice(0, at), ref.slice(at + 1)];
  const part = (p: string) => quote(partLabel(m.bundle, p));
  const hole = (h: string) => quote(a.holes?.find((x) => String(x.id) === h)?.label ?? '说明里没有的孔');
  const step = a.steps.find((s) => s.id === id);
  // 表里有、只是没写名字的，和表里没有的，是两回事
  const named = (t: 'tools' | 'standard_parts', k: string, word: string) => {
    const row = a[t]?.[k];
    return row ? (row.label ? quote(row.label) : `一种没写名字的${word}`) : `一种说明里没有的${word}`;
  };
  const title = (s: string) => quote(a.steps.find((x) => x.id === s)?.title ?? '说明里没有的动作');
  const plain = (v: any) => (v === null || v === undefined || v === '' ? '没写' : String(v));
  const fixed = Object.fromEntries(Object.entries(CHANGED_ONLY).map(([k, w]): [string, [string]] => [k, [w]]));

  // 拿掉了的动作，名字找不到，用它装的零件叫它
  const gone = (m.agreed.changes.find((c) => c.ref === `steps.${id}`)?.before as { part?: string } | null | undefined)?.part;

  switch (table) {
    case 'plan':
      return { what: '步骤总表', fields: {} };
    case 'limits':
      return { what: '配合松紧的界限', fields: Object.fromEntries(Object.entries(LIMIT).map(([k, w]) => [k, [w, (v: any) => `${plain(v)} mm`]])) };
    case 'steps':
      return {
        what: step ? (step.action === 'state' ? '开始时装着的件' : `动作${quote(step.title)}`) : value?.part ? `装${part(value.part)}的一个动作` : '一个动作',
        fields: {
          ...fixed,
          action: [STEP_KEY.action, (v) => ACTION[v] ?? plain(v)],
          part: [STEP_KEY.part, (v) => (v ? part(v) : '没写')],
          installed: ['开始时装着', (v) => list(v, part)],
          through: [STEP_KEY.through, (v) => list(v, hole)],
          for_holes: [STEP_KEY.for_holes, (v) => list(v, hole)],
          aligned_by: [STEP_KEY.aligned_by, (v) => list(v, title)],
          removal_tool: [STEP_KEY.removal_tool, (v) => (v ? named('tools', v, '工具') : '没写')],
          secured_by: [STEP_KEY.secured_by, plain],
          approach_mm: [STEP_KEY.approach_mm, (v) => `${plain(v)} mm`],
        },
      };
    case 'before':
      return {
        what: `${step ? `做${quote(step.title)}` : gone ? `做装${part(gone)}的那个动作` : '做一个动作'}之前，哪些件固定着`,
        fields: Object.fromEntries(Object.keys(a.parts).map((p) => [p, [part(p), (v: any) => (v === undefined ? '还没装' : (FIXED[v] ?? plain(v)))]])),
      };
    case 'parts':
      return { what: a.parts[id] ? part(id) : value?.file ? `零件文件${quote(value.file)}` : '一个零件', fields: { ...fixed, kind: ['种类', (v) => KIND[v] ?? plain(v)], spec: ['规格', (v) => (v ? named('standard_parts', v, '标准件') : '没写')] } };
    case 'holes':
      return {
        what: a.holes?.some((h) => String(h.id) === id) ? `${hole(id)}孔` : value?.part ? `${part(value.part)}上的一个孔` : '一个孔',
        fields: { ...fixed, part: ['所在零件', part], fit: ['配合', (v) => fitName(v ?? undefined)], purpose: ['用途', plain], diameter: ['孔径', (v) => (v?.value === undefined ? (v?.range ? `${v.range[0]}～${v.range[1]} mm，按零件模型` : '按零件模型') : showSize(v))] },
      };
    case 'standard_parts':
    case 'tools':
      return { what: named(table, id, table === 'tools' ? '工具' : '标准件'), fields: Object.fromEntries(Object.entries(SIZE_KEY).map(([k, w]) => [k, [w, showSize]])) };
    default:
      return { what: '一处要求', fields: {} };
  }
}

const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);

/** 和确认过的哪里不同，一处一句 */
export function changeText(m: Model, c: Change): string {
  const { what, fields } = say(m, c.ref, c.after ?? c.before);
  if (c.kind === 'added') return `${what}：确认的时候没有，后来加的`;
  if (c.kind === 'removed') return `${what}：确认过，现在的说明里没有了`;
  const [x, y] = [c.before ?? {}, c.after ?? {}] as Record<string, any>[];
  if (c.ref === 'plan') return `${what}：${planText(c.before, c.after)}`;
  const said: string[] = [];
  const skip = new Set<string>();
  // 孔对应模型上哪一段，几样一起变，说一句就够
  if (x.bore === null || y.bore === null || y.bore === 0) {
    for (const k of BORE) skip.add(k);
    if (y.bore !== null && BORE.some((k) => !same(x[k], y[k]))) said.push(x.bore === null ? '确认的时候这个零件读不了，指的是哪一段孔没人看过，要重新确认' : '现在写的位置认不出是哪个圆孔');
  }
  // 多穿、少穿一个孔，「要穿过的孔」已经说了；两边都有的孔离销轴的远近变了才另说
  if (x.off_axis && y.off_axis && Object.keys(x.off_axis).every((h) => !(h in y.off_axis) || x.off_axis[h] === y.off_axis[h])) skip.add('off_axis');
  for (const k of new Set([...Object.keys(x), ...Object.keys(y)])) {
    if (skip.has(k) || same(x[k], y[k])) continue;
    const [name, show] = fields[k] ?? [c.ref.startsWith('before.') ? '一个现在没有了的零件' : '写法'];
    const [from, to] = show ? [show(x[k]), show(y[k])] : ['', ''];
    said.push(from === to ? `${name}改了` : `${name}原来是${from}，现在是${to}`);
  }
  return `${what}：${[...new Set(said)].join('；') || '改了'}`;
}

const BORE = ['bore', 'reaches', 'ends', 'beyond', 'at'];

function planText(x: unknown, y: unknown): string {
  const [a, b] = [Array.isArray(x) ? x.length : 0, Array.isArray(y) ? y.length : 0];
  if (!b) return `确认时有 ${a} 步，现在的说明里没有总表了`;
  if (!a) return `确认时没写，现在写了 ${b} 步`;
  return a === b ? '步骤或先后改了' : `确认时有 ${a} 步，现在有 ${b} 步`;
}

/**
 * 这一条检查用到的要求，给 AI 看：改设计时不能动的。打印件的形状可以改，不列。
 * 和确认过的不一样的，列确认时的：现在写的正是不该改成的样子。后来加的没人确认过，也不列
 */
export function askedOf(m: Model, refs: string[]): string[] {
  const entries = m.bundle.report.requirements?.entries ?? {};
  const used = refs.flatMap((ref) => {
    const c = m.agreed.changes.find((x) => x.ref === ref);
    const value: any = c ? c.before : entries[ref];
    return value ? [{ ref, value, tail: c ? '（现在的说明和这不一样）' : '' }] : [];
  });
  const bought = used.filter((u) => u.ref.startsWith('parts.') && u.value.kind !== 'printed').map((u) => say(m, u.ref, u.value).what + u.tail);
  const rest = used.filter((u) => !u.ref.startsWith('parts.')).flatMap(({ ref, value, tail }) => {
    const { what, fields } = say(m, ref, value);
    if (ref.startsWith('before.')) {
      const title = what.replace(/哪些件固定着$/, '');
      return Object.keys(value).filter((p) => value[p] !== 'fixed').map((p) => `- ${title}${fields[p]?.[0] ?? '一个现在没有了的零件'}${value[p] === 'wobbly' ? '只被销或螺丝带着' : '还没固定'}（不要改写成已固定）${tail}`);
    }
    const said = Object.entries(fields).flatMap(([k, [name, show]]) => {
      const v = value[k];
      // 孔径跟着模型走、又没限定范围的，本来就可以改
      if (!show || v === undefined || v === null || (Array.isArray(v) && !v.length) || (k === 'diameter' && v.source === 'model' && !v.range)) return [];
      return [`${name}：${show(v)}`];
    });
    if (ref.startsWith('steps.') && value.direction) said.push('插入的方向不能改');
    if (ref.startsWith('holes.')) said.push('指的是哪一段孔不能换');
    return said.length ? [`- ${what}，${said.join('，')}${tail}`] : [];
  });
  return [...(bought.length ? [`- 买来的件和标准件，形状和尺寸不能改：${bought.join('、')}`] : []), ...rest];
}

/** 要求有没有人确认过，页面上怎么说。没确认、变过、记录坏了，都不能让人以为整套通过了 */
export function agreedText(m: Model): string {
  const { state, by, at, changes } = m.agreed;
  if (state === 'locked') return `装配要求已锁定：${quote(by)}${at} 确认过，之后没改过`;
  if (state === 'changed') return `装配要求和${quote(by)}${at} 确认的有 ${changes.length} 处不一样，要重新确认，结果只供参考，不算通过`;
  if (state === 'invalid') return '装配要求的确认记录坏了或被改过，要重新确认，结果只供参考，不算通过';
  return '装配要求（怎么配合、怎么固定、分几步）还没人确认，结果只供参考，不算通过';
}
