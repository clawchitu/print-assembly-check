// 一条问题展开以后写什么：正文、办法、还不知道的、证据。
// 只搬报告里的数和话；没有的不写，不替引擎下结论。
import { callAll, fastenerOf } from './fastener';
import { type Issue, type Model, forHumans, partLabel, tidy } from './model';
import { same } from './words';

export interface Cell {
  text: string;
  tone?: 'bad' | 'muted';
}
export interface Evidence {
  title: string;
  head: string[];
  rows: Cell[][];
  foot: string[];
}
export interface Remedy {
  kind: 'no_reprint' | 'change_model';
  text: string;
  /** 引擎说过复查没复查才有 */
  verified?: boolean;
}
export interface Detail {
  body: { lead?: string; text: string }[];
  /** 地方小的时候只写这一句 */
  short: string;
  remedies: Remedy[];
  /** 引擎明确说没有的那几类办法 */
  noRemedy: Remedy['kind'][];
  /** 还不知道的 */
  unknown: string;
  evidence: Evidence | null;
}

/** 孔径有误差范围：最紧、最松两头都压不进才算压不进，只有一头是的话是「松紧定不下来」 */
const surelyClashes = (l: { fit?: string; fit_at_loosest?: string }) => l.fit === 'clash' && (l.fit_at_loosest ?? 'clash') === 'clash';

const mm = (v: unknown, digits = 2) => (typeof v === 'number' ? `${v.toFixed(digits)} mm` : '没写');
const cell = (text: string, tone?: Cell['tone']): Cell => ({ text, tone });
const FIT: Record<string, string> = { tight: '紧配合', slip: '滑配合', loose: '松，间隙大', self_tap: '自攻', thread: '金属螺纹', heat_set: '热熔铜螺母', clash: '过盈太大，压不进' };
export const fitName = (fit: unknown) => (typeof fit === 'string' ? (FIT[fit] ?? '不认识的配合') : '没写');
/** 误差范围里最紧和最松不是一类时，两头都要写 */
export const fitText = (l: any): string =>
  l.fit === null ? '没找到孔'
  : l.fit_at_loosest && l.fit_at_loosest !== l.fit ? `${fitName(l.fit)}到${fitName(l.fit_at_loosest)}之间`
  : fitName(l.fit);
const signed = (v: number) => `${v < 0 ? '-' : '+'}${Math.abs(v).toFixed(3)}`;

export function holeLabel(m: Model, id: string): string {
  return m.bundle.assembly.holes?.find((h) => h.id === id)?.label ?? '没写名字的孔';
}

/** 引擎只搜到 2.0 mm 为止，到头还没被挡住的要写「以上」 */
export function playText(play: any): string {
  if (typeof play?.max_free_mm !== 'number') return '没写';
  return play.unbounded ? `${play.max_free_mm.toFixed(1)} mm 以上` : `${play.max_free_mm.toFixed(2)} mm`;
}

/** 「找孔」里的一层：是手送对孔的第一层、有数、还是算不出（要照登原因，不能当成看得见） */
export function entryLayer(m: Model, l: any): { seen: boolean; moving: boolean; off: string | null; why: string } {
  // 第一层都写 hand，没找到孔、孔里有料、孔偏了也是。通过了才算手送得进、看得见
  const seen = l.kind === 'hand' && l.status === 'pass';
  const crooked = l.kind === 'hand' && !seen && String(l.source ?? '').startsWith('第一层');
  const why = crooked ? '这个孔和销没对齐' : forHumans(m.bundle, String(l.why ?? l.source ?? '')) || '引擎没写原因';
  if (typeof l.expected_offset_mm !== 'number') return { seen, moving: false, off: null, why };
  const off = l.at_least ? `${l.expected_offset_mm.toFixed(1)} mm 以上` : mm(l.expected_offset_mm);
  return { seen, moving: l.kind === 'moving', off, why };
}

export const sameStepItem = (m: Model, issue: Issue, check: string) =>
  m.issues.find((i) => i.raw.step === issue.raw.step && i.check === check);

