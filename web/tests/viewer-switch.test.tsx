import fs from 'node:fs';
import path from 'node:path';
import { act, cleanup, render } from '@testing-library/react';
import { afterEach, beforeAll, beforeEach, expect, it, vi } from 'vitest';

// 只替换 WebGL 那一层，网格、报告、组件都是真的
const gl = vi.hoisted(() => ({ broken: false, drawn: [] as unknown[] }));
vi.mock('three', async (orig) => ({
  ...(await orig<typeof import('three')>()),
  WebGLRenderer: class {
    domElement = document.createElement('canvas');
    constructor() {
      if (gl.broken) throw new Error('no webgl');
    }
    setClearColor() {}
    setPixelRatio() {}
    getPixelRatio() { return 1; }
    setSize() {}
    getDrawingBufferSize(v: any) { return v.set(1440, 900); }
    autoClear = true;
    render(s: any) {
      s.updateMatrixWorld();
      gl.drawn.push({ s, clear: this.autoClear });
    }
    clearDepth() { gl.drawn.push('清深度'); }
    dispose() {}
    forceContextLoss() {}
  },
}));
import { Vector3 } from 'three';
import { cutNormal } from '../src/model/cut';
import { buildScene } from '../src/model/scene';
import { type PartGeometry, parsePart } from '../src/three/loader';
import type { Viewer } from '../src/three/viewer';
import { Viewer3D } from '../src/ui/Viewer3D';
import { sample } from './fixtures';

const G = new Map<string, PartGeometry>();
let box = { left: 0, top: 0, width: 1440, height: 900 };
beforeAll(async () => {
  // 减少动态效果时镜头直接到位，不用等它转
  window.matchMedia = ((media: string) => ({ media, matches: media.includes('reduced-motion'), addEventListener() {}, removeEventListener() {} })) as any;
  const dir = path.join(import.meta.dirname, '../public/meshes');
  for (const f of fs.readdirSync(dir)) G.set(f, await parsePart(new Uint8Array(fs.readFileSync(path.join(dir, f))).buffer));
  Element.prototype.getBoundingClientRect = () => box as DOMRect;
});
beforeEach(() => {
  gl.broken = false;
  box = { left: 0, top: 0, width: 1440, height: 900 };
});
afterEach(cleanup);
// 分几次等：act 结束时 React 才刷新
const wait = async () => {
  for (let i = 0; i < 4; i++) await act(() => new Promise<void>((r) => setTimeout(r, 60)));
};
const insets = { top: 130, right: 420, bottom: 150, left: 24 };
const B = sample('试改 B');
const blocked = B.issues.find((i) => i.raw.id === '14c.path')!;
let v!: Viewer;
const loadMesh = (f: string) => Promise.resolve(G.get(f)!);
const common = { section: false, label: 'x', insets, loadMesh, onReady: (x: Viewer) => void (v = x) };

it('新零件没到之前，不把新标注画在旧零件上', async () => {
  let hold = false;
  const slow = (f: string) => (hold ? new Promise<PartGeometry>(() => {}) : loadMesh(f));
  const r = render(<Viewer3D {...common} loadMesh={slow} scene={buildScene(sample('试改 A'), 14, 3, null)} viewKey="a" />);
  await wait();
  hold = true;
  r.rerender(<Viewer3D {...common} loadMesh={slow} scene={buildScene(B, 14, 3, blocked)} viewKey="b" />);
  await wait();
  expect(r.container.querySelector('.labels')?.textContent ?? '').toBe('');
  expect(r.container.textContent).toContain('正在取模型');
});

it.each([
  ['看被挡的销', null, 25.2 + 16.297],
  ['播放的装入起点', 'pause', 25.2 + 20],
] as const)('从第 2 个动作换到第 3 个：%s在画面里', async (_n, playback, z) => {
  const m = playback ? sample('原样') : B;
  const r = render(<Viewer3D {...common} playback={playback} scene={buildScene(m, 14, 2, null)} viewKey="a" />);
  await wait();
  r.rerender(<Viewer3D {...common} playback={playback} scene={buildScene(m, 14, 3, playback ? null : blocked)} viewKey="b" />);
  await wait();
  expect(v.project([-6, 22.2, z]).y).toBeGreaterThanOrEqual(insets.top);
});

