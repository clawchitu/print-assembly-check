// 设一个关节时，猜哪些件跟着转。只是猜：页面写「猜」，拖一下就看得出，人点一下能改。
// 办法：螺丝、销穿过谁，谁就和它连在一起；套在这根轴上的不算连着，那正是要转的地方。没有螺丝的，看它和哪边贴的面大。
import { type Feature, type Round, isRound } from '../assemble/features';
import { type Piece, onTable } from '../assemble/mate';
import { type Pose, dot, flat, len, placed, sub, unit } from '../assemble/pose';
import type { Vec3 } from '../model/types';

export interface Axis { point: Vec3; dir: Vec3 }
/** 两个件挨着的一处：套在一根轴上（bolt），或者面贴着面，这时 line 是面朝哪、area 是贴了多大 */
interface Tie { a: string; b: string; bolt: boolean; line: Axis; area: number }
/** 件上套得住轴的地方，和它们挨着的地方 */
export interface Layout { ties: Tie[]; rounds: { id: string; line: Axis }[]; /** 销、螺栓、螺母这种只绕着一根轴长的小件：别的件套在它上面转，它自己不算底座 */ pins: string[]; /** 每个件多大：方框的对角 */ bulk: Record<string, number> }

const STRAIGHT = 1e-4;
/** 轴和孔差这么多毫米以内算套着：过孔比螺丝大一点 */
const LOOSE = 1;
const PRESSED = 1.5;
/** 两根轴线错开多少还算一根 */
const ASIDE = 0.1;
/** 套进去这么多才算 */
const DEEP = 0.5;
/** 两个面隔这么近算贴着 */
const FLUSH = 0.15;
/** 贴着的面离这根轴这么近，就是绕着它磨的那一对 */
const NEAR = 15;
/** 两边在这根轴线上的孔和轴，隔这么远以内算一处 */
const REACH = 40;
/** 一边贴的面是另一边的几倍，才算跟那边走 */
const MOST = 3;

const apart = (l: Axis, p: Vec3) => len(flat(sub(p, l.point), l.dir));
const alike = (a: Axis, b: Axis, tilt: number, off: number) => Math.abs(dot(a.dir, b.dir)) > 1 - tilt && apart(a, b.point) < off;
/** 是不是同一根轴线 */
export const sameLine = (a: Axis, b: Axis) => alike(a, b, 1e-3, 0.3);
/** 沿 n 从哪到哪 */
const span = (f: Round, n: Vec3) => f.ends.map((e) => dot(e.at, n)).sort((x, y) => x - y);

/** 件在台上占的那个方框 */
function boxOf(pose: Pose, { min, max }: { min: Vec3; max: Vec3 }) {
  const all = [0, 1, 2, 3, 4, 5, 6, 7].map((i) => placed(pose, [i & 1 ? max[0] : min[0], i & 2 ? max[1] : min[1], i & 4 ? max[2] : min[2]]));
  return [0, 1, 2].map((k) => [Math.min(...all.map((p) => p[k])), Math.max(...all.map((p) => p[k]))]);
}
type Box = ReturnType<typeof boxOf>;
const meet = (a: Box, b: Box) => a.every(([lo, hi], k) => lo < b[k][1] + FLUSH && b[k][0] < hi + FLUSH);

/** 横着比最粗的孔、轴大不出这么多倍的，是螺栓、螺母、垫圈、轴承一类：六角头、螺母的尖到尖约 2 倍，垫圈、轴承到 3 倍 */
const STOUT = 3.2;
/** 所有的孔和轴都在一根线上，件横着也不大。宁可多认：认多了是多问人，认少了是把整台机器当成绕着螺栓转 */
function isPin({ features: { features, box } }: Piece): boolean {
  const all = features.filter(isRound);
  const thick = Math.max(0, ...all.map((f) => f.drawn_diameter));
  if (!thick || !all.every((f) => sameLine(all[0].axis, f.axis))) return false;
  const dir = unit(all[0].axis.dir);
  const size = box.max.map((v, i) => v - box.min[i]);
  // 方框横着量：轴朝哪个方向，就看另外两个方向
  return size.every((v, i) => Math.abs(dir[i]) > 0.7 || v <= thick * STOUT + Math.hypot(...size) * Math.abs(dir[i]));
}

