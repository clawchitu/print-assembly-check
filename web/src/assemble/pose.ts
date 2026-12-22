// 件摆在哪：刚体变换，3 行 4 列按行写（docs/features-format.md「文件、件、姿态」）。全用双精度，不经过 3D 那边的单精度。
import type { Pose, Vec3 } from '../model/types';

export type { Pose };
export const HERE: Pose = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0];

export const add = (a: Vec3, b: Vec3, k = 1): Vec3 => [a[0] + b[0] * k, a[1] + b[1] * k, a[2] + b[2] * k];
export const sub = (a: Vec3, b: Vec3): Vec3 => add(a, b, -1);
export const scale = (a: Vec3, k: number): Vec3 => [a[0] * k, a[1] * k, a[2] * k];
export const dot = (a: Vec3, b: Vec3) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
export const cross = (a: Vec3, b: Vec3): Vec3 => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
export const len = (a: Vec3) => Math.hypot(...a);
export const unit = (a: Vec3): Vec3 => scale(a, 1 / len(a));
/** 去掉沿 n 的那一份，n 是单位向量 */
export const flat = (a: Vec3, n: Vec3): Vec3 => add(a, n, -dot(a, n));

/** 方向跟着转，不挪 */
export const turned = (p: Pose, v: Vec3): Vec3 => [
  p[0] * v[0] + p[1] * v[1] + p[2] * v[2],
  p[4] * v[0] + p[5] * v[1] + p[6] * v[2],
  p[8] * v[0] + p[9] * v[1] + p[10] * v[2],
];
/** placed 反过来：台上的点在零件自己的坐标里是哪 */
export const home = (p: Pose, v: Vec3): Vec3 => {
  const [x, y, z] = [v[0] - p[3], v[1] - p[7], v[2] - p[11]];
  return [p[0] * x + p[4] * y + p[8] * z, p[1] * x + p[5] * y + p[9] * z, p[2] * x + p[6] * y + p[10] * z];
};
export const placed = (p: Pose, v: Vec3): Vec3 => add(turned(p, v), [p[3], p[7], p[11]]);

const make = (x: Vec3, y: Vec3, z: Vec3, t: Vec3): Pose => [x[0], y[0], z[0], t[0], x[1], y[1], z[1], t[1], x[2], y[2], z[2], t[2]];

export const moved = (p: Pose, by: Vec3): Pose => [p[0], p[1], p[2], p[3] + by[0], p[4], p[5], p[6], p[7] + by[1], p[8], p[9], p[10], p[11] + by[2]];

/** 绕过 at、方向 n（单位向量）的线再转 angle（弧度） */
export function spun(p: Pose, at: Vec3, n: Vec3, angle: number): Pose {
  const [c, s] = [Math.cos(angle), Math.sin(angle)];
  const rot = (v: Vec3): Vec3 => add(add(scale(v, c), cross(n, v), s), n, dot(n, v) * (1 - c));
  // 转很多次也还是刚体：每次重新摆正
  const x = unit(rot([p[0], p[4], p[8]]));
  const y = unit(flat(rot([p[1], p[5], p[9]]), x));
  return make(x, y, cross(x, y), add(at, rot(sub([p[3], p[7], p[11]], at))));
}

/** 从 from 到 to 要绕 n 转多少，都是垂直于 n 的方向 */
export const angleTo = (from: Vec3, to: Vec3, n: Vec3) => Math.atan2(dot(cross(from, to), n), dot(from, to));

/** 转最少的角度，让件上朝 from 的方向改朝 to。绕件上的 at 转（世界坐标），这一点不动 */
export function facing(p: Pose, from: Vec3, to: Vec3, at: Vec3): Pose {
  const [a, b] = [unit(from), unit(to)];
  const n = cross(a, b);
  // 反着、或者差一点点就反着：先绕一根垂直的线翻过来，再转剩下的那一点。直接转的话，转轴是从很小的数里算出来的，不准
  if (dot(a, b) < 0 && len(n) < 1e-3) {
    const over = unit(flat(Math.abs(a[2]) < 0.9 ? [0, 0, 1] : [1, 0, 0], a));
    return facing(spun(p, at, over, Math.PI), scale(a, -1), b, at);
  }
  return len(n) < 1e-15 ? p : spun(p, at, unit(n), angleTo(a, b, unit(n)));
}
