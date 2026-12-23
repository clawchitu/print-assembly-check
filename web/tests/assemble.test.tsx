// 拼装页整页走一遍：真零件、真网格，只把 WebGL 那一层换掉。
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
  return { ...real, loadPart: async (url: string) => real.parsePart(new Uint8Array(fs.readFileSync(path.join(import.meta.dirname, '../public', url))).buffer) };
});
import { App } from '../src/App';
import { ticksOf } from '../src/assemble/Overlay';
import { HeldCard, StepCard } from '../src/assemble/StepCard';
import type { Features } from '../src/assemble/features';
import { spread } from '../src/assemble/layout';
import { find } from '../src/assemble/mate';
import { namesOf } from '../src/assemble/names';
import { snapTo } from '../src/assemble/near';
import { featureAt, patchOf } from '../src/assemble/patch';
import { cross, len, sub } from '../src/assemble/pose';
import { pieceOf, tableOf } from '../src/assemble/table';
import sample from '../public/parts/walle_step14.json';
import { parseRoute } from '../src/route';
import { loadPart } from '../src/three/loader';
import { Viewer } from '../src/three/viewer';

const wide = { v: true };
/** 两颗螺丝在一个文件里，引擎说认不准，不自动吸。要拿它试拖着吸上的，当它认得准 */
const sure = { v: false };
const cleared = (text: string) => text.replaceAll(/"certain":false,"doubts":\[\{"code":"several_solids"[^\]]*\]/g, '"certain":true,"doubts":[]');
beforeAll(() => {
  window.matchMedia = ((media: string) => ({ media, matches: media.includes('reduced-motion') || (media.includes('760') && media.includes('min') === wide.v), addEventListener() {}, removeEventListener() {} })) as any;
  Element.prototype.getBoundingClientRect = () => ({ left: 0, top: 0, right: 1440, bottom: 900, width: 1440, height: 900 }) as DOMRect;
  globalThis.fetch = (async (url: string) => {
    const f = path.join(import.meta.dirname, '../public', url);
    return fs.existsSync(f) ? new Response(sure.v && url.includes('/parts/') ? cleared(fs.readFileSync(f, 'utf8')) : fs.readFileSync(f), { headers: { 'content-type': 'application/json' } }) : new Response('', { status: 404 });
  }) as any;
});
beforeEach(() => {
  views = vi.spyOn(Viewer.prototype, 'setParts');
  wide.v = true;
  sure.v = false;
  Object.assign(window, { innerWidth: 1440 });
  history.replaceState(null, '', '/assemble');
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); });
const beat = (ms = 60) => act(() => new Promise<void>((r) => setTimeout(r, ms)));
/** 点开细节，已经开着就不动 */
const more = () => { const b = document.querySelector<HTMLElement>('.gist-toggle[aria-expanded="false"]'); if (b) fireEvent.click(b); };
async function open() {
  const r = render(<App />);
  await vi.waitFor(async () => { await beat(); expect(r.container.querySelector('.as-guide')).toBeTruthy(); }, { timeout: 8000 });
  await beat();
  return r.container;
}
const side = () => document.querySelector<HTMLElement>('.as-side')!;
const spot = (el: Element) => (/translate\(([-\d.]+)px, ([-\d.]+)px\)/.exec((el as HTMLElement).style.transform)!).slice(1).map(Number);
const row = (name: string) => screen.getByText(name, { selector: '.as-parts p' }).closest('li')!;
const canvas = () => document.querySelector('.as-stage canvas')!;
const mouse = async (type: 'pointerDown' | 'pointerMove' | 'pointerUp' | 'pointerCancel', x: number, y: number, more = {}) => {
  // jsdom 的指针事件不带坐标，补上
  const e = new MouseEvent(type.toLowerCase(), { bubbles: true, cancelable: true, clientX: x, clientY: y, button: 0, buttons: type === 'pointerUp' ? 0 : 1, ...more });
  Object.assign(e, { pointerId: 1, pointerType: 'mouse' });
  await act(async () => void canvas().dispatchEvent(e));
};
let views: { mock: { instances: unknown[]; } };
/** 销露在外面、点得中的地方 */
function pinAt(from = 0) {
  const v = (views.mock.instances as Viewer[]).findLast((q) => q.canvas === canvas())!;
  const n = (v as any).nodes as Map<string, any>;
  const pin = [...n.values()].find((q) => q.part.label === '左 A 销 Φ2×12')!;
  const m = pin.part.pose ?? [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0];
  const b = pin.g.geom.boundingBox;
  for (let i = from; i <= 20; i++) {
    const p = [0, 1, 2].map((k) => (b.min.getComponent(k) + b.max.getComponent(k)) / 2);
    const long = [0, 1, 2].reduce((a, k) => (b.max.getComponent(k) - b.min.getComponent(k) > b.max.getComponent(a) - b.min.getComponent(a) ? k : a), 0);
    p[long] = b.min.getComponent(long) + ((b.max.getComponent(long) - b.min.getComponent(long)) * i) / 20;
    const w = [0, 1, 2].map((r) => m[r * 4] * p[0] + m[r * 4 + 1] * p[1] + m[r * 4 + 2] * p[2] + m[r * 4 + 3]) as [number, number, number];
    const s = v.project(w);
    if (v.pick(s.x, s.y)?.name === pin.part.name) return { x: s.x, y: s.y };
  }
  throw new Error('点不中销');
}
/** 销的牌子该在的地方：从中间往左上挪一点 */
const tagAt = () => {
  const { x, y } = pinAt(10);
  return [x - 22, y - 14];
};
/** 清单里谁的哪一处 */
const listed = (who: string, f: string) => side().querySelector<HTMLElement>(`[data-spot="i${sample.parts.findIndex((p) => p.name === who) + 1}|${f}"]`)!;
const align = (who: string, mine: string, to: string, other: string) => {
  fireEvent.click(screen.getByRole('button', { name: `对位：${who}` }));
  fireEvent.click(listed(who, mine));
  fireEvent.click(listed(to, other));
};
/** 按住提示牌指着的销往手掌拖，吸上为止；返回松手前的位置 */
async function dragPin(c: HTMLElement) {
  const [hx, hy] = tagAt();
  const [x, y] = [hx + 22, hy + 14];
  await mouse('pointerDown', x, y);
  for (let i = 1; i < 60; i++) {
    await mouse('pointerMove', x - i * 4, y + i * 4);
    if (c.querySelector('.as-parts .now')) return [x - i * 4, y + i * 4];
  }
  throw new Error('没吸上');
}

