// 标准件：搜得到、看得到数从哪来和没量过的，点着放、拖着放，交给引擎时说的是库里的编号。
import fs from 'node:fs';
import path from 'node:path';
import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, beforeAll, beforeEach, expect, it, vi } from 'vitest';

vi.mock('three', async (orig) => ({
  ...(await orig<typeof import('three')>()),
  WebGLRenderer: class {
    domElement = Object.assign(document.createElement('canvas'), { toDataURL: () => 'data:image/png;base64,x' });
    setClearColor() {}
    setPixelRatio() {}
    getPixelRatio() { return 1; }
    setSize() {}
    getDrawingBufferSize(v: any) { return v.set(1440, 900); }
    render(s: any) { s.updateMatrixWorld(); }
    clearDepth() {}
    dispose() {}
    forceContextLoss() {}
  },
}));
vi.mock('../src/three/loader', async (orig) => {
  const real = await orig<typeof import('../src/three/loader')>();
  return { ...real, loadPart: async (url: string, get?: (u: string) => Promise<ArrayBuffer>) => real.parsePart(get ? await get(url) : new Uint8Array(fs.readFileSync(path.join(import.meta.dirname, '../public', url))).buffer) };
});
import { App } from '../src/App';
import { type Group, caution, search, sourceText } from '../src/assemble/library';
import { takeKey } from '../src/assemble/service';
import { Viewer } from '../src/three/viewer';
import sample from '../public/parts/walle_step14.json';
import data from '../public/library/library.json';
import { FakeService } from './fake-service';

const groups = data.groups as unknown as Group[];
const items = groups.flatMap((g) => g.items);
const labels = (words: string) => search(groups, words).flatMap((g) => g.items.map((i) => i.label));

let fake: FakeService;
/** 检查程序的库里那个件的指纹；null 是它没有标准件库 */
let theirs: ((id: string) => string) | null = null;
/** 排队满了 */
let full = false;
beforeAll(() => {
  window.matchMedia = ((media: string) => ({ media, matches: media.includes('reduced-motion') || media.includes('min'), addEventListener() {}, removeEventListener() {} })) as any;
  Element.prototype.getBoundingClientRect = () => ({ left: 0, top: 0, right: 1440, bottom: 900, width: 1440, height: 900 }) as DOMRect;
  globalThis.fetch = (async (url: string, init: any = {}) => {
    const lib = /^\/api\/library\/(.+)$/.exec(url);
    if (lib && full) return Response.json({ error: '排队的文件太多了，等一会儿再传' }, { status: 429 });
    if (lib) return theirs ? Response.json({ id: 'lib', status: 'done', sha256: theirs(lib[1]) }, { status: 202 }) : Response.json({ error: '没有这个' }, { status: 404 });
    if (url.startsWith('/api/')) {
      const { status, body } = fake.handle(init.method ?? 'GET', url, init.headers?.['X-Pac-Key'] ?? null, init.body ?? '');
      return body instanceof Uint8Array ? new Response(body as any, { status }) : new Response(JSON.stringify(body), { status });
    }
    const f = path.join(import.meta.dirname, '../public', url);
    return fs.existsSync(f) ? new Response(fs.readFileSync(f), { headers: { 'content-type': 'application/json' } }) : new Response('', { status: 404 });
  }) as any;
});
let views: { mock: { instances: unknown[] } };
beforeEach(() => {
  fake = new FakeService();
  theirs = (id) => items.find((i) => i.id === id)!.sha256;
  views = vi.spyOn(Viewer.prototype, 'setParts');
  Object.assign(window, { innerWidth: 1440 });
  sessionStorage.clear();
  history.replaceState(null, '', '/assemble');
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); });
const beat = (ms = 60) => act(() => new Promise<void>((r) => setTimeout(r, ms)));
const until = (f: () => void) => vi.waitFor(async () => { await beat(); f(); }, { timeout: 8000 });
const press = (name: string | RegExp) => fireEvent.click(screen.getByRole('button', { name }));
const list = () => [...document.querySelectorAll('.as-parts li > div > p:first-child')].map((p) => p.textContent);
const shelf = () => document.querySelector<HTMLElement>('.as-library')!;
const openShelf = async () => {
  press('标准件…');
  await until(() => expect(shelf().querySelectorAll('li').length).toBeGreaterThan(20));
};

