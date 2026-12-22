// 网格上哪几个三角是这个平面：清单里指着它时，整块亮出来；在 3D 里点到哪个面也靠它认。
import type { Vec3 } from '../model/types';
import type { PartGeometry } from '../three/loader';
import { type Feature, type Features, type Plane, isRound } from './features';
import { cross, dot, len, sub, unit } from './pose';

type Tri = [Vec3, Vec3, Vec3];
const OFF = 0.02;
const done = new WeakMap<PartGeometry, Map<string, Tri[]>>();
const key = (p: Vec3) => p.map((x) => Math.round(x * 200)).join();

/** 点在不在这个三角里（已经在同一个平面上） */
function inside(p: Vec3, [a, b, c]: Tri, n: Vec3, off = OFF) {
  const s = [[a, b], [b, c], [c, a]].map(([u, v]) => dot(cross(sub(v, u), sub(p, u)), n) / Math.max(len(sub(v, u)), 1e-9));
  return s.every((x) => x > -off) || s.every((x) => x < off);
}
const away = (p: Vec3, t: Tri) => Math.min(...t.map((v) => len(sub(v, p))));

/** 零件自己的坐标。同一个高度上可能有好几块，只要连着的那一块 */
export function patchOf(g: PartGeometry, f: Plane): Tri[] {
  const all = done.get(g) ?? done.set(g, new Map()).get(g)!;
  const kept = all.get(f.id);
  if (kept) return kept;
  const n = unit(f.normal);
  const h = dot(n, f.point);
  const at = (i: number): Vec3 => [g.pos[i * 3], g.pos[i * 3 + 1], g.pos[i * 3 + 2]];
  const tris: Tri[] = [];
  for (let i = 0; i < g.idx.length; i += 3) {
    const t: Tri = [at(g.idx[i]), at(g.idx[i + 1]), at(g.idx[i + 2])];
    if (t.some((v) => Math.abs(dot(n, v) - h) > OFF)) continue;
    const m = cross(sub(t[1], t[0]), sub(t[2], t[0]));
    if (len(m) > 1e-9 && dot(unit(m), n) > 0.9995) tris.push(t);
  }
  const by = new Map<string, number[]>();
  tris.forEach((t, i) => t.forEach((v) => by.set(key(v), [...(by.get(key(v)) ?? []), i])));
  const from = tris.findIndex((t) => inside(f.point, t, n));
  const start = from >= 0 ? from : tris.reduce((a, t, i) => (a < 0 || away(f.point, t) < away(f.point, tris[a]) ? i : a), -1);
  const seen = new Set(start < 0 ? [] : [start]);
  for (const i of seen) for (const v of tris[i]) for (const j of by.get(key(v))!) seen.add(j);
  const out = [...seen].map((i) => tris[i]);
  all.set(f.id, out);
  return out;
}

const edge = new WeakMap<PartGeometry, Map<string, number>>();
/** 这个平面离件的外边多深：沿它的法线，件最远伸到哪。不能拿包围盒的角算，斜的时候那里没有料 */
export function deepOf(g: PartGeometry, f: Plane): number {
  const all = edge.get(g) ?? edge.set(g, new Map()).get(g)!;
  if (!all.has(f.id)) {
    const [x, y, z] = unit(f.normal);
    let out = -Infinity;
    for (let i = 0; i < g.pos.length; i += 3) out = Math.max(out, g.pos[i] * x + g.pos[i + 1] * y + g.pos[i + 2] * z);
    all.set(f.id, out - dot([x, y, z], f.point));
  }
  return all.get(f.id)!;
}

/** p（零件自己的坐标）在哪几处上：棱边上不止一处。平面在前，off 是离开多少还算在上面 */
export function featuresAt(g: PartGeometry, all: Features, p: Vec3, off = OFF): Feature[] {
  const on = (f: Feature) => {
    if (!isRound(f)) return Math.abs(dot(unit(f.normal), sub(p, f.point))) <= off && patchOf(g, f).some((t) => inside(p, t, unit(f.normal), off));
    const n = unit(f.axis.dir);
    const v = sub(p, f.axis.point);
    const along = f.ends.map((e) => dot(sub(e.at, f.axis.point), n)).sort((a, b) => a - b);
    const z = dot(v, n);
    return z > along[0] - off && z < along[1] + off && Math.abs(len(sub(v, [n[0] * z, n[1] * z, n[2] * z])) - f.drawn_diameter / 2) < 0.1;
  };
  return [...all.features.filter((f) => !isRound(f) && on(f)), ...all.features.filter((f) => isRound(f) && on(f))];
}
/** 点到了件上的 p，是哪一处 */
export const featureAt = (g: PartGeometry, all: Features, p: Vec3): Feature | null => featuresAt(g, all, p)[0] ?? null;
