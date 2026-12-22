// 一条假的手臂：座、臂、盖、螺丝、垫、小臂，和一颗谁也不挨着的珠子。只有特征，没有真的形状。
import type { Feature, Features, Round } from '../src/assemble/features';
import type { Piece } from '../src/assemble/mate';
import { HERE } from '../src/assemble/pose';
import type { Vec3 } from '../src/model/types';

const base = { certain: true, doubts: [] };
export const round = (id: string, kind: 'hole' | 'shaft', d: number, from: Vec3, to: Vec3): Round => {
  const v = to.map((x, i) => x - from[i]) as Vec3;
  const l = Math.hypot(...v);
  return { ...base, id, kind, line: `a-${id}`, axis: { point: from, dir: v.map((x) => x / l) as Vec3 }, either_way: true, drawn_diameter: d, length: l, ends: [from, to].map((at) => ({ kind: 'open' as const, at, mouth: at, chamfer: null })) as Round['ends'] };
};
export const face = (id: string, point: Vec3, normal: Vec3, area: number): Feature => ({ ...base, id, kind: 'plane', point, normal, area });
export const part = (id: string, min: Vec3, max: Vec3, features: Feature[]): Piece => ({ id, pose: HERE, features: { schema: 'pac.features/1', sha256: `sha-${id}`, box: { min, max }, features, lines: [] } as Features });

// 座上一根竖轴，臂套在上面转；臂上一颗螺丝压着盖，盖上贴一块垫；小臂用销挂在臂的另一头；一颗珠子谁也不挨着
export const arm = () => [
  part('foot', [-20, -20, -10], [20, 20, 5], [round('s1', 'shaft', 6, [0, 0, 0], [0, 0, 5]), round('h1', 'hole', 3, [15, 15, 0], [15, 15, -10]), face('p1', [0, 0, 0], [0, 0, 1], 900)]),
  part('nail', [13, 13, -8], [17, 17, 2], [round('s1', 'shaft', 3, [15, 15, 0], [15, 15, -8])]),
  part('arm', [-5, -5, 0], [60, 5, 5], [round('h1', 'hole', 6.2, [0, 0, 0], [0, 0, 5]), round('h2', 'hole', 2.1, [20, 0, 5], [20, 0, 0]), round('h3', 'hole', 4, [50, 0, 0], [50, 0, 5]), face('p1', [30, 0, 5], [0, 0, 1], 400), face('p2', [0, 0, 0], [0, 0, -1], 300)]),
  part('cover', [10, -5, 5], [30, 5, 7], [round('h1', 'hole', 2.4, [20, 0, 7], [20, 0, 5]), face('p1', [20, 0, 5], [0, 0, -1], 200), face('p2', [20, 0, 7], [0, 0, 1], 200)]),
  part('screw', [18, -2, 0], [22, 2, 9], [round('s1', 'shaft', 2, [20, 0, 7], [20, 0, 0])]),
  part('pad', [12, -4, 7], [28, 4, 8], [face('p1', [20, 0, 7], [0, 0, -1], 100)]),
  part('fore', [45, -5, 5], [90, 5, 10], [round('s1', 'shaft', 3.9, [50, 0, 0], [50, 0, 5]), face('p1', [55, 0, 5], [0, 0, -1], 100)]),
  part('bead', [200, 0, 0], [205, 5, 5], []),
];