it('一次拖动加一次点击：销进孔，记成一步；没有事先查过的摆法，只能是未查', async () => {
  const c = await open();
  expect(side().textContent).toMatch(/结果是事先用同一个检查程序查好的.*自己另外摆的，写没查/);
  const [x, y] = await dragPin(c);
  await mouse('pointerUp', x, y);
  expect(side().textContent).toMatch(/轴线：定了.*插多深：现在.*转多少：不用定，怎么转都一样.*有 1 样是你摆的/);
  // 焦点在别的按钮上时，回车是按那个按钮，不是「记下」
  fireEvent.keyDown(screen.getByRole('button', { name: '深 0.5 毫米' }), { key: 'Enter' });
  expect(c.querySelector('.as-state')!.textContent).toMatch(/^还没拼/);
  // 用鼠标点过一个刻度，再按回车，就是「记下」
  const tick = c.querySelector<HTMLElement>('.as-tick')!;
  tick.focus();
  fireEvent.click(tick, { detail: 1 });
  expect(document.activeElement).toBe(document.body);
  fireEvent.keyDown(document.body, { key: 'Enter' });
  await vi.waitFor(async () => { await beat(); expect(side().textContent).toContain('还没插进孔里'); }, { timeout: 5000 });
  expect(c.querySelector('.as-state')!.textContent).toBe('拼了 1 步，都没查');
  more();
  expect(side().textContent).toMatch(/第 1 步.*没查.*还没插进孔里.*有 1 样是你摆的。查出来的结果只对现在摆的样子成立/);
  expect(row('左 A 销 Φ2×12').textContent).toContain('第 1 步·没查');
  // 全页没有一处写成通过
  expect(document.body.textContent).not.toMatch(/能装|没问题/);
  expect(document.querySelector('[data-mark="pass"]')).toBeNull();
}, 20000);

it('点刻度定深度，Esc 松开回到原处，撤销和重做', async () => {
  const c = await open();
  const home = tagAt();
  const [x, y] = await dragPin(c);
  await mouse('pointerUp', x, y);
  await beat();
  fireEvent.click(screen.getByRole('button', { name: /^尾端和孔口平齐/ }));
  expect(side().textContent).toContain('现在尾端和孔口平齐');
  expect(side().textContent).toContain('12.00 mm');
  fireEvent.keyDown(window, { key: 'z', metaKey: true });
  expect(side().textContent).not.toContain('12.00 mm');
  fireEvent.keyDown(window, { key: 'z', metaKey: true, shiftKey: true });
  expect(side().textContent).toContain('12.00 mm');
  fireEvent.keyDown(window, { key: 'Escape' });
  await beat();
  expect(c.querySelector('.as-parts .now')).toBeNull();
  // 选着的时候不出提示牌，点一下空处
  await mouse('pointerDown', 300, 20);
  await beat();
  expect(tagAt()).toEqual(home);
}, 20000);

it('只用键盘和「对位…」：选两处就吸上，回车记下', async () => {
  await open();
  fireEvent.click(screen.getByRole('button', { name: '对位：左 A 销 Φ2×12' }));
  fireEvent.click(listed('左 A 销 Φ2×12', 's1'));
  const palm = within(side()).getByText('手掌 v3', { selector: 'h3' }).closest('details')!;
  const all = within(palm).getAllByRole('button').map((b) => b.textContent!);
  // 认不准的排最后，写明为什么
  const unsure = all.findIndex((t) => t.includes('认不准'));
  expect(unsure).toBeGreaterThan(0);
  expect(all.slice(unsure).every((t) => t.includes('认不准：'))).toBe(true);
  fireEvent.click(listed('手掌 v3', 'h2'));
  expect(side().textContent).toContain('现在尖在孔口');
  fireEvent.click(screen.getByRole('button', { name: '深 0.5 毫米' }));
  expect(side().textContent).toContain('0.50 mm');
  (document.activeElement as HTMLElement)?.blur();
  fireEvent.keyDown(document.body, { key: 'Enter' });
  expect(row('左 A 销 Φ2×12').textContent).toContain('没查');
  // 记过步的件不能单独再对一次
  expect(screen.queryByRole('button', { name: '对位：左 A 销 Φ2×12' })).toBeNull();
}, 20000);

it('认不准的孔：人选了才对得上，记下的那一步带着这句话', async () => {
  await open();
  fireEvent.click(screen.getByRole('button', { name: '对位：左 A 销 Φ2×12' }));
  fireEvent.click(listed('左 A 销 Φ2×12', 's1'));
  fireEvent.click(within(side()).getAllByRole('button', { name: /认不准：/ })[0]);
  expect(side().textContent).toContain('这一处认不准，是人选的');
  fireEvent.click(screen.getByRole('button', { name: /记成一步/ }));
  more();
  expect(side().textContent).toContain('这一处认不准，是人选的');
}, 20000);

it('一处没记下来就去拖别的件：不动它，提醒先记或者松开', async () => {
  const c = await open();
  const [px, py] = tagAt();
  const [x, y] = await dragPin(c);
  await mouse('pointerUp', x, y);
  await beat();
  const was = side().textContent;
  // 手掌的身子
  await mouse('pointerDown', px - 160, py + 210);
  await mouse('pointerMove', px - 100, py + 260);
  await mouse('pointerUp', px - 100, py + 260);
  expect(screen.getByText('先把这一步记下来，或者松开')).toBeTruthy();
  expect(side().textContent).toBe(was);
  expect(c.querySelector('.as-confirm.shake')).toBeTruthy();
  // 松开再吸一次，新的那条不跟着抖
  fireEvent.keyDown(window, { key: 'Escape' });
  await mouse('pointerDown', 300, 20);
  await mouse('pointerUp', 300, 20);
  await beat();
  const [u, v] = await dragPin(c);
  await mouse('pointerUp', u, v);
  expect(c.querySelector('.as-confirm')!.className).not.toContain('shake');
}, 20000);

const cutOn = () => screen.getByRole('switch', { name: '剖面' }).getAttribute('aria-checked') === 'true';

it('剖面：吸进孔自动切开，只切有关的件；当场关掉听人的；松开、记下以后回到原来的开关', async () => {
  const set = vi.spyOn(Viewer.prototype, 'setParts');
  const c = await open();
  expect(cutOn()).toBe(false);
  const [x, y] = await dragPin(c);
  await mouse('pointerUp', x, y);
  await beat();
  expect(cutOn()).toBe(true);
  const whole = Object.fromEntries(set.mock.calls.findLast((q) => q[0].length > 1)![0].map((q: any) => [q.part.label, q.part.whole]));
  expect(Object.keys(whole).filter((k) => !whole[k]).sort()).toEqual(['左 A 销 Φ2×12', '手掌 v3'].sort());
  fireEvent.click(screen.getByRole('switch', { name: '剖面' }));
  expect(cutOn()).toBe(false);
  fireEvent.keyDown(window, { key: 'Escape' });
  expect(cutOn()).toBe(false);
  await mouse('pointerDown', 300, 20);
  await mouse('pointerUp', 300, 20);
  await beat();
  const [u, v] = await dragPin(c);
  await mouse('pointerUp', u, v);
  await beat();
  expect(cutOn()).toBe(true);
  fireEvent.keyDown(window, { key: 'Enter' });
  expect(cutOn()).toBe(false);
}, 20000);

