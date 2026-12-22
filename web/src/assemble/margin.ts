// 「余量小」说的是哪两个面：引擎给一个点、往哪边量、差多少，两边各是哪一处从特征里找。
import type { Issue } from '../model/model';
import type { Vec3 } from '../model/types';
import type { PartGeometry } from '../three/loader';
import { wayOf } from './ask';
import { type Feature, isRound } from './features';
import { onTable } from './mate';
import { featuresAt } from './patch';
import { type Pose, add, dot, flat, home, len, placed, sub, turned, unit } from './pose';
import { type Step, type Table, pieceOf } from './table';

export interface Side {
  instance: string;
  /** null：不是认得出的孔、轴、平面 */
  feature: string | null;
}
export interface Margin {
  sides: [Side, Side];
  now: number;
  need: number;
  /** 就是人贴在一起的那两个面 */
  mated: boolean;
}

/** base：底座现在的姿态，引擎的点是相对它的 */
export function marginOf(t: Table, step: Step, base: readonly number[], issue: Issue, geometry: (id: string) => PartGeometry | undefined): Margin | null {
  const { anchors = [], limits = [], measurements = [], subject } = issue.raw;
  const a = anchors.find((x) => x.part && x.measurement);
  const now = measurements.find((m) => m.key === a?.measurement)?.value;
  const limit = limits.find((l) => l.measurement === a?.measurement && (l.op === '>=' || l.op === '>'));
  const mine = subject?.part;
  if (issue.category !== 'low_margin' || !a?.part || !mine || now === undefined || !limit || ![a.part, mine].every((id) => t.pieces.some((p) => p.id === id))) return null;
  const { beside = [], direction } = issue.raw.details ?? {};
  let [theirs, own]: (Feature | null)[] = [null, null];
  if (direction) {
    const at = placed(base as Pose, a.at);
    const to = unit(turned(base as Pose, direction));
    // 量的时候这一件离到位还差一段，又往那边挪了一个空的距离：都退回去，才是它现在的位置
    const left = beside.find((x: { part: string; of: string; kind: string }) => x.part === a.part && x.of === mine && x.kind === 'gap')?.remaining_mm ?? 0;
    const near = add(at, to, -now);
    const [them, us] = [facing(t, a.part, geometry, at, to, -1), facing(t, mine, geometry, left ? add(near, unit(wayOf(t, step)), left) : near, to, 1)];
    // 空很小的时候，斜着量也是这个数，方向不一定正对着面：先找互相对着的一对，没有才各认各的，那时要正对着
    const [pair] = them.flatMap((x) => us.filter((y) => opposed(x.f, y.f)).map((y) => ({ x, y }))).sort((p, q) => q.x.fit + q.y.fit - p.x.fit - p.y.fit);
    const alone = (all: Facing[]) => all.find((x) => x.fit > 0.9)?.f ?? null;
    [theirs, own] = pair ? [pair.x.f, pair.y.f] : [alone(them), alone(us)];
  }
  return {
    sides: [{ instance: a.part, feature: theirs?.id ?? null }, { instance: mine, feature: own?.id ?? null }],
    now,
    need: limit.value,
    mated: !step.air?.mm && step.mates.some((m) => m.mine === own?.id && m.to.instance === a.part && m.to.feature === theirs?.id),
  };
}

/** f：台上的样子；fit：多正地朝着量的方向，1 是正对着 */
interface Facing {
  f: Feature;
  fit: number;
}
/** 引擎的点常落在棱边上，那里不止一处：只要朝着量的方向的，最正的在前。side：1 顺着它，-1 迎着它 */
function facing(t: Table, id: string, geometry: (id: string) => PartGeometry | undefined, at: Vec3, to: Vec3, side: 1 | -1): Facing[] {
  const g = geometry(id);
  const { pose, features } = pieceOf(t, id);
  if (!g) return [];
  const fit = (f: Feature) => {
    if (!isRound(f)) return dot(unit(f.normal), to) * side;
    // 圆的看轴是不是横着，再看点在不在朝着的那半边；孔的料在外面，面朝里
    const out = flat(sub(at, f.axis.point), unit(f.axis.dir));
    return dot(out, to) * side * (f.kind === 'hole' ? -1 : 1) > 0 ? len(flat(to, unit(f.axis.dir))) : 0;
  };
  return featuresAt(g, features, home(pose, at), 0.05).map((own) => onTable(pose, own)).map((f) => ({ f, fit: fit(f) })).filter((x) => x.fit > 0.2).sort((x, y) => y.fit - x.fit);
}
/** 两边的面对着面：平面对平面反着，圆的和圆的轴同向，圆的和平面轴躺在面上 */
function opposed(a: Feature, b: Feature): boolean {
  const n = (f: Feature) => unit(isRound(f) ? f.axis.dir : f.normal);
  const c = dot(n(a), n(b));
  return isRound(a) !== isRound(b) ? Math.abs(c) < 0.1 : isRound(a) ? Math.abs(c) > 0.9 : c < -0.9;
}
