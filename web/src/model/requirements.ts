// 要求：说明里引擎没法从模型核实、要人确认一次的内容（见 docs/report-format.md「要求和基准」）。
// 这里只把报告写的换成人话，不自己判断变没变。
import { heldText } from './secured';
import { fitName } from './detail';
import { type Model, partLabel } from './model';
import type { Change } from './types';
import { SIZE_FIELD, STEP_KEY, same, showSize } from './words';

const quote = (s: string) => `「${s}」`;
const list = (v: unknown, f: (x: string) => string) => (Array.isArray(v) && v.length ? v.map((x) => f(String(x))).join('、') : '没写');

const ACTION: Record<string, string> = { state: '开始时装好', place: '放入', insert: '插入', hold: '扶住对准', join: '把装好的一摊并进来', orient: '摆好姿势', connect: '插插头' };
const KIND: Record<string, string> = { printed: '打印件', bought: '买来的件', standard: '标准件' };
const FIXED: Record<string, string> = { fixed: '固定', wobbly: '只被销或螺丝带着', loose: '没固定' };
/** 叫法照引擎的（src/pac/evidence.py）。没写单位的是毫米 */
const LIMIT: Record<string, [string, string?]> = {
  tight_max_clearance: ['紧配合的间隙最多'], slip_max_clearance: ['滑配合的间隙最多'], tight_max_interference: ['紧配合的过盈最多'], self_tap_max_interference: ['自攻螺丝的过盈最多'], heat_set_max_interference: ['热熔铜螺母的过盈最多'],
  head_recess_extra: ['螺丝头那里的空，直径比头至少大'], tip_min_gap: ['螺丝尖往前离别的件至少'], passage_min: ['放进去的路上每边至少空'], min_gap: ['估的尺寸走到两头时，离别的件至少'],
  gear_min_depth_coef: ['齿咬进去至少', '个模数'], gear_min_contact_ratio: ['齿轮的重合度至少', ''], axial_float_max: ['齿轮沿轴最多能窜'],
};
/** 没写和「不」是两回事 */
const either = (yes: string, no: string) => (v: unknown) => (v === true ? yes : v === false ? no : '没写');
/** 没写咬多深、又有长齿的，引擎给的是每对齿轮各多少 */
const eachPair = (v: object) => { const n = Object.values(v).map(Number); const [lo, hi] = [Math.min(...n), Math.max(...n)]; return lo === hi ? lo : `每对各算，${lo}～${hi}`; };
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

