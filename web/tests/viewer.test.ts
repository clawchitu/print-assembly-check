// @vitest-environment node
import fs from 'node:fs';
import path from 'node:path';
import * as THREE from 'three';
import { describe, expect, it } from 'vitest';
import { sliceMesh } from '../src/three/lines';
import { openEdges, parsePart } from '../src/three/loader';
import { cutNormal } from '../src/ui/Viewer3D';
import { beside } from '../src/ui/LabelLayer';
import { leftFrame } from '../src/ui/SectionImage';
import { layoutLabels } from '../src/ui/labelLayout';
import { sampleBundle, samples } from './fixtures';

const dir = path.join(import.meta.dirname, '../public/meshes');
const load = (f: string) => {
  const b = fs.readFileSync(path.join(dir, f));
  return parsePart(b.buffer.slice(b.byteOffset, b.byteOffset + b.byteLength) as ArrayBuffer);
};

describe('网格', () => {
  it.each(fs.readdirSync(dir))('%s：封闭（切开才能封口），正面朝外', async (f) => {
    const g = await load(f);
    expect(openEdges(g.idx)).toBe(0);
    expect(g.geom.boundingSphere!.radius).toBeGreaterThan(1);
    // 正面朝外：有向体积是正的
    let v = 0;
    const [a, b, c] = [0, 1, 2].map(() => new THREE.Vector3());
    for (let i = 0; i < g.idx.length; i += 3) {
      a.fromArray(g.pos, g.idx[i] * 3); b.fromArray(g.pos, g.idx[i + 1] * 3); c.fromArray(g.pos, g.idx[i + 2] * 3);
      v += a.dot(b.cross(c)) / 6;
    }
    expect(v).toBeGreaterThan(0);
  });

  it('每个零件都有网格，没有没人用的文件', () => {
    const used = new Set(samples.flatMap((s) => {
      const b = sampleBundle(s.name);
      expect(Object.keys(b.meshes).sort()).toEqual(Object.keys(b.assembly.parts).sort());
      return Object.values(b.meshes).map((m) => m.file);
    }));
    expect(fs.readdirSync(dir).sort()).toEqual([...used].sort());
  });

  it('装好的位置和说明一致：销在 z 13.2 到 25.2，轴线过 (-6, 22.2)', async () => {
    const g = await load(sampleBundle('原样').meshes.pin_al.file);
    const b = g.geom.boundingBox!;
    expect(b.max.z).toBeCloseTo(25.2, 2);
    expect(b.min.z).toBeCloseTo(13.2, 2);
    expect((b.min.x + b.max.x) / 2).toBeCloseTo(-6, 2);
    expect((b.min.y + b.max.y) / 2).toBeCloseTo(22.2, 2);
  });

  it('沿销轴切开，轮廓是闭合的（每个端点恰好接两段）', async () => {
    const g = await load(sampleBundle('原样').meshes.servo_gr.file);
    const s = sliceMesh(g.pos, g.idx, new THREE.Vector3(0, 1, 0), -22.2);
    const n = new Map<string, number>();
    const key = (a: Float32Array, i: number) => [0, 1, 2].map((k) => Math.round(a[i * 3 + k] * 100)).join();
    for (let i = 0; i < s.count; i++) for (const a of [s.start, s.end]) n.set(key(a, i), (n.get(key(a, i)) ?? 0) + 1);
    expect(s.count).toBeGreaterThan(8);
    expect([...n.values()].every((c) => c % 2 === 0)).toBe(true);
  });
});

it('切面过销轴、朝着相机', () => {
  expect(cutNormal([0, 0, -1])).toEqual([0, -1, 0]);
  expect(cutNormal([0, 1, 0])[1]).toBe(0);
  // 斜着的轴也要过轴
  for (const d of [[0.6, 0.48, 0.64], [1, 1, 1], [3, -2, 0.5], [0.05, 0, 1], [0, 0.09, 0.996], [0, 0.05, 0]] as const) {
    const n = cutNormal([...d]);
    expect(Math.hypot(...n)).toBeCloseTo(1);
    expect(n[0] * d[0] + n[1] * d[1] + n[2] * d[2]).toBeCloseTo(0);
  }
});

