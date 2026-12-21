import fs from 'node:fs';
import path from 'node:path';
import { act, cleanup, render } from '@testing-library/react';
import { afterEach, beforeAll, beforeEach, expect, it, vi } from 'vitest';

// 只替换 WebGL 那一层，网格、报告、组件都是真的
const gl = vi.hoisted(() => ({ broken: false }));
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
    render(s: any) { s.updateMatrixWorld(); }
    dispose() {}
    forceContextLoss() {}
  },
}));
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