/** old：两版对比时的旧版，新版说明里没有了的东西从它那里取名字 */
function say(m: Model, ref: string, value: any, old?: Model): Said {
  const a = m.bundle.assembly;
  const was = old?.bundle.assembly;
  const at = ref.indexOf('.');
  const [table, id] = at < 0 ? [ref, ''] : [ref.slice(0, at), ref.slice(at + 1)];
  // 拿掉了的零件没有名字可查，用确认时写的文件名叫它
  const part = (p: string) => {
    const file = (m.agreed.changes.find((c) => c.ref === `parts.${p}`)?.before as { file?: string } | null | undefined)?.file;
    return a.parts[p] ? quote(partLabel(m.bundle, p)) : was?.parts[p] ? quote(partLabel(old!.bundle, p)) : file ? `零件文件${quote(file)}` : '一个说明里没有的零件';
  };
  const hole = (h: string) => {
    const row = [...(a.holes ?? []), ...(was?.holes ?? [])].find((x) => String(x.id) === h);
    // 成组的孔标签都一样，写明是这一组的第几个；不成组的重名靠所在零件分，不编号
    const n = /#(\d+)$/.exec(h)?.[1];
    return quote(row ? row.label + (n ? `（第 ${n} 个）` : '') : '说明里没有的孔');
  };
  const steps = [...a.steps, ...(was?.steps ?? [])];
  const step = steps.find((s) => s.id === id);
  // 表里有、只是没写名字的，和表里没有的，是两回事
  const named = (t: 'tools' | 'standard_parts', k: string, word: string) => {
    const row = a[t]?.[k] ?? was?.[t]?.[k];
    return row ? (row.label ? quote(row.label) : `一种没写名字的${word}`) : `一种说明里没有的${word}`;
  };
  const title = (s: string) => quote(steps.find((x) => x.id === s)?.title ?? '说明里没有的动作');
  const plain = (v: any) => (v === null || v === undefined || v === '' ? '没写' : String(v));
  const mm = (v: any) => (v === null || v === undefined ? '没写' : `${v} mm`);
  const fixed = Object.fromEntries(Object.entries(CHANGED_ONLY).map(([k, w]): [string, [string]] => [k, [w]]));

  // 拿掉了的动作，名字找不到，用它装的零件叫它
  const gone = (m.agreed.changes.find((c) => c.ref === `steps.${id}`)?.before as { part?: string } | null | undefined)?.part;

  switch (table) {
    case 'plan':
      return { what: '步骤总表', fields: {} };
    case 'limits':
      return { what: '检查用的界限', fields: Object.fromEntries(Object.entries(LIMIT).map(([k, [w, unit = 'mm']]) => [k, [w, (v) => (v === null || v === undefined ? '没写' : `${typeof v === 'object' ? eachPair(v) : v} ${unit}`.trim())]])) };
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
          secured_by: [STEP_KEY.secured_by, heldText],
          approach_mm: [STEP_KEY.approach_mm, mm],
          path: [STEP_KEY.path],
          port: [STEP_KEY.port],
          located_by: [STEP_KEY.located_by, (v) => list(v, part)],
          with: [STEP_KEY.with, (v) => list(v, part)],
          tool: [STEP_KEY.tool, (v) => (v ? named('tools', v, '工具') : '没写')],
          to: [STEP_KEY.to, (v) => (v ? part(v) : '没写')],
          plug: [STEP_KEY.plug, (v) => (v ? named('standard_parts', v, '插头') : '没写')],
          in: [STEP_KEY.in],
          sub: [STEP_KEY.sub],
        },
      };
    case 'before':
      return {
        what: `${step ? `做${quote(step.title)}` : gone ? `做装${part(gone)}的那个动作` : '做一个动作'}之前，哪些件固定着`,
        fields: Object.fromEntries(Object.keys({ ...was?.parts, ...a.parts, ...value }).map((p) => [p, [part(p), (v: any) => (v === undefined ? '还没装' : (FIXED[v] ?? plain(v)))]])),
      };
    case 'parts':
      return { what: part(id), fields: { ...fixed, kind: ['种类', (v) => KIND[v] ?? plain(v)], spec: ['规格', (v) => (v ? named('standard_parts', v, '标准件') : '没写')], soft: ['软不软', (v) => (v ? '软的' : '没写，当硬的')] } };
    case 'holes':
      return {
        what: [...(a.holes ?? []), ...(was?.holes ?? [])].some((h) => String(h.id) === id) ? `${hole(id)}孔` : value?.part ? `${part(value.part)}上的一个孔` : '一个孔',
        fields: { ...fixed, part: ['所在零件', part], fit: ['配合', (v) => fitName(v ?? undefined)], purpose: ['用途', plain], diameter: ['孔径', (v) => (v?.value === undefined ? (v?.range ? `${v.range[0]}～${v.range[1]} mm，按零件模型` : '按零件模型') : showSize(v))] },
      };
    case 'standard_parts':
    case 'tools':
      return { what: named(table, id, table === 'tools' ? '工具' : '标准件'), fields: { ...Object.fromEntries(Object.entries(SIZE_FIELD).map(([k, w]) => [k, [w, showSize]])), ...(table === 'tools' && { straight: ['杆直不直', either('直的', '不直')], socket: ['套不套住螺丝头', either('套住的', '不套住')] }) } };
    default:
      return { what: '一处要求', fields: {} };
  }
}

/** 确认记录是能手改的文件，写成别的东西也不能让页面打不开 */
const row = (v: unknown): Record<string, any> => (v && typeof v === 'object' && !Array.isArray(v) ? (v as Record<string, any>) : {});