export const detailOf = (m: Model, issue: Issue): Detail => callAll(m.bundle.assembly, fastenerOf(m.bundle.assembly, m.actions.find((a) => a.raw.id === issue.raw.step)?.raw), detailOfRaw(m, issue));
function detailOfRaw(m: Model, issue: Issue): Detail {
  const d = issue.raw.details ?? {};
  const out: Detail = { body: [{ text: issue.summary }], short: '', remedies: [], noRemedy: [], unknown: issue.unknowns.join('；'), evidence: evidenceOf(m, issue) };
  if (issue.status === 'unchecked') {
    out.body = [{ lead: '为什么没查：', text: issue.reason }];
    out.short = `为什么没查：${issue.reason}`;
    return out;
  }
  if (issue.check === 'entry' && issue.status === 'fail') out.body = entryBody(m, d) ?? out.body;
  if (issue.check === 'removal') Object.assign(out, removal(m, issue, d));

  out.short ||= out.body[0].text;

  if (issue.suggestions) {
    out.remedies = issue.suggestions;
    if (issue.status === 'fail') {
      out.noRemedy = (['no_reprint', 'change_model'] as const).filter((k) => !issue.suggestions!.some((s) => s.kind === k));
    }
  }
  // 不用重打的排前面
  out.remedies = [...out.remedies].sort((a, b) => Number(a.kind === 'change_model') - Number(b.kind === 'change_model'));
  return out;
}

function entryBody(m: Model, d: any): Detail['body'] | null {
  const bad = (d.layers ?? []).filter((l: any) => l.status === 'fail');
  if (!bad.length) return null;
  const blind = (d.layers ?? []).filter((l: any) => l.guide).map((l: any) => holeLabel(m, l.hole));
  // 有一层没有数，就整句照登
  if (bad.some((l: any) => entryLayer(m, l).off === null || typeof l.allowed_mm !== 'number')) return null;
  const text = bad.map((l: any) => {
    const { moving, off } = entryLayer(m, l);
    return moving
      ? `${holeLabel(m, l.hole)}是活动件，不扶能偏 ${off}，孔只容许偏 ${mm(l.allowed_mm)}。`
      : `${holeLabel(m, l.hole)}偏 ${off}，只容许 ${mm(l.allowed_mm)}。`;
  });
  if (blind.length) text.push(`${blind.join('和')}的孔口看不见，也没有导向（没有倒角或喇叭口）。`);
  return [{ text: text.join('') }];
}

const blockText = (m: Model, b: any) => tidy(blockRaw(m, b));
function blockRaw(m: Model, b: any): string {
  const who = partLabel(m.bundle, b.part);
  if (typeof b.distance_from_pin_end_mm === 'number') return `${who} 挡住工具，离销端 ${mm(b.distance_from_pin_end_mm)}`;
  if (typeof b.tool_can_follow_mm === 'number') return `${who} 挡住工具，工具跟着销只能走 ${mm(b.tool_can_follow_mm)}`;
  if (typeof b.pin_can_move_mm === 'number') return `${who} 挡住销，销只能走 ${mm(b.pin_can_move_mm)}`;
  return `${who}：${b.what ?? '挡住'}`;
}

const sideTrouble = (m: Model, side: any): string[] => [...(side.blocked_by ?? []).map((b: any) => blockText(m, b)), side.tool_too_short].filter(Boolean).map(tidy);

function removal(m: Model, issue: Issue, d: any): Partial<Detail> {
  const direct: any[] = d.direct ?? [];
  const doubtful = direct.some((x) => x.doubts?.length);
  if (issue.status !== 'fail' || !direct.length || doubtful) return {};
  // 「不能直接顶出」还是「能拆的都拆了也不行」，引擎写在冒号前面，差别很大，照抄
  const verdict = issue.summary.split('：')[0];
  const body: Detail['body'] = [{ lead: `${verdict}。`, text: '' }];
  for (const side of direct) {
    const why = sideTrouble(m, side);
    body.push({ lead: `${stripParen(side.side)}：`, text: why.length ? `${why.join('；')}。` : '这一侧能顶出。' });
  }
  const who = [...new Set(direct.flatMap((x) => (x.blocked_by ?? []).map((b: any) => partLabel(m.bundle, b.part))))];
  return { body, short: who.length ? tidy(`${verdict}：${who.join('、')} 挡着。`) : '' };
}
const stripParen = (s: string) => String(s ?? '').replace(/（.*?）/g, '');

// ───────── 证据 ─────────

