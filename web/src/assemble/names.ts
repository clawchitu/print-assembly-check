// 一处孔、轴、平面叫什么：孔和轴按直径，平面按朝哪边、在哪里。上下左右前后按打开时的镜头说，件挪了、转了跟着变。
import type { Vec3 } from '../model/types';
import type { PartGeometry } from '../three/loader';
import { type Feature, type Plane, isRound } from './features';
import { EYE } from './layout';
import { type Piece, onTable } from './mate';
import { deepOf } from './patch';
import { add, dot, scale, unit } from './pose';
import { dia } from './words';

const AXES: Vec3[] = [[1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0]];
const toward = (v: Vec3, of: Vec3[]) => of.reduce((a, b) => (dot(b, v) > dot(a, v) ? b : a));
const FRONT = toward(EYE.NEAR, AXES);
const RIGHT = toward(EYE.RIGHT, AXES.filter((a) => dot(a, FRONT) === 0));
const DIRS: { dir: Vec3; face: string; into: string; to: string }[] = [
  { dir: [0, 0, 1], face: '顶面', into: '往下', to: '上' },
  { dir: [0, 0, -1], face: '底面', into: '往上', to: '下' },
  { dir: RIGHT, face: '右侧面', into: '往里', to: '右' },
  { dir: scale(RIGHT, -1), face: '左侧面', into: '往里', to: '左' },
  { dir: FRONT, face: '前面', into: '往里', to: '前' },
  { dir: scale(FRONT, -1), face: '后面', into: '往里', to: '后' },
];
/** 差这么多以内算在同一个位置 */
const SAME = 0.5;

const middle = (f: Feature): Vec3 => (isRound(f) ? scale(add(f.ends[0].at, f.ends[1].at), 0.5) : f.point);

function base(g: PartGeometry, raw: Feature, f: Feature): string {
  if (isRound(f)) return `${f.kind === 'hole' ? '孔' : '轴'} ${dia(f.drawn_diameter)}　长 ${f.length.toFixed(1)}`;
  const n = unit(f.normal);
  const [a, b] = [...DIRS].sort((x, y) => dot(y.dir, n) - dot(x.dir, n));
  if (dot(a.dir, n) < 0.98) return `斜面，朝${a.to}${dot(b.dir, n) > 0.1 ? `偏${b.to}` : ''}`;
  const deep = deepOf(g, raw as Plane);
  return deep < 0.05 ? a.face : `${a.face}${a.into} ${deep.toFixed(1)} mm`;
}

/** 叫法一样的几处，按左右、前后、上下说清是哪个 */
function apart(list: Feature[], ways = [{ dir: scale(RIGHT, -1), lo: '左', hi: '右' }, { dir: FRONT, lo: '前', hi: '后' }, { dir: [0, 0, 1] as Vec3, lo: '上', hi: '下' }]): string[] {
  if (list.length === 1) return [''];
  const spread = (w: (typeof ways)[number]) => {
    const all = list.map((f) => dot(middle(f), w.dir));
    return Math.max(...all) - Math.min(...all);
  };
  const way = [...ways].sort((a, b) => spread(b) - spread(a))[0];
  if (!way || spread(way) < SAME) return list.map((_, i) => `，第 ${i + 1} 处`);
  const groups: Feature[][] = [];
  for (const f of [...list].sort((a, b) => dot(middle(b), way.dir) - dot(middle(a), way.dir))) {
    const last = groups.at(-1);
    if (last && dot(middle(last[0]), way.dir) - dot(middle(f), way.dir) < SAME) last.push(f);
    else groups.push([f]);
  }
  const rest = ways.filter((w) => w !== way);
  const names = new Map<Feature, string>();
  groups.forEach((g, i) => {
    const where = groups.length === 2 ? `，靠${i ? way.hi : way.lo}` : `，从${way.lo}数第 ${i + 1} 个`;
    apart(g, rest).forEach((more, k) => names.set(g[k], where + more));
  });
  return list.map((f) => names.get(f)!);
}

/** 这几处各叫什么，不重样。只在给的这几处里分左右前后：清单里没有的不算数 */
export function namesOf(p: Piece, g: PartGeometry, some: Feature[]): Map<string, string> {
  const same = new Map<string, Feature[]>();
  for (const raw of some) {
    const f = onTable(p.pose, raw);
    const k = base(g, raw, f);
    same.set(k, [...(same.get(k) ?? []), f]);
  }
  return new Map([...same].flatMap(([k, list]) => apart(list).map((more, i) => [list[i].id, k + more] as const)));
}
/** 贴着外边的面：人先认得这些 */
export const isOuter = (name: string) => DIRS.some((d) => name.startsWith(d.face) && !name.startsWith(d.face + d.into));

/** 件往哪边走：「从上往下」。斜着的写最像的那一边 */
export function headed(v: Vec3): string {
  const n = unit(v);
  const to = DIRS.reduce((a, b) => (dot(b.dir, n) > dot(a.dir, n) ? b : a));
  const from = DIRS.find((d) => dot(d.dir, to.dir) < -0.5)!;
  return `${dot(to.dir, n) < 0.98 ? '斜着，大致' : ''}从${from.to}往${to.to}`;
}