/** 和确认过的哪里不同，一处一句。给了 old 就是两版之间哪里不同 */
export function changeText(m: Model, c: Change, old?: Model): string {
  const { what, fields } = say(m, c.ref, c.ref.startsWith('before.') ? { ...row(c.before), ...row(c.after) } : (c.after ?? c.before), old);
  if (c.kind === 'added') return `${what}：${old ? '原来那版没有，新版加的' : '确认的时候没有，后来加的'}`;
  if (c.kind === 'removed') return `${what}：${old ? '原来那版有，新版没有了' : '确认过，现在的说明里没有了'}`;
  const [x, y] = [row(c.before), row(c.after)];
  if (c.ref === 'plan') return `${what}：${planText(c.before, c.after, !!old)}`;
  const said: string[] = [];
  const skip = new Set<string>();
  // 换了做法，两边写的本来就不是同几样；换了种类，引擎记不记零件文件的指纹也跟着变
  if (c.ref.startsWith('steps.') && !same(x.action, y.action)) for (const k of Object.keys({ ...x, ...y })) if (!(k in x && k in y)) skip.add(k);
  if (c.ref.startsWith('parts.') && !('sha256' in x && 'sha256' in y)) skip.add('sha256');
  // 孔对应模型上哪一段，几样一起变，说一句就够
  if (x.bore === 0 && y.bore === 0) {
    for (const k of BORE) skip.add(k);
    if (!same(x.at, y.at)) said.push(`孔的位置改了，${old ? '原来' : '确认时'}和现在写的位置都认不出是哪个圆孔`);
  } else if (x.bore === null || y.bore === null || y.bore === 0) {
    for (const k of BORE) skip.add(k);
    if (y.bore !== null && BORE.some((k) => !same(x[k], y[k]))) said.push(x.bore === null ? (old ? '原来那版的这个零件读不了，指的是不是同一段孔看不出来' : '确认的时候这个零件读不了，指的是哪一段孔没人看过，要重新确认') : '现在写的位置认不出是哪个圆孔');
  }
  // 多穿、少穿一个孔，「要穿过的孔」已经说了；两边都有的孔离销轴的远近变了才另说
  if (x.off_axis && y.off_axis && Object.keys(x.off_axis).every((h) => !(h in y.off_axis) || x.off_axis[h] === y.off_axis[h])) skip.add('off_axis');
  for (const k of new Set([...Object.keys(x), ...Object.keys(y)])) {
    if (skip.has(k) || same(x[k] ?? null, y[k] ?? null)) continue;
    const [name, show] = fields[k] ?? ['写法'];
    if (k === 'installed' && Array.isArray(x[k]) && Array.isArray(y[k])) {
      // 一串零件名，只说多了少了哪几个
      const [more, less] = [y[k].filter((p: unknown) => !x[k].includes(p)), x[k].filter((p: unknown) => !y[k].includes(p))];
      said.push([more.length && `多了${show!(more)}`, less.length && `少了${show!(less)}`].filter(Boolean).join('，'));
      continue;
    }
    const [from, to] = show ? [show(x[k]), show(y[k])] : ['', ''];
    said.push(from === to ? `${name}改了` : `${name}原来是${from}，现在是${to}`);
  }
  return `${what}：${[...new Set(said)].join('；') || '改了'}`;
}

const BORE = ['bore', 'reaches', 'ends', 'beyond', 'at'];

function planText(x: unknown, y: unknown, versions: boolean): string {
  const [a, b] = [Array.isArray(x) ? x.length : 0, Array.isArray(y) ? y.length : 0];
  const [then, now] = versions ? ['原来', '新版'] : ['确认时', '现在'];
  if (!b) return `${then}有 ${a} 步，${versions ? now : '现在的说明里'}没有总表了`;
  if (!a) return `${then}没写，${now}写了 ${b} 步`;
  return a === b ? '步骤或先后改了' : `${then}有 ${a} 步，${now}有 ${b} 步`;
}

const DIFFERS = '（现在的说明和这不一样）';
/** 确认的就是「没写」，补写一个也算改要求 */
const MAY_BE_EMPTY = new Set(['aligned_by', 'removal_tool', 'secured_by']);

/**
 * 这一条检查用到的要求，给 AI 看：改设计时不能动的。打印件的形状可以改，不列。
 * 和确认过的不一样的，列确认时的：现在写的正是不该改成的样子。后来加的没人确认过，也不列
 */