export function layoutOf(pieces: Piece[]): Layout {
  const all = pieces.map((p) => {
    const on: Feature[] = p.features.features.map((f) => onTable(p.pose, f));
    return { id: p.id, box: boxOf(p.pose, p.features.box), rounds: on.filter(isRound), planes: on.flatMap((f) => (isRound(f) ? [] : [f])) };
  });
  const out: Tie[] = [];
  for (const [i, a] of all.entries()) {
    for (const b of all.slice(i + 1)) {
      if (!meet(a.box, b.box)) continue;
      for (const [x, y] of [[a, b], [b, a]]) {
        for (const s of x.rounds) {
          if (s.kind !== 'shaft') continue;
          const line = { point: s.axis.point, dir: unit(s.axis.dir) };
          for (const h of y.rounds) {
            const gap = h.drawn_diameter - s.drawn_diameter;
            if (h.kind !== 'hole' || gap <= -PRESSED || gap >= LOOSE || !alike(line, h.axis, STRAIGHT, ASIDE)) continue;
            const [m, n] = [span(s, line.dir), span(h, line.dir)];
            if (Math.min(m[1], n[1]) - Math.max(m[0], n[0]) >= DEEP) out.push({ a: a.id, b: b.id, bolt: true, line, area: 0 });
          }
        }
      }
      for (const p of a.planes) {
        for (const q of b.planes) {
          if (dot(p.normal, q.normal) >= -1 + STRAIGHT || Math.abs(dot(sub(p.point, q.point), p.normal)) >= FLUSH) continue;
          const small = p.area < q.area ? p : q;
          out.push({ a: a.id, b: b.id, bolt: false, line: { point: small.point, dir: unit(small.normal) }, area: small.area });
        }
      }
    }
  }
  return { ties: out, rounds: all.flatMap((p) => p.rounds.map((f) => ({ id: p.id, line: { point: f.axis.point, dir: unit(f.axis.dir) } }))), pins: pieces.filter(isPin).map((p) => p.id), bulk: Object.fromEntries(pieces.map((p) => [p.id, len(sub(p.features.box.max, p.features.box.min))])) };
}

export interface Guess {
  /** 跟着转的 */
  moves: string[];
  /** 装在哪个件上。这根轴线上没有别的件，就是不知道 */
  base: string | null;
  /** 这根轴线另一边有几摊 */
  sides: number;
  /** 也在这根轴线上的件，连着点的那个一起动的也算 */
  beside: string[];
  /** 说不准跟谁走的 */
  lost: string[];
  /** 连成一圈：装在上面的只剩一根销，这根轴线上别的件绕一圈都跟着点的那个走了。这是其中一个，它才是底座 */
  ring: string | null;
  /** 拿掉这个件以后，还和点的那个连在一起的：连成一圈的时候，圈上别的件 */
  around: (without: string) => string[];
}
/**
 * 人点的那个件会转，哪些跟着它。连成一圈的（四连杆）分不开，会多猜，要人改。
 * pool：现在和它在同一节里的（别的关节带走的不在里面）；axes：别的关节的轴，那里也断开
 */