it('拖到一半：回车、Esc、撤销都不收；被系统打断就回到按下以前', async () => {
  const c = await open();
  const home = tagAt();
  const [x, y] = await dragPin(c);
  for (const key of [{ key: 'Enter' }, { key: 'Escape' }, { key: 'z', metaKey: true }]) fireEvent.keyDown(window, key);
  expect(c.querySelector('.as-state')!.textContent).toMatch(/^还没拼/);
  expect(c.querySelector('.as-parts .now')).not.toBeNull();
  await mouse('pointerCancel', x, y);
  await beat();
  expect(c.querySelector('.as-parts .now')).toBeNull();
  expect((screen.getByRole('button', { name: '撤销' }) as HTMLButtonElement).disabled).toBe(true);
  await mouse('pointerDown', 300, 20);
  await mouse('pointerUp', 300, 20);
  await beat();
  expect(tagAt()).toEqual(home);
  // 吸着的件重拖到一半被打断：还吸着，还能记
  const [u, v] = await dragPin(c);
  await mouse('pointerUp', u, v);
  await beat();
  const was = side().textContent;
  // 销按下时抓在中间，松手后中间跟着挪了多少，抓的地方就挪多少
  const at = pinAt();
  await mouse('pointerDown', at.x, at.y);
  await mouse('pointerMove', at.x, at.y + 20);
  expect(c.querySelector('.as-parts .now')!.textContent).toContain('松手停在这');
  await mouse('pointerCancel', at.x, at.y + 20);
  expect(side().textContent).toBe(was);
  expect(screen.getByRole('button', { name: /记成一步/ })).toBeTruthy();
}, 20000);

it('把手能用键盘：转一下 5 度，按住 Shift 1 度；挪一下 1 毫米；焦点在按钮上时回车不当成「记下」', async () => {
  const set = vi.spyOn(Viewer.prototype, 'setPose');
  await open();
  align('左内连杆', 'p1', '手掌 v3', 'p8');
  const last = () => set.mock.lastCall![1] as unknown as number[];
  const turned = (a: number[], b: number[]) => (Math.acos(Math.min(1, ([0, 1, 2, 4, 5, 6, 8, 9, 10].reduce((s, i) => s + a[i] * b[i], 0) - 1) / 2)) * 180) / Math.PI;
  const press = (name: RegExp, key: string, shiftKey = false) => {
    const a = last();
    fireEvent.keyDown(screen.getByRole('button', { name }), { key, shiftKey });
    return [a, last()];
  };
  expect(turned(...(press(/^转它/, 'ArrowLeft') as [number[], number[]]))).toBeCloseTo(5, 4);
  expect(turned(...(press(/^转它/, 'ArrowRight', true) as [number[], number[]]))).toBeCloseTo(1, 4);
  // 面和画面斜着时也是走满 1 毫米
  const far = ([a, b]: number[][]) => Math.hypot(b[3] - a[3], b[7] - a[7], b[11] - a[11]);
  for (const key of ['ArrowRight', 'ArrowUp']) expect(far(press(/^在面上挪它/, key))).toBeCloseTo(1, 6);
  expect(far(press(/^在面上挪它/, 'ArrowLeft', true))).toBeCloseTo(0.1, 6);
  fireEvent.keyDown(screen.getByRole('button', { name: /^转它/ }), { key: 'Enter' });
  expect(document.querySelector('.as-state')!.textContent).toMatch(/^还没拼/);
}, 20000);

it('翻个头、从孔的另一头进：插多深不变', () => {
  const list = sample.parts.map((p, i) => ({ id: `i${i + 1}`, name: p.name, features: p.features as unknown as Features }));
  const id = (name: string) => list.find((p) => p.name.includes(name))!.id;
  const [pin, link] = [id('左 A 销'), id('左内连杆')];
  const t0 = tableOf(spread(list, pin));
  const own = pieceOf(t0, link).features.features.find((f) => f.id === 'h1')!;
  let t = snapTo(t0, link, own, { instance: pin, feature: find(t0.pieces, { instance: pin, feature: 's1' })!, side: 1 }, false);
  const card = () => <HeldCard table={t} nameOf={(x) => x} onChange={(n) => { t = n; }} onMore={() => {}} />;
  const r = render(card());
  const steps = () => r.container.querySelector('.as-steps')!.textContent!;
  for (const name of ['翻个头', '从孔的另一头进']) {
    fireEvent.click(screen.getByRole('button', { name: '深 0.5 毫米' }));
    r.rerender(card());
    const [was, pose] = [/[\d.]+ mm/.exec(steps())![0], pieceOf(t, link).pose];
    expect(was).not.toBe('0.00 mm');
    fireEvent.click(screen.getByRole('button', { name }));
    r.rerender(card());
    expect(steps()).toContain(was);
    expect(pieceOf(t, link).pose).not.toEqual(pose);
  }
});

it('认不准的孔旁边有问号，点「用它对位」才对上，并记着是人选的', async () => {
  const c = await open();
  const [hx, hy] = tagAt();
  const [x, y] = [hx + 22, hy + 14];
  await mouse('pointerDown', x, y);
  for (let i = 1; i <= 20; i++) await mouse('pointerMove', x - i * 6, y + i * 6, { altKey: true });
  await mouse('pointerUp', x - 120, y + 120, { altKey: true });
  await beat(250);
  expect(c.querySelector('.as-parts .now')).toBeNull();
  const ask = screen.getAllByRole('button', { name: /认不准$/ })[0];
  fireEvent.click(ask);
  // 说明牌紧跟着它的问号，按 Tab 下一个就到
  expect(ask.nextElementSibling!.className).toContain('as-doubt');
  expect(screen.getByText('不会自动吸上')).toBeTruthy();
  fireEvent.click(screen.getByRole('button', { name: '用它对位' }));
  expect(side().textContent).toContain('这一处认不准，是人选的');
}, 20000);

it.each([['左内连杆', null], ['左 A 销 Φ2×12', 's1']] as const)('「对位…」开着「%s」时把销拖着吸上：换成销的卡，没记的那一处不丢', async (who, mine) => {
  const c = await open();
  const [hx, hy] = tagAt();
  fireEvent.click(screen.getByRole('button', { name: `对位：${who}` }));
  if (mine) fireEvent.click(listed(who, mine));
  let i = 0;
  const go = (type: 'pointerDown' | 'pointerMove' | 'pointerUp') => mouse(type, hx + 22 - i * 4, hy + 14 + i * 4);
  await go('pointerDown');
  while (!c.querySelector('.as-parts .now') && ++i < 60) await go('pointerMove');
  await go('pointerUp');
  expect(row('左 A 销 Φ2×12').textContent).toContain('吸上了');
  expect(side().getAttribute('aria-label')).toBe('这一步');
  expect(side().textContent).toContain('把 左 A 销 Φ2×12 插进 手掌 v3');
}, 20000);