export function askedOf(m: Model, refs: string[]): string[] {
  const entries = m.bundle.report.requirements?.entries ?? {};
  const used = refs.flatMap((ref) => {
    const c = m.agreed.changes.find((x) => x.ref === ref);
    const value = row(c ? c.before : entries[ref]);
    return Object.keys(value).length ? [{ ref, value, now: c ? (c.after as Record<string, any> | null) : value, tail: c ? DIFFERS : '' }] : [];
  });
  // 没人确认过时，没写的可能正是缺的，不能叫人别补
  const agreed = m.agreed.state === 'locked' || m.agreed.state === 'changed';
  const bought = used.filter((u) => u.ref.startsWith('parts.') && u.value.kind !== 'printed').map((u) => say(m, u.ref, u.value).what + u.tail);
  const rest = used.filter((u) => !u.ref.startsWith('parts.')).flatMap(({ ref, value, now, tail }) => {
    const { what, fields } = say(m, ref, value);
    if (ref.startsWith('before.')) {
      const title = what.replace(/哪些件固定着$/, '');
      // 装到后面，没固定的件有几十个：说法一样的写成一行
      const by = new Map<string, string[]>();
      for (const p of Object.keys(value).filter((x) => value[x] !== 'fixed')) {
        const end = `${value[p] === 'wobbly' ? '只被销或螺丝带着' : '还没固定'}（不要改写成已固定）${value[p] === now?.[p] ? '' : DIFFERS}`;
        by.set(end, [...(by.get(end) ?? []), fields[p][0]]);
      }
      return [...by].map(([end, names]) => `- ${title}${names.join('、')}${end}`);
    }
    const said = Object.entries(fields).flatMap(([k, [name, show]]) => {
      const v = value[k];
      if (k in value && MAY_BE_EMPTY.has(k) && (!v || !v.length)) return agreed ? [`${name}：没写（不要补写）`] : [];
      // 孔径跟着模型走、又没限定范围的，本来就可以改
      if (!show || v === undefined || v === null || (Array.isArray(v) && !v.length) || (k === 'diameter' && v.source === 'model' && !v.range)) return [];
      // 说明里没写的是引擎默认的，那个数没有实物数据。和确认时不一样的不说：看不出确认时是谁写的
      return [`${name}：${show(v)}${k === 'gear_min_depth_coef' && !tail && !m.bundle.assembly.rules?.[k] ? '（引擎默认的，是估的）' : ''}`];
    });
    if (ref.startsWith('steps.') && value.direction) said.push('插入的方向不能改');
    if (ref.startsWith('holes.')) said.push('指的是哪一段孔不能换');
    return said.length ? [`- ${what}，${said.join('，')}${tail}`] : [];
  });
  return [...(bought.length ? [`- 买来的件和标准件，形状和尺寸不能改：${bought.join('、')}`] : []), ...rest];
}

/** 一行放得下的短说法，全文是 agreedText */
export function agreedShort(m: Model): string {
  const { state, changes } = m.agreed;
  return { locked: '要求已锁定', changed: `要求改了 ${changes.length} 处，没重新确认`, invalid: '要求的确认记录坏了', none: '装配要求没人确认过' }[state];
}
/** 没画进来的东西还差什么：没人说过、说过以后件变了、AI 填的没人看过。引擎写在「为什么不算通过」里；空：不差 */
export function unseenText(m: Model): string {
  if (!m.bundle.assembly.not_drawn) return '没画进来的东西没人说过';
  const why = m.bundle.report.verdict?.why_not_pass?.find((x) => x.includes('没画进来的东西'));
  if (!why) return '';
  if (why.includes('AI 填的')) return '没画进来的东西：AI 填了「没有」，没人看过';
  return why.includes('读不到') ? '没画进来的东西：有零件文件读不到，先不算数' : '没画进来的东西：说过以后件变了，要重新说';
}
/** 要求有没有人确认过，页面上怎么说。没确认、变过、记录坏了，都不能让人以为整套通过了 */
export function agreedText(m: Model): string {
  const { state, by, at, changes } = m.agreed;
  if (state === 'locked') return `装配要求已锁定：${quote(by)}${at} 确认过，之后没改过`;
  if (state === 'changed') return `装配要求和${quote(by)}${at} 确认的有 ${changes.length} 处不一样，要重新确认，结果只供参考，不算通过`;
  if (state === 'invalid') return '装配要求的确认记录坏了或被改过，要重新确认，结果只供参考，不算通过';
  return '装配要求（怎么配合、怎么固定、分几步）还没人确认，结果只供参考，不算通过';
}