/** 数、判的时候用的界限和界限的来历。界限凭什么是这个数，和数本身一样要紧 */
export const evidenceOf = (m: Model, issue: Issue): Evidence | null => callAll(m.bundle.assembly, fastenerOf(m.bundle.assembly, m.actions.find((a) => a.raw.id === issue.raw.step)?.raw), evidenceOfRaw(m, issue));
function evidenceOfRaw(m: Model, issue: Issue): Evidence | null {
  const e = tableOf(m, issue) ?? numbersTable(m, issue);
  const limits = (issue.raw.limits ?? []).map((l) => {
    const why = [l.basis_zh && forHumans(m.bundle, l.basis_zh), l.looser_than_default && '比引擎默认的松'].filter(Boolean).join('，');
    return `界限：${forHumans(m.bundle, l.label)} ${OP[l.op] ?? l.op} ${l.value} ${l.unit}${why ? `（${why}）` : ''}`;
  });
  if (issue.raw.limits?.some((l) => /^(tight|slip|self_tap)_(max|bites)/.test(l.key))) limits.push('界限里的间隙、过盈按直径算，是表里单边间隙的两倍');
  if (!limits.length) return e;
  return e ? { ...e, foot: [...e.foot, ...limits] } : null;
}
const OP: Record<string, string> = { '<=': '≤', '>=': '≥', '<': '小于', '>': '大于' };
const FROM: Record<string, string> = { geometry: '从模型量的', computed: '算出来的', measured: '实测', drawing: '图纸', model: '按模型', estimated: '估的' };

function numbersTable(m: Model, issue: Issue): Evidence | null {
  if (!issue.raw.measurements?.length) return null;
  return {
    title: '量到的数',
    head: ['量了什么', '多少', '怎么来的'],
    rows: issue.raw.measurements.map((x) => [
      cell(forHumans(m.bundle, x.label)),
      cell(`${x.range ? `${x.range[0]}～${x.range[1]}` : x.value} ${x.unit}${x.at_least ? ' 以上' : ''}`),
      cell(FROM[x.source] ?? '没写清来源'),
    ]),
    foot: [],
  };
}

function tableOf(m: Model, issue: Issue): Evidence | null {
  const d = issue.raw.details ?? {};
  switch (issue.check) {
    case 'press':
    case 'fits':
      return fitsTable(m, sameStepItem(m, issue, 'fits')?.raw.details ?? d);
    case 'entry':
      return entryTable(m, d);
    case 'locating':
      return locatingTable(m, d);
    case 'removal':
      return removalTable(m, d);
    case 'holes':
      return holesTable(m, d);
    case 'path':
      return pathTable(m, d);
    default:
      return null;
  }
}

function fitsTable(m: Model, d: any): Evidence | null {
  if (!d.layers?.length) return null;
  return {
    title: '销穿过的每一层，孔径和间隙',
    head: ['哪一层', '孔径', '插入', '配合', '单边间隙'],
    rows: d.layers.map((l: any) => [
      cell(l.hole ? holeLabel(m, l.hole) : (l.label ?? '没写')),
      cell(typeof l.diameter === 'number' ? `Ø${l.diameter.toFixed(2)}` : '没写'),
      cell(mm(l.length_mm)),
      cell(fitText(l), surelyClashes(l) ? 'bad' : undefined),
      // 报告里是直径间隙，界面写单边
      cell(Array.isArray(l.clearance_mm) ? `${signed(l.clearance_mm[0] / 2)}～${signed(l.clearance_mm[1] / 2)}` : '没写'),
    ]),
    foot: d.pin_diameter ? [`销径 ${d.pin_diameter}`] : [],
  };
}

function entryTable(m: Model, d: any): Evidence | null {
  if (!d.layers?.length) return null;
  return {
    title: '每一层孔口，会偏多少、容许多少',
    head: ['哪一层', '会偏', '容许', '孔口', '结果'],
    rows: d.layers.map((l: any) => {
      const { seen, off, why } = entryLayer(m, l);
      return [
        cell(holeLabel(m, l.hole)),
        seen ? cell('手送销对孔') : off ? cell(off) : cell(`算不出：${why}`, 'muted'),
        cell(seen ? '不适用' : mm(l.allowed_mm)),
        cell(seen ? '看得见' : l.guide ? '没有导向' : '没写'),
        l.status === 'fail' ? cell('有问题', 'bad') : l.status === 'pass' ? cell('没问题') : cell('没查', 'muted'),
      ];
    }),
    foot: d.pin_tip_chamfer ? [String(d.pin_tip_chamfer)] : [],
  };
}