it('「再对上一处」不列会让轴整根离开孔的面', async () => {
  await open();
  align('左 A 销 Φ2×12', 's1', '手掌 v3', 'h2');
  fireEvent.click(screen.getByRole('button', { name: '再对上一处…' }));
  fireEvent.click(listed('左 A 销 Φ2×12', 'p1'));
  const groups = [...side().querySelectorAll('.as-list details')].map((s) => s.querySelector('h3')!.textContent);
  expect(groups).toContain('手掌 v3');
  expect(groups).not.toContain('舵盘中心螺丝');
}, 20000);

it('撤销时清单和 3D 里的圈一起收；按住回车不放不会一路选到记下', async () => {
  const c = await open();
  align('左 A 销 Φ2×12', 's1', '手掌 v3', 'h2');
  fireEvent.keyDown(document.body, { key: 'Enter', repeat: true });
  expect(c.querySelector('.as-state')!.textContent).toMatch(/^还没拼/);
  fireEvent.click(screen.getByRole('button', { name: '再对上一处…' }));
  const first = listed('左 A 销 Φ2×12', 'p1');
  first.focus();
  expect(fireEvent.keyDown(first, { key: 'Enter', repeat: true })).toBe(false);
  expect(c.querySelector('.as-over .face')).toBeTruthy();
  fireEvent.keyDown(window, { key: 'z', metaKey: true });
  expect(side().querySelector('.as-list')).toBeNull();
  expect(c.querySelector('.as-over .face')).toBeNull();
}, 20000);

it('窄屏不能拼；入口页有指过来的按钮，窄屏只写要在电脑上做', async () => {
  wide.v = false;
  Object.assign(window, { innerWidth: 390 });
  render(<App />);
  expect(await screen.findByText('拼装要在电脑上做')).toBeTruthy();
  cleanup();
  history.replaceState(null, '', '/');
  const { container } = render(<App />);
  await beat(200);
  expect(container.querySelector('a[href="/assemble"]')).toBeNull();
  expect(container.textContent).toContain('要在电脑上打开这个网页');
  expect(parseRoute('/assemble')).toEqual({ page: 'assemble' });
  expect(parseRoute('/assemble/x')).toEqual({ page: 'unknown' });
});

it('挨得太近的刻度合成一个，字写在一起；比到底更深的不画', () => {
  const d = { max: 10, stops: [{ depth: 0, kind: 'tip_at_mouth' }, { depth: 9.9, kind: 'shoulder' }, { depth: 10, kind: 'tip_at_bottom' }, { depth: 12, kind: 'top_flush' }] } as any;
  expect(ticksOf(d, 1000).map((t) => [t.depth, t.text.split('，').length])).toEqual([[0, 1], [9.9, 2]]);
  // 缩得很小时，隔得远的也叠在一起了
  expect(ticksOf(d, 1)).toHaveLength(1);
});

it('转把手转到对上第二处孔，松手：停下来，还能记', async () => {
  sure.v = true;
  const set = vi.spyOn(Viewer.prototype, 'setParts');
  const c = await open();
  const v = (set.mock.instances as unknown as Viewer[]).find((q) => q.canvas === canvas())!;
  const list = sample.parts.map((p, i) => ({ id: `i${i + 1}`, name: p.name, features: p.features as unknown as Features }));
  const id = (name: string) => list.find((p) => p.name.includes(name))!.id;
  const t0 = spread(list, id('左 A 销'));
  const px = (name: string, feature: string, end: number) => v.project((find(t0, { instance: id(name), feature }) as any).ends[end].mouth);
  // 「舵机耳朵 M2×8 自攻 ×2」的一颗，尖对到手掌底下的孔 8
  const [tip, tail, hole] = [px('舵机耳朵', 's2', 1), px('舵机耳朵', 's2', 0), px('手掌', 'h8', 0)];
  const [x, y] = [(tip.x + tail.x) / 2, (tip.y + tail.y) / 2];
  const [dx, dy] = [hole.x - tip.x, hole.y - tip.y];
  await mouse('pointerDown', x, y);
  await mouse('pointerMove', x + dx / 2, y + dy / 2, { altKey: true });
  await mouse('pointerMove', x + dx, y + dy);
  await mouse('pointerUp', x + dx, y + dy);
  await beat();
  expect(side().textContent).toMatch(/孔 Ø1\.70.*转多少：拖弧形把手/);
  const knob = c.querySelector<HTMLElement>('.as-knob')!;
  const [kx, ky] = spot(knob).map((n) => n + 15);
  // 把手没了以后，浏览器把事件发给底下的画布
  const on = (type: string, cx: number, cy: number, buttons = 1) => act(async () => void (knob.isConnected ? knob : canvas()).dispatchEvent(Object.assign(new MouseEvent(type, { bubbles: true, cancelable: true, clientX: cx, clientY: cy, buttons }), { pointerId: 1, pointerType: 'mouse' })));
  await on('pointerdown', kx, ky);
  await on('pointermove', kx + 1, ky);
  await on('pointerup', kx + 1, ky, 0);
  await beat();
  expect(side().textContent).toContain('转多少：定了');
  expect(row('舵机耳朵 M2×8 自攻 ×2').textContent).not.toContain('松手停在这');
  fireEvent.keyDown(window, { key: 'Enter' });
  expect(c.querySelector('.as-state')!.textContent).toBe('拼了 1 步，都没查');
}, 20000);

it('记下以后又挪了件：不出「撤销这一步」；拖到一半撤销、重做按不了', async () => {
  const c = await open();
  const [x, y] = await dragPin(c);
  expect((screen.getByRole('button', { name: '撤销' }) as HTMLButtonElement).disabled).toBe(true);
  await mouse('pointerUp', x, y);
  await beat();
  fireEvent.click(screen.getByRole('button', { name: /记成一步/ }));
  more();
  expect(screen.getByRole('button', { name: '撤销这一步' })).toBeTruthy();
  await beat();
  const p = pinAt();
  await mouse('pointerDown', p.x, p.y);
  await mouse('pointerMove', p.x - 40, p.y + 30);
  expect((screen.getByRole('button', { name: '撤销' }) as HTMLButtonElement).disabled).toBe(true);
  await mouse('pointerUp', p.x - 40, p.y + 30);
  expect((screen.getByRole('button', { name: '撤销' }) as HTMLButtonElement).disabled).toBe(false);
  more();
  expect(screen.queryByRole('button', { name: '撤销这一步' })).toBeNull();
}, 20000);

