// 同一段动作的三种写法：几行字、一张「时间, 角度」的表、动作文件（pac.motion/1）。都只是读表，不运行任何代码。
// 字：到、再转、同时、等、速度、重复 N 次、用 N 秒、从。「再转」在这里就换算成到几度，表里看得到算出来的数。
import { type Angles, type Joint, type Motion, type Row, angleAt, driven, legsOf, nameOf } from './motion';

/** 写错了：第几行（从 1 数，0 是说不上哪一行），错在哪 */
export class ScriptError extends Error {
  constructor(readonly line: number, message: string) {
    super(message);
  }
}
/** 和引擎收的一样多（docs/motion-format.md） */
const MOST_ROWS = 2000;
const MOST_ANGLE = 3600;
const SHORTEST = 0.001;
/** 没说用几秒、多快的，先给这么多秒 */
const SECONDS = 2;

const WORDS = /到|再转|同时|等|速度|重复|用|从|不动|[\s\d０-９「」、，,。.．+＋\-－−–—:：#＃]/;
const quoted = (name: string) => (WORDS.test(name) ? `「${name}」` : name);
/** 全角的数字、空格、减号都认 */
const plain = (s: string) => s.replace(/[０-９．－＋]/g, (c) => String.fromCharCode(c.charCodeAt(0) - 0xfee0)).replace(/[−–—]/g, '-').replace(/[\u3000\t]/g, ' ');
const NUM = '([-+]?\\d+(?:\\.\\d+)?|[-+]?\\.\\d+)';
const number = (s: string) => Number(s) + 0;
/** 很小的数不写成 1e-7：读回来要认得 */
const tidy = (v: number) => (/e/.test(String(v)) ? v.toFixed(20).replace(/\.?0+$/, '') : String(v));

type Known = { joints: Joint[]; poses: Record<string, Angles> };
/** 引号里的先换成记号，名字里有「到」、有空格也不会拆错 */
function hide(text: string): { text: string; name: (s: string) => string } {
  const kept: string[] = [];
  const out = text.replace(/「([^」]*)」/g, (_, n: string) => `\u0001${kept.push(n) - 1}\u0001`);
  return { text: out, name: (s) => s.trim().replace(/\u0001(\d+)\u0001/g, (_, i) => kept[Number(i)]) };
}

export function fromText(text: string, { joints, poses }: Known): Pick<Motion, 'start' | 'rows'> {
  const own = driven(joints);
  const list = text.split(/\r?\n/).map((raw, i) => {
    // # 后面是给人看的；引号里的是名字，原样留着
    const { text: s, name } = hide(raw.replace(/「[^」]*」|[#＃].*$/g, (m) => (m.startsWith('「') ? m : '')));
    return { n: i + 1, in: /^\s/.test(s), text: plain(s).trim(), name };
  }).filter((l) => l.text);
  let at: Angles = Object.fromEntries(own.map((j) => [j.id, j.drawn ?? 0]));
  let speed: number | null = null;
  let start: Motion['start'];
  const rows: Row[] = [];

  const jointOf = (name: string, line: number) => {
    const found = own.filter((j) => nameOf(j) === name);
    if (found.length > 1) throw new ScriptError(line, `有 ${found.length} 个关节都叫「${name}」，先改个名字`);
    if (found.length) return found[0];
    if (joints.some((j) => nameOf(j) === name)) throw new ScriptError(line, `「${name}」跟着别的关节转，不能单独写`);
    throw new ScriptError(line, own.length ? `没有叫「${name}」的关节。有：${own.map(nameOf).join('、')}` : '还没设关节');
  };
  /** 「肘 到 60 同时 肩 再转 20」「歇手」 */
  const place = (body: string, name: (s: string) => string, line: number): Row['to'] => {
    const pose = /^到\s*(.+)$/.exec(body);
    if (pose) {
      const n = name(pose[1]);
      if (!Object.hasOwn(poses, n)) throw new ScriptError(line, `没有叫「${n}」的姿势${Object.keys(poses).length ? `。有：${Object.keys(poses).join('、')}` : ''}`);
      return n;
    }
    const to: Angles = {};
    for (const part of body.split(/同时|[、，,]/)) {
      const m = new RegExp(`^(.+?)\\s*(到|再转)\\s*${NUM}\\s*(?:°|度)?$`).exec(part.trim());
      if (!m) throw new ScriptError(line, `看不懂「${name(part) || name(body)}」。写成「${quoted(own[0] ? nameOf(own[0]) : '肘')} 到 60」这样`);
      const j = jointOf(name(m[1]), line);
      if (to[j.id] !== undefined) throw new ScriptError(line, `「${nameOf(j)}」写了两遍`);
      const v = m[2] === '到' ? number(m[3]) : Math.round((at[j.id] + number(m[3])) * 1e6) / 1e6;
      if (Math.abs(v) > MOST_ANGLE) throw new ScriptError(line, `「${nameOf(j)}」要到 ${tidy(v)} 度，最多 ${MOST_ANGLE} 度`);
      to[j.id] = v;
    }
    return to;
  };
  const go = (to: Row['to']) => { at = { ...at, ...(typeof to === 'string' ? poses[to] : to) }; };

  const one = (l: (typeof list)[number]) => {
    const { text: s, name, n } = l;
    const wait = new RegExp(`^等\\s*${NUM}\\s*秒?$`).exec(s);
    if (wait) {
      const last = rows.at(-1);
      if (!last) throw new ScriptError(n, '「等」前面还没有动作');
      if (number(wait[1]) < 0) throw new ScriptError(n, '等的秒数不能是负的');
      // 重复时每一遍都是新的一行，不会改到前一遍
      last.hold = Math.round(((last.hold ?? 0) + number(wait[1])) * 1e6) / 1e6;
      return;
    }
    const fast = new RegExp(`^速度\\s*${NUM}(?:\\s*(?:度每秒|度/秒|°/s))?$`).exec(s);
    if (fast) {
      speed = number(fast[1]);
      if (!(speed > 0)) throw new ScriptError(n, '速度要比 0 大');
      return;
    }
    const timed = new RegExp(`^(.*?)\\s*用\\s*${NUM}\\s*秒?$`).exec(s);
    const seconds = timed ? number(timed[2]) : null;
    if (seconds !== null && seconds < SHORTEST) throw new ScriptError(n, `用的秒数至少 ${SHORTEST}`);
    const body = timed ? timed[1] : s;
    const to = body === '不动' ? {} : place(body, name, n);
    go(to);
    rows.push({ to, ...(seconds !== null ? { seconds } : speed !== null && body !== '不动' ? { speed } : { seconds: SECONDS }) });
    if (rows.length > MOST_ROWS) throw new ScriptError(n, `最多 ${MOST_ROWS} 行，重复展开以后超了`);
  };

  for (let i = 0; i < list.length; i++) {
    const l = list[i];
    if (l.in) throw new ScriptError(l.n, '这一行往里缩了，可是上面没有「重复」');
    const from = /^从\s*(.+)$/.exec(l.text);
    if (from) {
      if (rows.length || start !== undefined) throw new ScriptError(l.n, '「从」只能写在最前面，写一次');
      // 「从 举平」是姿势，「从 肩 到 90」是几度
      start = place(new RegExp(`(到|再转)\\s*${NUM}\\s*(?:°|度)?$`).test(from[1]) ? from[1] : `到 ${from[1]}`, l.name, l.n);
      go(start);
      continue;
    }
    const again = /^重复\s*(\d+)\s*[次遍]?\s*[:：]?$/.exec(l.text);
    if (!again) {
      one(l);
      continue;
    }
    const times = Number(again[1]);
    const inside: typeof list = [];
    while (list[i + 1]?.in) inside.push(list[++i]);
    if (!inside.length) throw new ScriptError(l.n, '要重复的写在下面，每行往里空一格');
    if (!times) throw new ScriptError(l.n, '至少重复 1 次');
    // 上限先看一眼：几万次的不真的去展开
    if (times * inside.length > MOST_ROWS * 4) throw new ScriptError(l.n, `最多 ${MOST_ROWS} 行，重复展开以后超了`);
    for (let k = 0; k < times; k++) for (const x of inside) one(x);
  }
  if (!rows.length) throw new ScriptError(0, '一个动作都没有');
  return { ...(start !== undefined && { start }), rows };
}

/** 表写成字。再读回来一模一样 */
export function toText(m: Pick<Motion, 'start' | 'rows'>, { joints }: Pick<Known, 'joints'>): string {
  const label = (id: string) => quoted(nameOf(joints.find((j) => j.id === id) ?? { id }));
  const say = (to: Row['to']) => (typeof to === 'string' ? `到 ${quoted(to)}` : Object.entries(to).map(([k, v]) => `${label(k)} 到 ${tidy(v)}`).join(' 同时 ') || '不动');
  const out: string[] = [];
  if (m.start !== undefined && (typeof m.start === 'string' || Object.keys(m.start).length)) out.push(typeof m.start === 'string' ? `从 ${quoted(m.start)}` : `从 ${say(m.start)}`);
  let speed: number | undefined;
  for (const r of m.rows) {
    if (r.speed !== undefined && r.speed !== speed) out.push(`速度 ${tidy((speed = r.speed))}`);
    out.push(`${say(r.to)}${r.speed === undefined ? ` 用 ${tidy(r.seconds ?? SECONDS)} 秒` : ''}`);
    if (r.hold) out.push(`等 ${tidy(r.hold)}`);
  }
  return out.join('\n');
}

/** 表头里的名字：逗号这些是分格的，换成空格；读回来照一样的规矩对 */
const cell = (s: string) => s.replace(/[,，;\t\n"]/g, ' ');
/** 「时间, 肩, 肘」一张表：点和点之间按直线连 */
export function fromTimes(text: string, { joints }: Pick<Known, 'joints'>): Pick<Motion, 'start' | 'rows'> {
  const own = driven(joints);
  const lines = text.replace(/^\ufeff/, '').split(/\r?\n/).map((s, i) => ({ n: i + 1, cells: s.split(/[,，;\t]/).map((c) => c.trim().replace(/^"(.*)"$/, '$1')) })).filter((l) => l.cells.some(Boolean));
  const [top, ...body] = lines;
  if (!top || body.length < 2) throw new ScriptError(0, '至少要一行名字、两行数：第一行写「时间, 肩, 肘」，下面每行一个时刻');
  const ids = top.cells.slice(1).map((c) => {
    const found = own.filter((j) => cell(nameOf(j)).trim() === c || j.id === c);
    if (found.length > 1) throw new ScriptError(top.n, `有 ${found.length} 个关节在表里都叫「${c}」，先改个名字`);
    if (found.length < 1) throw new ScriptError(top.n, `没有叫「${c}」的关节。有：${own.map(nameOf).join('、')}`);
    return found[0].id;
  });
  if (!ids.length || new Set(ids).size !== ids.length) throw new ScriptError(top.n, ids.length ? '同一个关节写了两列' : '除了时间，还要有关节那几列');
  if (body.length > MOST_ROWS + 1) throw new ScriptError(0, `最多 ${MOST_ROWS} 行，这里有 ${body.length - 1} 行`);
  const points = body.map(({ n, cells }) => {
    if (cells.length !== ids.length + 1) throw new ScriptError(n, `要 ${ids.length + 1} 个数，这里有 ${cells.length} 个`);
    const v = cells.map((c) => (plain(c).trim() === '' ? NaN : Number(plain(c))));
    if (!v.every(Number.isFinite)) throw new ScriptError(n, '有一格不是数');
    if (v.slice(1).some((x) => Math.abs(x) > MOST_ANGLE)) throw new ScriptError(n, `角度最多 ${MOST_ANGLE} 度`);
    return { n, t: v[0], to: Object.fromEntries(ids.map((id, i) => [id, v[i + 1]])) };
  });
  return {
    start: points[0].to,
    rows: points.slice(1).map((p, i) => {
      const seconds = Math.round((p.t - points[i].t) * 1e9) / 1e9;
      if (seconds < SHORTEST) throw new ScriptError(p.n, '时间要一行比一行大');
      return { to: p.to, seconds };
    }),
  };
}
/** 停着的那段也写一行，读回来走得一样 */
export function toTimes(m: Motion, { joints, poses }: Known): string {
  const own = driven(joints);
  const legs = legsOf(joints, poses, m);
  const line = (t: number, a: Angles) => [Math.round(t * 1e6) / 1e6, ...own.map((j) => Math.round(a[j.id] * 1e6) / 1e6)].join(', ');
  return [['时间', ...own.map((j) => cell(nameOf(j)))].join(', '), ...(legs.length ? [line(0, angleAt(legs, 0))] : []), ...legs.filter((l) => l.t2 > l.t0).flatMap((l) => [...(l.t1 > l.t0 ? [line(l.t1, l.to)] : []), ...(l.t2 > l.t1 ? [line(l.t2, l.to)] : [])])].join('\n');
}

/** 存成动作文件。姿势名换成那几个角度：文件里写不下姿势，别处不认得这个名字 */
export function toFile(m: Motion, { poses }: Pick<Known, 'poses'>): string {
  const to = (x: Row['to']) => (typeof x === 'string' ? poses[x] : x);
  return `${JSON.stringify({ ...m, ...(m.start !== undefined && { start: to(m.start) }), rows: m.rows.map((r) => ({ ...r, to: to(r.to) })) }, null, 1)}\n`;
}

/** 动作文件。关节按编号认，编号不对就按名字认 */
export function fromFile(text: string, { joints, poses }: Known): Motion {
  const bad = (why: string, line = 0) => new ScriptError(line, why);
  let raw: unknown;
  try {
    raw = JSON.parse(text);
  } catch {
    throw bad('这不是动作文件（pac.motion/1）');
  }
  const d = raw as Partial<Motion> | null;
  if (typeof d !== 'object' || d?.schema !== 'pac.motion/1' || !Array.isArray(d.rows) || !d.rows.length) throw bad('这不是动作文件（pac.motion/1）');
  const only = (x: object, known: string[], i: number) => { const k = Object.keys(x).find((n) => !known.includes(n)); if (k) throw bad(`有不认识的「${k}」。认识的有：${known.join('、')}`, i); };
  only(d, ['schema', 'name', 'start', 'rows', 'load'], 0);
  if (d.rows.length > MOST_ROWS) throw bad(`最多 ${MOST_ROWS} 行，这里有 ${d.rows.length} 行`);
  const own = driven(joints);
  const to = (x: unknown, i: number): Row['to'] => {
    if (typeof x === 'string') {
      if (!Object.hasOwn(poses, x)) throw bad(`没有叫「${x}」的姿势`, i);
      return x;
    }
    if (typeof x !== 'object' || x === null || Array.isArray(x)) throw bad('没写到哪', i);
    const out: Angles = {};
    for (const [k, v] of Object.entries(x)) {
      const byId = own.filter((q) => q.id === k);
      const found = byId.length ? byId : own.filter((q) => nameOf(q) === k);
      if (found.length > 1) throw bad(`有 ${found.length} 个关节都叫「${k}」，先改个名字`, i);
      const [j] = found;
      if (!j) throw bad(`没有叫「${k}」的关节。有：${own.map(nameOf).join('、')}`, i);
      if (typeof v !== 'number' || !Number.isFinite(v) || Math.abs(v) > MOST_ANGLE) throw bad(`「${nameOf(j)}」的角度不对`, i);
      if (Object.hasOwn(out, j.id)) throw bad(`「${nameOf(j)}」写了两遍`, i);
      out[j.id] = v;
    }
    return out;
  };
  const time = (v: unknown, i: number, what: string, least: number) => {
    if (v === undefined) return undefined;
    if (typeof v !== 'number' || !Number.isFinite(v) || v < least) throw bad(`${what}不对`, i);
    return v;
  };
  const rows = d.rows.map((r: Partial<Row> | null, k) => {
    const i = k + 1;
    if (typeof r !== 'object' || r === null) throw bad('这一行看不懂', i);
    only(r, ['to', 'seconds', 'speed', 'hold'], i);
    const [seconds, speed, hold] = [time(r.seconds, i, '用几秒', SHORTEST), time(r.speed, i, '速度', 1e-9), time(r.hold, i, '停几秒', 0)];
    if ((seconds === undefined) === (speed === undefined)) throw bad('用几秒和速度，要写一样，只写一样', i);
    return { to: to(r.to, i), ...(seconds !== undefined ? { seconds } : { speed }), ...(hold && { hold }) };
  });
  const { load } = d;
  if (load !== undefined) {
    const at: unknown = (load as Motion['load'] | null)?.at;
    if (typeof load !== 'object' || load === null || load.grams === undefined || (load.on !== undefined && typeof load.on !== 'string') || (at !== undefined && !(Array.isArray(at) && at.length === 3 && at.every(Number.isFinite)))) throw bad('手上拿的（load）写得不对');
    only(load, ['grams', 'on', 'at'], 0);
  }
  // 自己放的件，编号只在那张台面上算数：换一张就是别的件了，拿在哪要重新点
  const { on, at: _, ...bare } = load ?? {};
  const held = /^own-\d+$/.test(on ?? '') ? bare as Motion['load'] : load;
  return { schema: 'pac.motion/1', name: typeof d.name === 'string' && d.name.trim() ? d.name.trim().slice(0, 60) : '动作 1', ...(d.start !== undefined && { start: to(d.start, 0) }), rows, ...(held && { load: held }) };
}
/** 看着像哪一种，就按哪一种读 */
export function read(text: string, known: Known): Pick<Motion, 'start' | 'rows'> & { name?: string } {
  // 空行留着：报错说的是文件里的第几行
  const s = text.trim();
  if (s.startsWith('{')) return fromFile(s, known);
  return /^\ufeff?"?(时间|time|t)"?\s*[,，;\t]/i.test(s) ? fromTimes(text, known) : fromText(text, known);
}
