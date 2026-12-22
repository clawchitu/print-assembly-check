// 剖面切在哪里：朝哪边切，要不要往外让。
import type { Vec3 } from './types';

/** 镜头的标准角度 */
export const AZ = -62;
export const EL = 16;

const dot = (a: Vec3, b: Vec3) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];

/** 过轴线、最朝着相机的那个切面方向。先在坐标轴里挑，斜着的轴挑不到，就用视线去掉沿轴的那一份 */
export function cutNormal(dir: Vec3, az = AZ, el = EL): Vec3 {
  const [a, e] = [(az * Math.PI) / 180, (el * Math.PI) / 180];
  // 从看的地方指向相机
  const eye: Vec3 = [Math.cos(e) * Math.cos(a), Math.cos(e) * Math.sin(a), Math.sin(e)];
  const all: Vec3[] = [[1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1], [0, 0, -1]];
  const score = (n: Vec3) => dot(n, eye);
  return all
    .filter((n) => Math.abs(dot(n, dir)) < 1e-3 * Math.hypot(...dir))
    .sort((a, b) => score(b) - score(a))[0] ?? across(dir, eye);
}
function across(dir: Vec3, eye: Vec3): Vec3 {
  const len = Math.hypot(...dir);
  const u = dir.map((x) => x / len);
  const strip = (v: Vec3) => {
    const along = v[0] * u[0] + v[1] * u[1] + v[2] * u[2];
    return v.map((x, i) => x - along * u[i]) as Vec3;
  };
  let n = strip(eye);
  // 正好顺着轴看过去，哪边都一样
  if (Math.hypot(...n) < 1e-3) n = strip([1, 0, 0]);
  const m = Math.hypot(...n);
  return n.map((x) => x / m) as Vec3;
}

/** 剖面至少要切进件里这么深，不然等于没剖 */
const BITE = 0.5;

/**
 * 标出来的地方不能正好在被切掉的那半里：切面朝镜头让多少毫米，让到露得出来。
 * boxes：说的那几个件的外框。让到它们外面就什么都没剖开了，宁可少让
 */
export function cutOut(axis: { point: Vec3; dir: Vec3 }, points: Vec3[], boxes: [Vec3, Vec3][]): number {
  const n = cutNormal(axis.dir);
  const from = dot(axis.point, n);
  const need = Math.max(0, ...points.map((p) => dot(p, n) - from));
  const far = Math.max(...boxes.map(([lo, hi]) => dot(n.map((x, i) => (x > 0 ? hi[i] : lo[i])) as Vec3, n) - from));
  return Math.max(0, Math.min(need, far - BITE));
}