it('第二处没对准，记下以后卡上照样写差多少', () => {
  const list = sample.parts.map((p, i) => ({ id: `i${i + 1}`, name: p.name, features: p.features as unknown as Features }));
  const [pin, palm] = ['左 A 销', '手掌'].map((n) => list.find((p) => p.name.includes(n))!.id);
  const t = tableOf(spread(list, pin));
  const mates = [{ kind: 'coaxial' as const, mine: 's1', to: { instance: palm, feature: 'h2' }, flip: false }];
  const r = render(<StepCard table={t} step={{ n: 1, id: pin, mates, open: [], off: 0.25, far: false, picked: false } as any} nameOf={(x) => x} link="off" state={null} out={null} margin={null} issue={null} onAgain={() => {}} onSay={() => {}} onOpenStep={() => {}} onIssue={() => {}} onAsk={() => {}} />);
  expect(r.container.textContent).toContain('第二处还差 0.25 mm 没对准');
});

/** 把「舵机耳朵 M2×8 自攻 ×2」的一颗吸到手掌底下的孔 8 */
async function screwIn() {
  const v = (views.mock.instances as Viewer[]).findLast((q) => q.canvas === canvas())!;
  const list = sample.parts.map((p, i) => ({ id: `i${i + 1}`, name: p.name, features: p.features as unknown as Features }));
  const id = (name: string) => list.find((p) => p.name.includes(name))!.id;
  const t0 = spread(list, id('左 A 销'));
  const px = (name: string, feature: string, end: number) => v.project((find(t0, { instance: id(name), feature }) as any).ends[end].mouth);
  const [tip, tail, hole] = [px('舵机耳朵', 's2', 1), px('舵机耳朵', 's2', 0), px('手掌', 'h8', 0)];
  const [x, y, dx, dy] = [(tip.x + tail.x) / 2, (tip.y + tail.y) / 2, hole.x - tip.x, hole.y - tip.y];
  await mouse('pointerDown', x, y);
  await mouse('pointerMove', x + dx / 2, y + dy / 2, { altKey: true });
  await mouse('pointerMove', x + dx, y + dy);
  await mouse('pointerUp', x + dx, y + dy);
  await beat();
  return v;
}
/** 把手没了以后，浏览器把事件发给底下的画布 */
const on = (el: Element, type: string, x: number, y: number, buttons: number) =>
  act(async () => void (el.isConnected ? el : canvas()).dispatchEvent(Object.assign(new MouseEvent(type, { bubbles: true, cancelable: true, clientX: x, clientY: y, buttons }), { pointerId: 1, pointerType: 'mouse' })));

it('按住把手还没动就按 Esc：以后没按键的鼠标划过把手，件不动，记过的步不丢', async () => {
  sure.v = true;
  const c = await open();
  const state = () => c.querySelector('.as-state')!.textContent;
  await screwIn();
  const old = c.querySelector('.as-knob')!;
  const [x, y] = spot(old).map((n) => n + 15);
  await on(old, 'pointerdown', x, y, 1);
  fireEvent.keyDown(window, { key: 'Escape' });
  await on(old, 'pointerup', x, y, 0);
  expect(c.querySelector('.as-parts .now')!.textContent).toBe('吸上了');
  fireEvent.keyDown(window, { key: 'Escape' }); // 按住时不收 Esc，这一下才松开
  await beat();
  // 记一步：销进手掌
  const p = pinAt();
  await mouse('pointerDown', p.x, p.y);
  let i = 0;
  while (i++ < 60 && !c.querySelector('.as-parts .now')) await mouse('pointerMove', p.x - i * 4, p.y + i * 4);
  await mouse('pointerUp', p.x - (i - 1) * 4, p.y + (i - 1) * 4);
  fireEvent.keyDown(window, { key: 'Enter' });
  expect(state()).toBe('拼了 1 步，都没查');
  await beat();
  // 再吸上螺丝，鼠标没按键，从把手上划过
  await screwIn();
  const knob = c.querySelector('.as-knob')!;
  const [u, v] = spot(knob).map((n) => n + 15);
  await on(knob, 'pointermove', u + 1, v, 0);
  expect(state()).toBe('拼了 1 步，都没查');
  expect(row('舵机耳朵 M2×8 自攻 ×2').textContent).not.toContain('松手停在这');
}, 20000);

it('转到一半画面丢了又回来：不停在半截', async () => {
  sure.v = true;
  const c = await open();
  const v = await screwIn();
  const knob = c.querySelector('.as-knob')!;
  const [x, y] = spot(knob).map((n) => n + 15);
  await on(knob, 'pointerdown', x, y, 1);
  await on(knob, 'pointermove', x + 1, y, 1);
  await act(async () => v.onLost());
  await on(knob, 'pointerup', x + 1, y, 0);
  await act(async () => v.onRestored());
  await beat();
  expect(row('舵机耳朵 M2×8 自攻 ×2').textContent).not.toContain('松手停在这');
}, 20000);

it('转到一半鼠标被别处抢走：回到按下以前，还能记', async () => {
  sure.v = true;
  const c = await open();
  await screwIn();
  const was = side().textContent;
  const knob = c.querySelector('.as-knob')!;
  const [x, y] = spot(knob).map((n) => n + 15);
  await on(knob, 'pointerdown', x, y, 1);
  await on(knob, 'pointermove', x + 1, y, 1);
  expect(side().textContent).not.toBe(was);
  await on(knob, 'lostpointercapture', x + 1, y, 1);
  expect(side().textContent).toBe(was);
  // 松手没收到，鼠标再过来时没按着键：也回到按下以前
  await on(knob, 'pointerdown', x, y, 1);
  await on(knob, 'pointermove', x + 1, y, 1);
  await on(knob, 'pointermove', x + 2, y, 0);
  expect(side().textContent).toBe(was);
  expect(screen.getByRole('button', { name: /记成一步/ })).toBeTruthy();
}, 20000);

it('拖到一半，焦点在卡上的按钮时按回车：不收', async () => {
  const c = await open();
  const [x, y] = await dragPin(c);
  await mouse('pointerUp', x, y);
  await beat();
  const p = pinAt();
  await mouse('pointerDown', p.x, p.y);
  await mouse('pointerMove', p.x, p.y + 20);
  const was = side().textContent;
  fireEvent.click(screen.getByRole('button', { name: '浅 0.5 毫米' }));
  expect(side().textContent).toBe(was);
  expect(c.querySelector('.as-parts .now')!.textContent).toContain('松手停在这');
}, 20000);

it('先贴面、再对孔：不列整根在孔外的', async () => {
  await open();
  align('左 A 销 Φ2×12', 'p1', '手掌 v3', 'p6');
  fireEvent.click(screen.getByRole('button', { name: '再对上一处…' }));
  fireEvent.click(listed('左 A 销 Φ2×12', 's1'));
  expect([...side().querySelectorAll('section h3')].map((h) => h.textContent).filter((t) => t!.startsWith('夹爪舵盘'))).toEqual([]);
}, 20000);