export function guessMoves({ ties, rounds, pins, bulk }: Layout, pool: string[], clicked: string, axis: Axis, axes: Axis[]): Guess {
  const cut = [axis, ...axes];
  /** 正套在这根轴上的，和绕着它磨的面：转的时候两边会错开，不算连着 */
  const slides = (t: Tie, j: Axis) => alike(j, t.line, 1e-3, t.bolt ? 0.3 : NEAR);
  const inside = ties.filter((t) => pool.includes(t.a) && pool.includes(t.b));
  const firm = inside.filter((t) => !cut.some((j) => slides(t, j)));
  const lump = (id: string, without?: string) => {
    const seen = [id];
    for (const at of seen) for (const t of firm) if (t.bolt && (t.a === at || t.b === at)) for (const b of [t.a, t.b]) if (b !== without && !seen.includes(b)) seen.push(b);
    return seen;
  };
  const own = (id: string) => rounds.filter((r) => r.id === id && sameLine(axis, r.line)).map((r) => dot(r.line.point, axis.dir));
  const moving = new Set(lump(clicked));
  const lumps: string[][] = [];
  for (const id of pool) if (!moving.has(id) && !lumps.some((l) => l.includes(id))) lumps.push(lump(id));
  const touch = (list: Tie[], l: string[], side: Set<string>) => list.filter((t) => (l.includes(t.a) && side.has(t.b)) || (l.includes(t.b) && side.has(t.a)));
  /** 光是销、螺丝的一摊，不如别的件像底座 */
  const big = (l: string[]) => Math.max(...l.map((id) => bulk[id]));
  const bare = (l: string[]) => l.every((id) => pins.includes(id));
  lumps.sort((x, y) => Number(bare(x)) - Number(bare(y)) || y.length - x.length || big(y) - big(x));
  // 装在哪：也有孔或轴在这根轴线上、离得不远的，挑最大的一摊
  const mine = [...moving].flatMap(own);
  const by = (id: string, at: number[]) => own(id).some((x) => at.some((y) => Math.abs(x - y) < REACH));
  const near = pool.filter((id) => !moving.has(id) && by(id, mine));
  const across = lumps.filter((l) => l.some((id) => near.includes(id)));
  const still = across[0] ?? [];
  const base = still.find((id) => near.includes(id)) ?? null;
  const rest = new Set(still);
  // 剩下的一摊一摊看：只挨着一边的跟那边走，从挨得最多的开始。两边都挨着的说不准，留给人
  let left = lumps.filter((l) => l !== still);
  for (;;) {
    const area = (l: string[], side: Set<string>) => touch(firm, l, side).reduce((sum, t) => sum + t.area, 0);
    const best = left.map((l) => ({ l, on: area(l, moving), off: area(l, rest) })).filter((x) => x.on > MOST * x.off || x.off > MOST * x.on).sort((x, y) => Math.max(y.on, y.off) - Math.max(x.on, x.off))[0];
    if (!best) break;
    for (const id of best.l) (best.on > best.off ? moving : rest).add(id);
    left = left.filter((l) => l !== best.l);
  }
  const beside = pool.filter((id) => id !== clicked && by(id, own(clicked)));
  // 螺丝压着的舵盘也在这根轴线上、也该跟着：可是没有一个像样的底座，就分不清，按连成一圈算
  const round = beside.filter((id) => moving.has(id) && !pins.includes(id));
  // 和点的那个件锁死的：两处以上不同的轴线穿在一起，转不开。只穿一处的，绕着它还能转
  const rigid = new Set([clicked]);
  const bolts = firm.filter((t) => t.bolt);
  for (let grown = true; grown; ) {
    grown = false;
    const held = bolts.filter((t) => rigid.has(t.a) || rigid.has(t.b)).map((t) => t.line);
    for (const id of moving) {
      const at = rigid.has(id) ? [] : bolts.filter((t) => (t.a === id || t.b === id) && held.some((l) => sameLine(l, t.line)));
      if (!at.some((t) => !sameLine(at[0].line, t.line))) continue;
      rigid.add(id);
      grown = true;
    }
  }
  // 转轴那一摊长什么样都有（带横孔的、卡着开口销或轴挡的），不看它：这根轴上别的件跟着一起转，却没锁死在一起，还比它大，就是绕了一圈。光轴再长也不算大
  const hub = still.filter((id) => !pins.includes(id));
  const ring = base ? (round.find((id) => !hub.length || (big(hub) < bulk[id] && !rigid.has(id))) ?? null) : null;
  /** 粘在圈上、没有螺丝的也算：直接挨着圈、又没锁在底座那边的，连同锁在它上面的。再往外挨着的不追，不然一路问到座上 */
  const around = (without: string) => {
    const ring = lump(clicked, without);
    const far = lump(without, clicked);
    const stuck = firm.flatMap((t) => (ring.includes(t.a) ? [t.b] : ring.includes(t.b) ? [t.a] : [])).filter((id) => !far.includes(id));
    return [...new Set([...ring, ...stuck.flatMap((id) => lump(id, without))])];
  };
  return { moves: pool.filter((id) => moving.has(id)), base, sides: across.length, beside, lost: left.flat(), ring, around };
}