it('播放中换动作，新零件没到，旧动作不会播完', async () => {
  let hold = false;
  const slow = (f: string) => (hold ? new Promise<PartGeometry>(() => {}) : loadMesh(f));
  const done = vi.fn();
  const r = render(<Viewer3D {...common} loadMesh={slow} playback="play" onPlayed={done} scene={buildScene(sample('原样'), 14, 1, null)} viewKey="a" />);
  await wait();
  hold = true;
  r.rerender(<Viewer3D {...common} loadMesh={slow} playback="play" onPlayed={done} scene={buildScene(B, 14, 3, null)} viewKey="b" />);
  for (let i = 0; i < 4; i++) await wait();
  expect(done).not.toHaveBeenCalled();
});

it('没人动时一帧不画', async () => {
  render(<Viewer3D {...common} scene={buildScene(B, 14, 3, blocked)} viewKey="a" />);
  await wait();
  const n = v.frames;
  expect(n).toBeGreaterThan(0);
  await wait();
  expect(v.frames).toBe(n);
});

it('3D 起不来时退回剖面图', async () => {
  gl.broken = true;
  const r = render(<Viewer3D {...common} fallback="/a.png" scene={buildScene(B, 14, 3, blocked)} />);
  await wait();
  expect(r.container.querySelector('img')?.getAttribute('src')).toBe('/a.png');
});

it('显存被收走后换动作，不把空画布放出来；还回来再放', async () => {
  const r = render(<Viewer3D {...common} fallback="/a.png" scene={buildScene(B, 14, 3, blocked)} viewKey="a" />);
  await wait();
  act(() => void v.canvas.dispatchEvent(new Event('webglcontextlost')));
  r.rerender(<Viewer3D {...common} fallback="/a.png" scene={buildScene(B, 14, 2, null)} viewKey="b" />);
  await wait();
  expect(r.container.querySelector('img')).not.toBeNull();
  act(() => void v.canvas.dispatchEvent(new Event('webglcontextrestored')));
  expect(r.container.querySelector('img')).toBeNull();
});

it('窗口变小，镜头跟着重新取景；人转过就不抢', async () => {
  render(<Viewer3D {...common} scene={buildScene(B, 14, 3, blocked)} viewKey="a" />);
  await wait();
  const wide = v.view.mmPerPx;
  const resize = async (width: number) => {
    box = { ...box, width };
    act(() => (v as any).resize());
    await wait();
  };
  await resize(700);
  expect(v.view.mmPerPx).toBeGreaterThan(wide * 1.5);
  const now = v.view.mmPerPx;
  act(() => v.onUserInput());
  await resize(1440);
  expect(v.view.mmPerPx).toBe(now);
});