it('两颗螺丝在一个文件里：引擎说认不准，拖到孔上不自动吸', async () => {
  await open();
  await screwIn();
  expect(document.querySelector('.as-knob.turn')).toBeNull();
}, 20000);

it('两颗连着的螺丝：第一颗还停在孔口，也能再对第二颗', async () => {
  await open();
  align('舵机耳朵 M2×8 自攻 ×2', 's2', '手掌 v3', 'h6');
  fireEvent.click(screen.getByRole('button', { name: '再对上一处…' }));
  fireEvent.click(listed('舵机耳朵 M2×8 自攻 ×2', 's4'));
  fireEvent.click(listed('手掌 v3', 'h8'));
  expect(side().textContent).toContain('转多少：定了');
}, 20000);

it('刻度：转的时候收起来；另一根手指去拖这个件、都松开以后，刻度还在', async () => {
  sure.v = true;
  const c = await open();
  await screwIn();
  const ticks = () => c.querySelectorAll('.as-tick').length;
  const n = ticks();
  expect(n).toBeGreaterThan(0);
  const knob = c.querySelector('.as-knob.turn')!;
  const [x, y] = spot(knob).map((v) => v + 15);
  await on(knob, 'pointerdown', x, y, 1);
  expect(ticks()).toBe(0);
  const v = (views.mock.instances as Viewer[]).findLast((q) => q.canvas === canvas())!;
  const s = ([...(v as any).nodes.values()] as any[]).find((q) => q.part.label.startsWith('舵机耳朵'));
  // 在画布上找到这个件点得中的一处
  let at: { x: number; y: number } | null = null;
  for (let i = -60; i <= 60 && !at; i += 3) for (let j = -60; j <= 90 && !at; j += 3) if (v.pick(x + i, y + j)?.name === s.part.name) at = { x: x + i, y: y + j };
  await mouse('pointerDown', at!.x, at!.y);
  await mouse('pointerMove', at!.x, at!.y + 6);
  expect(c.querySelector('.as-stage.dragging')).toBeTruthy();
  await mouse('pointerUp', at!.x, at!.y + 6);
  await on(knob, 'pointerup', x, y, 0);
  await beat();
  expect(ticks()).toBe(n);
}, 20000);

const inHand = async (name: string, id: string, pose: readonly number[] = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0]) => {
  const p = sample.parts.find((x) => x.name === name)!;
  const piece = { id: 'x', name, features: p.features as unknown as Features, pose } as any;
  return namesOf(piece, await loadPart(`meshes/${p.mesh}`), piece.features.features).get(id);
};
it('清单上的叫法：孔带直径，平面说朝哪边、在哪里；同一个件里不重样；件翻过来跟着变', async () => {
  await open();
  for (const p of sample.parts) {
    fireEvent.click(screen.getByRole('button', { name: `对位：${p.name}` }));
    const names = [...side().querySelectorAll('.as-list [data-spot]')].map((b) => b.firstChild!.textContent!);
    expect(names.length).toBeGreaterThan(0);
    expect(new Set(names).size).toBe(names.length);
    expect(names.every((n) => /^(孔|轴) Ø[\d.]+　长|^(顶面|底面|左侧面|右侧面|前面|后面|斜面)/.test(n))).toBe(true);
    fireEvent.click(screen.getByRole('button', { name: '不对了，关掉' }));
  }
  expect(await inHand('手掌 v3', 'p8')).toBe('顶面');
  expect(await inHand('手掌 v3', 'p11')).toBe('顶面往下 3.9 mm');
  expect(await inHand('手掌 v3', 'p8', [1, 0, 0, 0, 0, -1, 0, 0, 0, 0, -1, 0])).toBe('底面');
  expect(await inHand('手掌 v3', 'h8')).toBe('孔 Ø1.70　长 6.3，靠左');
  // 绕竖轴转一点：大面还在最外边
  const [c, s] = [Math.cos(-0.3948), Math.sin(-0.3948)];
  expect(await inHand('左内连杆', 'p3', [c, -s, 0, 0, s, c, 0, 0, 0, 0, 1, 0])).toMatch(/^左侧面(，|$)/);
}, 20000);

it('平面在 3D 里整块亮：亮的就是那一块，大小和量的一样；点在上面认得回来', async () => {
  for (const p of sample.parts) {
    const g = await loadPart(`meshes/${p.mesh}`);
    const f = p.features as unknown as Features;
    for (const x of f.features) {
      if (x.kind !== 'plane' || x.area < 1) continue;
      const tris = patchOf(g, x);
      const size = tris.reduce((s, [a, b, c]) => s + len(cross(sub(b, a), sub(c, a))) / 2, 0);
      expect(Math.abs(size - x.area) / x.area, `${p.name} ${x.id}`).toBeLessThan(0.03);
      const [a, b, c] = tris[0];
      expect(featureAt(g, f, [0, 1, 2].map((i) => (a[i] + b[i] + c[i]) / 3) as [number, number, number])?.id, `${p.name} ${x.id}`).toBe(x.id);
    }
  }
}, 20000);

it('「对位…」开着时在 3D 里点：先点自己的轴，再点手掌的孔，就吸上了；选不了的点了没反应', async () => {
  const c = await open();
  const v = (views.mock.instances as Viewer[]).findLast((q) => q.canvas === canvas())!;
  fireEvent.click(screen.getByRole('button', { name: '对位：左 A 销 Φ2×12' }));
  const mouth = (find(tableOf(spread(sample.parts.map((p, i) => ({ id: `i${i + 1}`, name: p.name, features: p.features as unknown as Features })), 'i9')).pieces, { instance: 'i1', feature: 'h2' }) as any).ends[0].mouth;
  const hole = v.project(mouth);
  const click = async (at: { x: number; y: number }) => {
    await mouse('pointerDown', at.x, at.y);
    await mouse('pointerUp', at.x, at.y);
  };
  // 还没选自己的，指着、点手掌：不亮，没反应
  await mouse('pointerMove', hole.x, hole.y, { buttons: 0 });
  expect(c.querySelector('.as-over .ring.first')).toBeNull();
  await click(hole);
  expect(side().textContent).toContain('先选它自己的哪一处');
  await click(pinAt());
  expect(side().textContent).toContain('用它的 轴 Ø2.00');
  await mouse('pointerMove', hole.x, hole.y, { buttons: 0 });
  expect(listed('手掌 v3', 'h2').className).toBe('on');
  expect(c.querySelector('.as-over .ring.first')).toBeTruthy();
  await click(hole);
  expect(side().textContent).toMatch(/把 左 A 销 Φ2×12 插进 手掌 v3.*轴线：定了/);
}, 20000);