function locatingTable(m: Model, d: any): Evidence | null {
  if (!d.play) return null;
  const holes = (d.holes ?? []).map((h: any) => `${holeLabel(m, h.hole)}的孔容许偏 ${mm(h.allowed_mm)}`);
  const foot = holes;
  if (d.play.directions?.length) {
    return {
      title: '往八个方向推，各能跑多远',
      head: ['方向', '能跑', '被谁挡住'],
      rows: d.play.directions.map((x: any) => [
        cell(`${x.angle_deg}°`),
        cell(x.limited ? mm(x.free_mm) : `${Number(x.free_mm).toFixed(1)} mm 以上`, x.limited ? undefined : 'bad'),
        x.by ? cell(partLabel(m.bundle, x.by)) : cell('没有东西挡', 'bad'),
      ]),
      foot,
    };
  }
  return {
    title: '跑得最远的那个方向',
    head: ['方向', '能跑', '被谁挡住'],
    rows: [
      [
        cell(typeof d.play.direction_deg === 'number' ? `${d.play.direction_deg}°` : '没写'),
        cell(playText(d.play), d.play.unbounded ? 'bad' : undefined),
        d.play.stopped_by?.length
          ? cell(d.play.stopped_by.map((p: string) => partLabel(m.bundle, p)).join('、'))
          : cell('搜索范围里没有东西挡', 'bad'),
      ],
    ],
    foot,
  };
}

function removalTable(m: Model, d: any): Evidence | null {
  if (!d.direct?.length) return null;
  return {
    title: '两头各试了一次',
    head: ['从哪边顶', '工具要伸', '不行的原因'],
    rows: d.direct.map((s: any) => [
      cell(stripParen(s.side)),
      cell(typeof s.tool_length_needed_mm === 'number' ? `${s.tool_length_needed_mm} mm` : '没写'),
      sideTrouble(m, s).length ? cell(sideTrouble(m, s).join('；'), 'bad') : cell('没有'),
    ]),
    foot: d.tool ? [`工具：${d.tool}${typeof d.tool_diameter_mm === 'number' ? `，直径 ${d.tool_diameter_mm} mm` : ''}`] : [],
  };
}

function holesTable(m: Model, d: any): Evidence | null {
  if (!d.holes?.length) return null;
  return {
    title: '每一段孔，和说明对了一遍',
    head: ['哪一段', '孔径', '偏离轴线', '结果'],
    rows: d.holes.map((h: any) => [
      cell(h.hole ? holeLabel(m, h.hole) : (h.label ?? '没写')),
      cell(typeof h.diameter === 'number' ? `Ø${h.diameter.toFixed(2)}` : '没写'),
      cell(mm(h.offset_mm)),
      h.found && !h.problems?.length ? cell('对得上') : cell(forHumans(m.bundle, h.problems?.join('；') ?? '') || '没找到', 'bad'),
    ]),
    foot: [],
  };
}

function pathTable(m: Model, d: any): Evidence | null {
  const c = d.first_contact;
  if (!c) return null;
  // 先碰到的模型不准，引擎不拿它当挡住；真正挡住的在后面
  const stop = d.blocked_by?.part && !same(d.blocked_by, c) ? d.blocked_by : null;
  // 一摊里可能是不同的件先后碰到，名字一样的两行要写出是谁碰的
  const who = (x: any) => partLabel(m.bundle, x.part);
  const whom = (x: any) => (stop && x.of && c.of && stop.of !== c.of ? `${partLabel(m.bundle, x.of)} 碰到 ${who(x)}` : who(x));
  const after = cell(d.final_position_clear === true ? '到位的地方不碰' : d.final_position_clear === false ? '到位以后也重叠' : '没写');
  if (stop) {
    return {
      title: '先碰到谁，被谁挡住',
      head: ['碰到谁', '离装到位还差', '算不算挡住'],
      rows: [[cell(whom(c)), cell(mm(c.remaining_mm)), cell('模型不准，不算')], [cell(whom(stop), 'bad'), cell(mm(stop.remaining_mm)), cell('挡住了', 'bad')]],
      foot: d.final_position_clear === true || d.final_position_clear === false ? [after.text] : [],
    };
  }
  return {
    title: '第一次碰到东西的地方',
    head: ['碰到谁', '离装到位还差', '到位以后'],
    rows: [[
      cell(who(c), 'bad'),
      cell(mm(c.remaining_mm)),
      after,
    ]],
    foot: [],
  };
}