it('怎么叫都搜得到，先写粗细再写长', () => {
  expect(labels('m3 8')).toEqual(['M3×8 内六角圆柱头']);
  expect(labels('M3×8')).toEqual(['M3×8 内六角圆柱头']);
  expect(labels('3x8')).toEqual(['M3×8 内六角圆柱头', 'Φ3×8 圆柱销', 'PA3×8 圆头自攻', '693ZZ 轴承（3×8×4）']);
  expect(labels('m3x8mm')).toEqual(['M3×8 内六角圆柱头']);
  expect(labels('螺丝 M3 8 mm')).toEqual(labels('螺丝 M3 8'));
  expect(labels('自攻 2.5 10')).toEqual(['PA2.5×10 圆头自攻']);
  expect(labels('φ2 12')).toEqual(['Φ2×12 圆柱销']);
  expect(labels('sc09')).toEqual(['SC09 舵机（SCS0009）', 'SC09 短单臂舵盘']);
  expect(labels('623')).toEqual(['623ZZ 轴承（3×10×4）']);
  expect(search(groups, '轴承')).toHaveLength(8);
  expect(labels('M3 9')).toEqual([]);
  // 只写长：各种粗细的都给，不把粗细 3 的整组也带出来
  expect(labels('螺丝 25').every((l) => l.includes('×25'))).toBe(true);
  expect(labels('')).toHaveLength(items.length);
});

it('没量过的直说，照标准画的不多说；每个数都写着从哪来', () => {
  for (const g of groups) for (const i of g.items) {
    expect(caution(g, i) === null, i.id).toBe(i.model === 'exact');
    for (const s of i.sizes) {
      expect(s.note, `${i.id} ${s.name}`).toContain('出处：');
      if (i.model === 'exact') expect(sourceText(s, g.family), `${i.id} ${s.name}`).not.toBe('没量过');
    }
  }
  const pa = groups.find((g) => g.family === 'tapping')!;
  expect(pa.items[0].sizes.map((s) => sourceText(s, 'tapping'))).toEqual(Array(4).fill('标称，没量过'));
  // 舵机的数有出处，只是没写误差；线没画要在外面说
  const servo = groups.filter((g) => g.family === 'servo');
  expect(servo.flatMap((g) => g.items[0].sizes.map((s) => sourceText(s, 'servo'))).join()).not.toContain('没量过');
  for (const g of servo) expect(caution(g, g.items[0])!.text).toContain('线和插头没画');
});

it('网站上：搜、挑、放到台上；没有现查的结果，照着拼照样往下走；能拿走', async () => {
  render(<App />);
  await until(() => expect(document.querySelector('.as-guide')).toBeTruthy());
  await openShelf();
  fireEvent.change(within(shelf()).getByRole('searchbox'), { target: { value: 'pa3 8' } });
  fireEvent.click(within(shelf()).getByRole('button', { name: 'PA3×8 圆头自攻' }));
  const card = shelf().querySelector('.as-item')!;
  expect(card.textContent).toContain('装它的那一步会写没查');
  expect(card.textContent).toMatch(/长，连头10\.1 mm标称，没量过/);
  expect(card.querySelector('details')!.textContent).toContain('出处：');
  press('放到台上');
  await until(() => expect(list()).toEqual([...sample.parts.map((p) => p.name), 'PA3×8 圆头自攻']));
  expect(document.querySelector('.as-head')!.textContent).toContain('样例零件，结果是事先查好的');
  press('帮我摆好');
  await until(() => expect(document.querySelector('.as-side')!.textContent).toMatch(/空隙小.*为什么.*怎么办/));
  press('关上标准件');
  expect(shelf()).toBeNull();
  press('PA3×8 圆头自攻');
  press('拿走：PA3×8 圆头自攻');
  expect(list()).toHaveLength(sample.parts.length);
}, 30000);