it('「往里多少」和件的真实样子对得上', async () => {
  await open();
  const off: string[] = [];
  for (const p of sample.parts) {
    const g = await loadPart(`meshes/${p.mesh}`);
    fireEvent.click(screen.getByRole('button', { name: `对位：${p.name}` }));
    for (const b of side().querySelectorAll<HTMLElement>('[data-spot]')) {
      const name = b.firstChild!.textContent!;
      const f = (p.features as unknown as Features).features.find((x) => x.id === b.dataset.spot!.split('|')[1])!;
      if (f.kind !== 'plane' || name.startsWith('斜面')) continue;
      const along = (v: ArrayLike<number>, i = 0) => v[i] * f.normal[0] + v[i + 1] * f.normal[1] + v[i + 2] * f.normal[2];
      let out = -Infinity;
      for (let i = 0; i < g.pos.length; i += 3) out = Math.max(out, along(g.pos, i));
      const real = out - along(f.point);
      if (Math.abs(Number(/ ([\d.]+) mm/.exec(name)?.[1] ?? 0) - real) > 0.2) off.push(`${p.name} ${f.id}：${name}，量出来 ${real.toFixed(2)}`);
    }
    fireEvent.click(screen.getByRole('button', { name: '不对了，关掉' }));
  }
  expect(off).toEqual([]);
}, 20000);

it('从底下点通孔朝下的那个口，亮的、停的都是这个口', async () => {
  const set = vi.spyOn(Viewer.prototype, 'setPose');
  const c = await open();
  const v = (views.mock.instances as Viewer[]).findLast((q) => q.canvas === canvas())!;
  await act(async () => v.flyTo(v.fitView(-62, -40), 0));
  await beat(300);
  fireEvent.click(screen.getByRole('button', { name: '对位：左 A 销 Φ2×12' }));
  fireEvent.click(listed('左 A 销 Φ2×12', 's1'));
  const list = sample.parts.map((p, i) => ({ id: `i${i + 1}`, features: p.features as unknown as Features }));
  const low = (find(spread(list, 'i9'), { instance: 'i8', feature: 'h1' }) as any).ends[1].mouth;
  const at = v.project(low);
  await mouse('pointerMove', at.x, at.y, { buttons: 0 });
  const ys = [...c.querySelector('.as-over .ring.first path')!.getAttribute('d')!.matchAll(/,([\d.]+)/g)].map((m) => +m[1]);
  expect.soft(Math.abs((Math.min(...ys) + Math.max(...ys)) / 2 - at.y)).toBeLessThan(2);
  await mouse('pointerDown', at.x, at.y);
  await mouse('pointerUp', at.x, at.y);
  const pose = set.mock.calls.findLast((q) => q[0] === 'i9')![1];
  const pin = (find([{ ...list[8], pose }] as any, { instance: 'i9', feature: 's1' }) as any).ends.map((e: any) => e.mouth[2]);
  expect(Math.max(...pin)).toBeCloseTo(low[2], 2);
}, 20000);

it('剖面开着，指着、点手掌的切面，不亮也选不了背后看不见的面', async () => {
  await open();
  fireEvent.click(screen.getByRole('switch', { name: '剖面' }));
  await beat(300);
  fireEvent.click(screen.getByRole('button', { name: '对位：左内连杆' }));
  fireEvent.click(listed('左内连杆', 'p1'));
  await mouse('pointerMove', 560, 324, { buttons: 0 });
  expect.soft(side().querySelector('.as-list .on')?.textContent).toBeUndefined();
  await mouse('pointerDown', 560, 324);
  await mouse('pointerUp', 560, 324);
  expect(side().textContent).toContain('再选对谁的哪一处');
}, 20000);

it('通孔中间按住转镜头，不算点它', async () => {
  await open();
  const v = (views.mock.instances as Viewer[]).findLast((q) => q.canvas === canvas())!;
  fireEvent.click(screen.getByRole('button', { name: '对位：左内连杆' }));
  const list = sample.parts.map((p, i) => ({ id: `i${i + 1}`, features: p.features as unknown as Features }));
  const mouth = (find(spread(list, 'i9'), { instance: 'i8', feature: 'h1' }) as any).ends[0].mouth;
  // 凑近了看，孔中间是空的
  const close = () => act(async () => v.flyTo(v.fitView(-62, 89, { focus: { at: mouth, zoom: 6 } }), 0));
  await close();
  await beat(300);
  const at = v.project(mouth);
  expect(v.pick(at.x, at.y)).toBeNull();
  await mouse('pointerDown', at.x, at.y);
  await mouse('pointerMove', at.x + 30, at.y);
  await mouse('pointerUp', at.x + 30, at.y);
  expect(side().textContent).toContain('先选它自己的哪一处');
  await close();
  await beat(300);
  await mouse('pointerDown', at.x, at.y);
  await mouse('pointerUp', at.x, at.y);
  expect(side().textContent).toContain('用它的 孔 Ø2.20');
}, 20000);

const poke = async (who: string, own: string, to: string, f: string, end: 0 | 1, below = false) => {
  const set = vi.spyOn(Viewer.prototype, 'setPose');
  const c = await open();
  const v = (views.mock.instances as Viewer[]).findLast((q) => q.canvas === canvas())!;
  if (below) await act(async () => v.flyTo(v.fitView(-62, -40), 0));
  await beat(300);
  const list = sample.parts.map((p, i) => ({ id: `i${i + 1}`, features: p.features as unknown as Features }));
  const id = (n: string) => `i${sample.parts.findIndex((p) => p.name === n) + 1}`;
  const ends = (find(spread(list, 'i9'), { instance: id(to), feature: f }) as any).ends.map((e: any) => ({ mouth: e.mouth, at: v.project(e.mouth) }));
  fireEvent.click(screen.getByRole('button', { name: `对位：${who}` }));
  fireEvent.click(listed(who, own));
  const { at } = ends[end];
  await mouse('pointerMove', at.x, at.y, { buttons: 0 });
  const d = c.querySelector('.as-over .ring.first path')?.getAttribute('d');
  const ys = [...(d ?? '').matchAll(/,([\d.]+)/g)].map((m) => +m[1]);
  /** 圈的中间离每一头几个像素；没亮就是 null */
  const ring = d ? ends.map((e: any) => Math.abs((Math.min(...ys) + Math.max(...ys)) / 2 - e.at.y)) : null;
  await mouse('pointerDown', at.x, at.y);
  await mouse('pointerUp', at.x, at.y);
  const pose = set.mock.calls.findLast((q) => q[0] === id(who))![1];
  const mine = (find([{ ...list.find((q) => q.id === id(who))!, pose }] as any, { instance: id(who), feature: own }) as any).ends;
  /** 对上以后，自己这一处离每一头几毫米 */
  const gap = ends.map((e: any) => Math.min(...mine.map((m: any) => len(sub(m.mouth, e.mouth)))));
  return { ring, gap };
};
it('手掌的盲孔去套销，点销的哪一头，亮的和套上的是同一头', async () => {
  const { ring, gap } = await poke('手掌 v3', 'h6', '左 A 销 Φ2×12', 's1', 1);
  expect(ring![1]).toBeLessThan(2);
  expect(gap[1]).toBeLessThan(0.05);
}, 20000);
it('从底下点手掌 h3 进不去的那个口：不亮', async () => {
  const { ring } = await poke('左 A 销 Φ2×12', 's1', '手掌 v3', 'h3', 1, true);
  expect(ring).toBeNull();
}, 20000);
it('选自己那一处时不分头：通孔两头都圈上', async () => {
  const c = await open();
  fireEvent.click(screen.getByRole('button', { name: '对位：左内连杆' }));
  listed('左内连杆', 'h1').focus();
  expect(c.querySelectorAll('.as-over .ring.first')).toHaveLength(2);
}, 20000);