describe('标注牌', () => {
  const inset = { top: 100, right: 400, bottom: 150, left: 24 };
  const size = { w: 1440, h: 900 };
  const over = (a: { x: number; y: number; w: number; h: number }, b: typeof a) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;

  it.each([
    ['同一个点上六块牌', [300, 300, 300, 300, 300, 300]],
    ['一条竖线上挨着的点', [200, 205, 210, 400, 402, 404]],
    ['贴着上边', [90, 95, 100]],
    ['贴着下边', [745, 748, 749]],
  ])('%s：不互相压，不出画面', (_n, ys) => {
    const boxes = ys.map((ay) => ({ ax: 500, ay, w: 180, h: 42 }));
    const p = layoutLabels(boxes, size, inset, { left: 300, right: 900 }).map((q) => ({ ...q, w: 180, h: 42 }));
    for (let i = 0; i < p.length; i++) {
      expect(p[i].x).toBeGreaterThanOrEqual(inset.left);
      expect(p[i].y).toBeGreaterThanOrEqual(inset.top);
      expect(p[i].y + 42).toBeLessThanOrEqual(size.h - inset.bottom);
      for (let j = 0; j < i; j++) expect(over(p[i], p[j])).toBe(false);
    }
  });
  it('左边没地方就放右边', () => {
    const [p] = layoutLabels([{ ax: 60, ay: 300, w: 150, h: 30 }], { w: 390, h: 500 }, { top: 0, right: 0, bottom: 0, left: 0 }, { left: 0, right: 390 });
    expect(p.side).toBe('right');
    expect(p.x).toBeGreaterThan(60);
  });
});

it('窄的地方标注牌不盖住它指的点', () => {
  const box = { ax: 200, ay: 300, w: 230, h: 60 };
  const [p] = layoutLabels([box], { w: 390, h: 844 }, { top: 200, right: 8, bottom: 340, left: 8 }, { left: 80, right: 390 });
  expect(box.ay < p.y || box.ay > p.y + box.h).toBe(true);
  expect(p.x).toBeGreaterThanOrEqual(8);
  expect(p.x + box.w).toBeLessThanOrEqual(382);
});

it.each([[[290, 322, 354]], [[150, 400]], [[200, 210]]])('窄屏上几块牌不盖住点：%j', (ys) => {
  const boxes = ys.map((ay) => ({ ax: 200, ay, w: 200, h: 46 }));
  const p = layoutLabels(boxes, { w: 390, h: 844 }, { top: 130, right: 0, bottom: 338, left: 0 }, { left: 40, right: 360 });
  for (const q of p) for (const b of boxes) expect(b.ay < q.y || b.ay > q.y + 46).toBe(true);
  p.forEach((a, i) => p.slice(0, i).forEach((b) => expect(a.y + 46 <= b.y || b.y + 46 <= a.y).toBe(true)));
});

describe('剖面图擦掉标题：找左图的框', () => {
  // 坐标都量自引擎的真图：左图的框、右边第一张小图的框
  const find = (w: number, h: number, left: number[] | null, small: number[]) => {
    const px = new Uint8Array(w * h * 4).fill(255);
    const line = (x0: number, x1: number, y: number) => { for (let x = x0; x < x1; x++) px.fill(0, (y * w + x) * 4, (y * w + x) * 4 + 3); };
    for (let x = w * 0.3; x < w * 0.7; x += 24) line(Math.round(x), Math.round(x) + 14, 26);
    line(small[0], small[1], small[2]);
    if (left) line(left[0], left[1], left[2]);
    return leftFrame(px, w, h);
  };
  it.each([
    ['三层', 1560, [110, 550, 61], [602, 882, 88]],
    ['两层，销短', 1220, [110, 540, 148], [600, 880, 88]],
    ['五层，小图的框更高', 2236, [88, 553, 128], [595, 886, 91]],
    ['六层，小图的框更高', 2560, [88, 540, 160], [585, 870, 92]],
  ])('%s', (_n, w, left, small) => {
    const f = find(w, 806, left, small)!;
    expect(f.top).toBe(left[2]);
    expect(f.right).toBeGreaterThanOrEqual(left[1]);
  });
  it('左图的框认不出来，就不给图', () => expect(find(2236, 806, null, [595, 886, 91])).toBeNull());
});

it('窄屏上三块牌找不到空当时，也不互相压', () => {
  const boxes = [[233, 290, 223, 46], [246, 362, 189, 46], [227, 244, 136, 28]].map(([ax, ay, w, h]) => ({ ax, ay, w, h }));
  const p = layoutLabels(boxes, { w: 390, h: 700 }, { top: 130, right: 0, bottom: 300, left: 0 }, { left: 133, right: 333 });
  p.forEach((a, i) => p.slice(0, i).forEach((b, k) => expect(a.y + boxes[i].h <= b.y || b.y + boxes[k].h <= a.y).toBe(true)));
});

it('尺寸线横着竖着都和两点平行', () => {
  expect(beside({ x: 5, y: 0 }, { x: 5, y: 90 })).toEqual({ x: -1, y: 0 });
  const n = beside({ x: 0, y: 0 }, { x: 90, y: 0 });
  expect([Math.abs(n.x), n.y]).toEqual([0, -1]);
});
