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
  const title = (s: string) => quote(a.steps.find((x) => x.id === s)?.title ?? '说明里没有的动作');
  const plain = (v: any) => (v === null || v === undefined || v === '' ? '没写' : String(v));
  const fixed = Object.fromEntries(Object.entries(CHANGED_ONLY).map(([k, w]): [string, [string]] => [k, [w]]));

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
          removal_tool: [STEP_KEY.removal_tool, (v) => (v ? quote(a.tools?.[v]?.label ?? '说明里没有的工具') : '没写')],
          secured_by: [STEP_KEY.secured_by, plain],
          approach_mm: [STEP_KEY.approach_mm, (v) => `${plain(v)} mm`],
        },
      };
    case 'before':
      return {
        what: step ? `做${quote(step.title)}之前` : '一个动作之前',
        fields: Object.fromEntries(Object.keys(a.parts).map((p) => [p, [part(p), (v: any) => (v === undefined ? '还没装' : (FIXED[v] ?? plain(v)))]])),
      };
    case 'parts':
      return { what: a.parts[id] ? part(id) : '一个零件', fields: { ...fixed, kind: ['种类', (v) => KIND[v] ?? plain(v)], spec: ['规格', (v) => (v ? quote(a.standard_parts?.[v]?.label ?? '说明里没有的规格') : '没写')] } };
    case 'holes':
      return {
        what: a.holes?.some((h) => String(h.id) === id) ? `${hole(id)}孔` : value?.part ? `${part(value.part)}上的一个孔` : '一个孔',
        fields: { ...fixed, part: ['所在零件', part], fit: ['配合', (v) => fitName(v ?? undefined)], purpose: ['用途', plain], diameter: ['孔径', (v) => (v?.value === undefined ? (v?.range ? `${v.range[0]}～${v.range[1]} mm，按零件模型` : '按零件模型') : showSize(v))] },
      };
    case 'standard_parts':
    case 'tools': {
      const label = (a[table] as Record<string, { label?: string }> | undefined)?.[id]?.label;
      return { what: label ? quote(label) : table === 'tools' ? '一种工具' : '一种标准件', fields: Object.fromEntries(Object.entries(SIZE_KEY).map(([k, w]) => [k, [w, showSize]])) };
    }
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
  if (c.ref === 'plan') return `${what}：${Array.isArray(c.before) && Array.isArray(c.after) && c.before.length !== c.after.length ? `原来 ${c.before.length} 步，现在 ${c.after.length} 步` : '步骤或先后改了'}`;
  const said = [...new Set([...Object.keys(x), ...Object.keys(y)])].filter((k) => !same(x[k], y[k])).map((k) => {
    const [name, show] = fields[k] ?? [c.ref.startsWith('before.') ? '一个现在没有了的零件' : '写法'];
    const [from, to] = show ? [show(x[k]), show(y[k])] : ['', ''];
    return from === to ? `${name}改了` : `${name}从${from}改成${to}`;
  });
  return `${what}：${[...new Set(said)].join('；') || '改了'}`;
}

/** 这一条检查用到的要求，给 AI 看：改设计时不能动的。打印件的形状可以改，不列 */
export function askedOf(m: Model, refs: string[]): string[] {
  const entries = m.bundle.report.requirements?.entries ?? {};
  const used = refs.filter((r) => entries[r]);
  const bought = used.filter((r) => r.startsWith('parts.') && entries[r].kind !== 'printed').map((r) => say(m, r, entries[r]).what);
  const rest = used.filter((r) => !r.startsWith('parts.')).flatMap((ref) => {
    const value: any = entries[ref];
    const { what, fields } = say(m, ref, value);
    if (ref.startsWith('before.')) {
      const free = Object.keys(value).filter((p) => value[p] !== 'fixed');
      return free.length ? [`- ${what}，没固定住的件：${free.map((p) => `${fields[p]?.[0] ?? '一个零件'}（${FIXED[value[p]] ?? value[p]}）`).join('、')}`] : [];
    }
    const said = Object.entries(fields).flatMap(([k, [name, show]]) => (show && value[k] !== undefined && value[k] !== null && !(Array.isArray(value[k]) && !value[k].length) ? [`${name} ${show(value[k])}`] : []));
    return said.length ? [`- ${what}：${said.join('，')}`] : [];
  });
  return [...(bought.length ? [`- 买来的件和标准件，形状和尺寸不能改：${bought.join('、')}`] : []), ...rest];
}

/** 要求有没有人确认过，页面上怎么说。没确认、变过、记录坏了，都不能让人以为整套通过了 */
export function agreedText(m: Model): string {
  const { state, by, at, changes } = m.agreed;
  if (state === 'locked') return `要求已锁定：${quote(by)}在 ${at} 确认过，之后没变`;
  if (state === 'changed') return `要求变过：和确认过的有 ${changes.length} 处不同，结果只供参考，不算通过`;
  if (state === 'invalid') return '要求的确认记录坏了或被改过，结果只供参考，不算通过';
  return '零件尺寸和要求还没确认，结果只供参考，不算通过';
}