it('拖到台上，放在松手的地方，镜头不动', async () => {
  render(<App />);
  await until(() => expect(document.querySelector('.as-guide')).toBeTruthy());
  await openShelf();
  fireEvent.click(within(shelf()).getByRole('button', { name: 'M3×16 内六角圆柱头' }));
  const v = (views.mock.instances as Viewer[]).findLast((q) => q.canvas === document.querySelector('.as-stage canvas'))!;
  const fly = vi.spyOn(v, 'flyTo');
  const drag = async (to: Element) => {
    document.elementFromPoint = () => to;
    for (const [type, x, y] of [['pointerdown', 330, 700], ['pointermove', 600, 500], ['pointerup', 700, 420]] as const) {
      const e = Object.assign(new MouseEvent(type, { bubbles: true, cancelable: true, clientX: x, clientY: y, button: 0 }), { pointerId: 1 });
      await act(async () => void shelf().querySelector('.as-pic')!.dispatchEvent(e));
    }
  };
  // 拖到别处不算
  await drag(document.body);
  await beat();
  expect(list()).toHaveLength(sample.parts.length);
  await drag(document.querySelector('.as-stage canvas')!);
  await until(() => expect(list()).toContain('M3×16 内六角圆柱头'));
  const n = [...(v as any).nodes.values()].find((q: any) => q.part.label === 'M3×16 内六角圆柱头') as any;
  const { min, max } = items.find((i) => i.label === 'M3×16 内六角圆柱头')!.features.box;
  const at = v.project([0, 1, 2].map((k) => (min[k] + max[k]) / 2 + n.part.pose[k * 4 + 3]) as [number, number, number]);
  expect(Math.hypot(at.x - 700, at.y - 420)).toBeLessThan(1);
  expect(fly).not.toHaveBeenCalled();
}, 30000);

it('自己电脑上：检查程序先读好，交的是库里的编号，不替库说种类；库对不上就不放上台', async () => {
  history.replaceState(null, '', '/assemble#key=k');
  takeKey();
  const palm = sample.parts.find((p) => p.name === '手掌 v3')!;
  fake.o.files = { '手掌.step': { sha256: palm.features.sha256, features: palm.features, mesh: new Uint8Array(fs.readFileSync(path.join(import.meta.dirname, '../public/meshes', palm.mesh))) } };
  render(<App />);
  await until(() => expect(document.querySelector('input[type=file]')).toBeTruthy());
  fireEvent.change(document.querySelector('input[type=file]')!, { target: { files: [new File(['x'], '手掌.step')] } });
  await until(() => expect(list()).toEqual(['手掌']));
  await openShelf();
  fireEvent.click(within(shelf()).getByRole('button', { name: 'Φ2×12 圆柱销' }));
  for (const [their, why] of [[null, 1], [() => 'x', 2]] as const) {
    theirs = their;
    press('放到台上');
    await until(() => expect(document.querySelectorAll('.as-coming li')).toHaveLength(why));
    await until(() => expect([...document.querySelectorAll('.as-coming li')].at(-1)!.textContent).toContain('更新检查程序再试'));
  }
  expect(list()).toEqual(['手掌']);
  full = true;
  press('放到台上');
  await until(() => expect([...document.querySelectorAll('.as-coming li')].at(-1)!.textContent).toMatch(/等一会儿再传/));
  expect([...document.querySelectorAll('.as-coming li')].at(-1)!.textContent).not.toContain('更新检查程序');
  full = false;
  theirs = (id) => items.find((i) => i.id === id)!.sha256;
  press('放到台上');
  await until(() => expect(list()).toEqual(['手掌', 'Φ2×12 圆柱销']));
  press('关上标准件');
  press('对位：Φ2×12 圆柱销');
  const side = document.querySelector('.as-side')!;
  const pin = items.find((i) => i.label === 'Φ2×12 圆柱销')!;
  const shaft = pin.features.features.find((f) => f.kind === 'shaft')!.id;
  const spot = (f: string) => fireEvent.click([...side.querySelectorAll(`[data-spot$="|${f}"]`)].at(-1)!);
  spot(shaft);
  spot('h2');
  for (let i = 0; i < 4; i++) press('深 0.5 毫米');
  // 手里拿着件，在标准件里按 Esc：关的是标准件
  await openShelf();
  fireEvent.keyDown(within(shelf()).getByRole('searchbox'), { key: 'Escape' });
  expect(shelf()).toBeNull();
  press(/记成一步/);
  await until(() => expect(fake.asked.at(-1)?.table.instances[1]).toMatchObject({ label: 'Φ2×12 圆柱销', library: pin.id, file: pin.sha256 }));
  expect(fake.asked.at(-1).table.instances[1]).not.toHaveProperty('kind');
}, 30000);