it('选了一半换去对别的件：不带着上一个件选的那一处；小一点的面点开才列', async () => {
  await open();
  fireEvent.click(screen.getByRole('button', { name: '对位：左内连杆' }));
  const few = side().querySelectorAll('[data-spot]').length;
  fireEvent.click(screen.getByRole('button', { name: /^还有 \d+ 个小一点的面$/ }));
  expect(side().querySelectorAll('[data-spot]').length).toBeGreaterThan(few);
  fireEvent.click(listed('左内连杆', 'p1'));
  expect(side().textContent).toContain('用它的');
  fireEvent.click(screen.getByRole('button', { name: '对位：手掌 v3' }));
  expect(side().textContent).toContain('先选它自己的哪一处');
  fireEvent.keyDown(document.body, { key: 'Escape' });
  expect(side().textContent).toContain('帮我摆好');
}, 20000);

it('照着拼完 5 步，不用检查程序：每步都有结果，写明是事先查好的；问松紧，答了就有', async () => {
  const c = await open();
  expect(c.querySelector('.as-head')!.textContent).toContain('样例零件，结果是事先查好的');
  const guide = () => c.querySelector('.as-guide')!;
  for (let n = 1; n <= 5; n++) {
    expect(guide().textContent).toContain(`第 ${n} 步，共 5 步`);
    fireEvent.click(screen.getByRole('button', { name: '帮我摆好' }));
    await vi.waitFor(async () => { await beat(); more(); expect(side().querySelector('.issue-list')).toBeTruthy(); }, { timeout: 5000 });
    expect(side().textContent).toContain(`第 ${n} 步`);
  }
  expect(guide().textContent).toContain('5 步都拼完了');
  // 左内连杆：猜的方向进不去，换成引擎找到的那边
  for (const f of ['h2', 'h5']) {
    await vi.waitFor(async () => { await beat(); expect(screen.getByRole('group', { name: /要哪一种/ })).toBeTruthy(); }, { timeout: 5000 });
    expect(c.querySelector('.as-ask-one')!.textContent, f).toContain('手掌 v3 的孔');
    fireEvent.click(screen.getByRole('button', { name: '压紧不动' }));
  }
  await vi.waitFor(async () => { await beat(); expect(side().textContent).toMatch(/难装.*为什么.*怎么办.*另外还有 2 处难装/); }, { timeout: 5000 });
  fireEvent.click(within(c.querySelector<HTMLElement>('.as-rail')!).getByRole('button', { name: /左内连杆/ }));
  await vi.waitFor(async () => { await beat(); fireEvent.click(screen.getByRole('button', { name: '改成从这边进' })); }, { timeout: 5000 });
  await vi.waitFor(async () => { await beat(); more(); expect(side().textContent).toContain('0.14 mm'); }, { timeout: 5000 });
  expect(c.querySelector('.as-state')!.textContent).not.toContain('都没查');
}, 30000);

it('网站上放自己的零件：不收，直说要装什么，不像坏了', async () => {
  const c = await open();
  const box = c.querySelector<HTMLElement>('.as-more')!;
  expect(box.textContent).toMatch(/拼自己的零件，要先在自己电脑上装检查程序.*怎么装/);
  expect(box.querySelector('a')!.getAttribute('href')).toBe('/setup');
  const e = Object.assign(new Event('drop', { bubbles: true, cancelable: true }), { dataTransfer: { types: ['Files'], items: [], files: [new File(['x'], '我的.step')] } });
  await act(async () => void window.dispatchEvent(e));
  await beat();
  // 浏览器不会把文件打开、把这一页顶掉
  expect(e.defaultPrevented).toBe(true);
  await vi.waitFor(async () => { await beat(); expect(c.querySelector('.as-more [role=alert]')?.textContent).toContain('没有放进来'); }, { timeout: 5000 });
  cleanup();
  history.replaceState(null, '', '/setup');
  const { container } = render(<App />);
  // 一行全包；网址里的版本和安装包的一样
  const version = /^version = "(.+)"/m.exec(fs.readFileSync(path.join(import.meta.dirname, '../../pyproject.toml'), 'utf8'))![1];
  const wheel = `https://assembly.haoqianglyu.com/get/print_assembly_check-${version}-py3-none-any.whl pac serve`;
  expect(container.querySelector('pre')!.textContent).toContain(wheel);
  expect(container.querySelector('pre')!.textContent).toContain('command -v uvx');
  fireEvent.click(screen.getByRole('button', { name: 'Windows' }));
  expect(container.querySelector('pre')!.textContent).toContain(wheel);
  expect(container.querySelector('pre')!.textContent).toContain('install.ps1');
}, 20000);

it('照着拼的那个件上已经装了别的：「帮我摆好」不扯散，说清楚先撤销哪一件；撤销以后照常', async () => {
  const c = await open();
  align('夹爪舵盘（短单臂，不剪）', 'h6', '夹爪舵机 SC09', 's1');
  // 手里的还没记下，不能一点就把它放回去
  expect(screen.queryByRole('button', { name: '帮我摆好' })).toBeNull();
  fireEvent.click(screen.getByRole('button', { name: /记成一步/ }));
  await beat();
  fireEvent.click(screen.getByRole('button', { name: '帮我摆好' }));
  const guide = () => c.querySelector('.as-guide')!.textContent;
  expect(guide()).toContain('夹爪舵机 SC09 上已经装了别的，单独搬会散开');
  expect(c.querySelectorAll('.as-rail li')).toHaveLength(2);
  // 记成一步、吸上去，各撤销一次
  fireEvent.click(screen.getByRole('button', { name: '撤销' }));
  await beat();
  fireEvent.click(screen.getByRole('button', { name: '撤销' }));
  await beat();
  expect(guide()).not.toContain('已经装了别的');
  fireEvent.click(screen.getByRole('button', { name: '帮我摆好' }));
  await beat();
  expect(guide()).toContain('第 2 步');
}, 20000);