it('开剖面：被切掉的那半先画、画在最底下；关掉就没有', async () => {
  const scene = buildScene(sample('原样'), 14, 2, null);
  const draw = async (props: object) => {
    r.rerender(<Viewer3D {...common} scene={scene} viewKey="a" {...props} />);
    await wait();
    gl.drawn = [];
    act(() => (v as any).draw());
    return gl.drawn as any[];
  };
  const r = render(<Viewer3D {...common} scene={scene} viewKey="a" />);
  const { nodes, under, scene: main } = (await wait(), v as any);

  expect(await draw({ section: false })).toEqual([{ s: main, clear: true }]);
  // 影子画完只清深度，正常零件盖在上面，不能把影子一起擦掉
  expect(await draw({ section: true })).toEqual([{ s: under, clear: true }, '清深度', { s: main, clear: false }]);
  const sides = new Set<number>();
  for (const cutAt of [0, 2, -12]) {
    await draw({ section: true, cutAt });
    for (const n of nodes.values()) {
      const [keep] = n.solid.material.clippingPlanes;
      // 切面没穿过、整个留下的件，没有被切掉的那半；整个被切掉的只剩影子
      const box = n.g.geom.boundingBox!.clone().translate(n.group.position);
      const side = keep.intersectsBox(box) ? 0 : Math.sign(keep.distanceToPoint(box.getCenter(new Vector3())));
      sides.add(side);
      expect(n.ghost.group.visible).toBe(side <= 0);
      expect(n.solid.visible).toBe(side >= 0);
      expect(n.cap.visible).toBe(side === 0 && n.part.closed);
      expect(n.ghost.group.position).toEqual(n.group.position);
      // 正好是切掉的那一侧：两边合起来是整件，不重不漏
      for (const m of [n.ghost.fill, n.ghost.line]) {
        const [cut] = m.material.clippingPlanes;
        expect(cut.normal.dot(keep.normal)).toBeCloseTo(-1);
        expect(cut.constant).toBeCloseTo(-keep.constant);
      }
    }
  }
  // 三种都碰到了：被切的、整个留下的、整个切掉的
  expect([...sides].sort()).toEqual([-1, 0, 1]);
  // 有问题的件，被切掉的那半也偏红；别的件不偏
  for (const n of nodes.values()) {
    const { r, g } = n.ghost.fill.material.color;
    if (n.part.role === 'fail') expect(r / g).toBeGreaterThan(1.1);
    else expect(r / g).toBeLessThan(1.05);
  }
  expect([...nodes.values()].some((n: any) => n.part.role === 'fail')).toBe(true);
  // 拆开看时影子跟着自己的件走
  await draw({ section: true, explode: true });
  for (const n of nodes.values()) expect(n.ghost.group.position).toEqual(n.group.position);
  expect(await draw({ section: false })).toEqual([{ s: main, clear: true }]);
  // 换掉的零件，影子也一起拿走
  r.rerender(<Viewer3D {...common} section scene={buildScene(B, 14, 3, null)} viewKey="a" />);
  await wait();
  expect(under.children).toHaveLength(nodes.size);
});

it('没有装入方向、原地淡入的件：淡入完才有影子', async () => {
  const scene = buildScene(sample('原样'), 14, 3, null);
  const parts = scene.parts.map((p) => (p.isNew ? { ...p, from: null } : p));
  render(<Viewer3D {...common} section scene={{ ...scene, parts } as typeof scene} viewKey="a" />);
  await wait();
  const fresh = [...(v as any).nodes.values()].find((n: any) => n.part.isNew);
  act(() => v.play(700, () => {}));
  expect(fresh.ghost.group.visible).toBe(false);
  act(() => v.settle());
  expect(fresh.ghost.group.visible).toBe(true);
});

it('切面照场景算好的数往外让；镜头对着说的那几个件，「看整套」才看全部', async () => {
  const scene = { ...buildScene(sample('原样'), 14, 3, null), labels: [], frame: ['pin_al'] };
  const props = { ...common, section: true, viewKey: 'a' };
  const r = render(<Viewer3D {...props} scene={{ ...scene, out: 0 }} />);
  await wait();
  const [plane, near] = [(v as any).plane.clone(), v.view.mmPerPx];
  r.rerender(<Viewer3D {...props} scene={{ ...scene, out: 3 }} />);
  await wait();
  expect(Math.abs((v as any).plane.constant - plane.constant)).toBeCloseTo(3);
  // 标的地方落在切掉的那半里：牌子还在，只是引线变虚
  const spot = cutNormal(scene.axis!.dir).map((n, i) => scene.axis!.point[i] + n * 4) as [number, number, number];
  expect([v.project(spot).visible, v.occluded(spot)]).toEqual([true, true]);
  r.rerender(<Viewer3D {...props} scene={{ ...scene, out: 3 }} wide />);
  await wait();
  expect(v.view.mmPerPx).toBeGreaterThan(near * 1.1);
});

it('没查的那条说的件落在切掉的那半里：影子也描虚线', async () => {
  const scene = buildScene(sample('原样'), 14, 3, null);
  const parts = scene.parts.map((p) => ({ ...p, about: p.name === 'palm' }));
  render(<Viewer3D {...common} section scene={{ ...scene, parts }} viewKey="a" />);
  await wait();
  act(() => (v as any).draw());
  for (const n of (v as any).nodes.values()) expect(n.ghost.line.material.uniforms.dash.value > 0).toBe(n.part.name === 'palm');
});
