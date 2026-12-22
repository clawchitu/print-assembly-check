// 零件上能拿来对位的地方，`pac features` 写的（pac.features/1，见 docs/features-format.md）。坐标都是零件自己的。
import type { Vec3 } from '../model/types';

export interface End {
  kind: 'open' | 'bottom' | 'narrows' | 'shoulder' | 'unclear';
  /** 圆柱面到这里为止 */
  at: Vec3;
  /** 算上倒角到这里为止 */
  mouth: Vec3;
  chamfer: { diameter: number; depth: number } | null;
}
interface Common {
  id: string;
  /** false：能让人选，不能自动吸上去 */
  certain: boolean;
  doubts: { code: string; text: string }[];
}
export interface Round extends Common {
  kind: 'hole' | 'shaft';
  line: string;
  axis: { point: Vec3; dir: Vec3 };
  either_way: boolean;
  drawn_diameter: number;
  length: number;
  ends: [End, End];
}
export interface Plane extends Common {
  kind: 'plane';
  point: Vec3;
  normal: Vec3;
  area: number;
}
export type Feature = Round | Plane;
export interface Features {
  schema: 'pac.features/1';
  sha256: string;
  box: { min: Vec3; max: Vec3 };
  features: Feature[];
  lines: { id: string; point: Vec3; dir: Vec3; features: string[]; turned_part: boolean }[];
}

export const isRound = (f: Feature): f is Round => f.kind !== 'plane';
export const featureOf = (f: Features, id: string): Feature | undefined => f.features.find((x) => x.id === id);
