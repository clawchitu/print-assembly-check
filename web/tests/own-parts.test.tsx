// 放自己的零件进来：传、读、用不了的写原因、一批一起摆上台，拼的时候还能再加。引擎是假的，见 fake-service.ts。
import fs from 'node:fs';
import path from 'node:path';
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';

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
import { takeKey } from '../src/assemble/service';
import sample from '../public/parts/walle_step14.json';
import { onScreenBox, roomFor, spread } from '../src/assemble/layout';
import { HERE, moved, spun } from '../src/assemble/pose';
import { type Table, arrive, canTake, commit, record, snap, start, tableOf, takeAway, undo } from '../src/assemble/table';
import { freshName, guessKind } from '../src/assemble/useParts';
import { go } from '../src/route';
import { keptNow } from '../src/ui/useKept';
import { FakeService } from './fake-service';

let fake: FakeService;
let down = false;
beforeAll(() => {
  window.matchMedia = ((media: string) => ({ media, matches: media.includes('reduced-motion') || media.includes('min'), addEventListener() {}, removeEventListener() {} })) as any;
  Element.prototype.getBoundingClientRect = () => ({ left: 0, top: 0, right: 1440, bottom: 900, width: 1440, height: 900 }) as DOMRect;
  globalThis.fetch = (async (url: string, init: any = {}) => {
    if (url.startsWith('/api/')) {
      if (down) throw new TypeError('连不上');
      const { status, body } = fake.handle(init.method ?? 'GET', url, init.headers?.['X-Pac-Key'] ?? null, init.body ?? '');
      return body instanceof Uint8Array ? new Response(body as any, { status }) : new Response(JSON.stringify(body), { status });
    }
    const f = path.join(import.meta.dirname, '../public', url);
    return fs.existsSync(f) ? new Response(fs.readFileSync(f), { headers: { 'content-type': 'application/json' } }) : new Response('', { status: 404 });
  }) as any;
});
beforeEach(() => {
  fake = new FakeService();
  down = false;
  Object.assign(window, { innerWidth: 1440 });
  history.replaceState(null, '', '/assemble#key=k');
  takeKey();
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); });
const beat = (ms = 60) => act(() => new Promise<void>((r) => setTimeout(r, ms)));
const until = (f: () => void) => vi.waitFor(async () => { await beat(); f(); }, { timeout: 8000 });
const press = (name: string | RegExp) => fireEvent.click(screen.getByRole('button', { name }));
const list = () => [...document.querySelectorAll('.as-parts li > div > p:first-child')].map((p) => p.textContent);
const real = (name: string) => {
  const p = sample.parts.find((x) => x.name === name)!;
  return { sha256: p.features.sha256, features: p.features, mesh: new Uint8Array(fs.readFileSync(path.join(import.meta.dirname, '../public/meshes', p.mesh))) };
};
const step = (name: string, size = 10) => new File([new Uint8Array(size)], name);
const choose = (files: File[]) => fireEvent.change(document.querySelector('input[type=file]')!, { target: { files } });
beforeEach(() => {
  fake.o.files = { '手掌.step': real('手掌 v3'), 'pin 2x12.STP': real('左 A 销 Φ2×12'), '坏的.step': '里面没有实体' };
});

const open = async () => {
  render(<App />);
  await until(() => expect(document.querySelector('input[type=file]')).toBeTruthy());
};

it('一批一起摆上台；用不了的写原因，留着让人看；不读样例', async () => {
  await open();
  expect(screen.getByRole('heading', { level: 1 }).textContent).toBe('把要装在一起的零件放进来');
  choose([step('手掌.step'), step('坏的.step'), step('图.png'), step('pin 2x12.STP'), step('太大.step', 2000)]);
  expect(document.querySelector('.as-coming')!.textContent).toContain('图.png　用不了：只收 STEP 文件');
  await until(() => expect(list()).toEqual(['手掌', 'pin 2x12']));
  const bad = [...document.querySelectorAll('.as-coming li')].map((l) => l.textContent);
  expect(bad).toEqual([expect.stringContaining('坏的.step　用不了：里面没有实体'), expect.stringContaining('图.png'), expect.stringMatching(/太大\.step　用不了：超过 \d+ MB，太大了/)]);
  fireEvent.click(document.querySelector('.as-coming li button')!);
  expect(document.querySelectorAll('.as-coming li')).toHaveLength(2);
  expect(document.querySelector('.as-head')!.textContent).toContain('自己的零件');
  // 拼上、能查，交的是传上来的那两个文件
  await until(() => expect(document.querySelector('.as-tag.hint')).toBeTruthy());
  press('对位：pin 2x12');
  const side = document.querySelector('.as-side')!;
  const spot = (n: number, f: string) => fireEvent.click(side.querySelector(`[data-spot$="|${f}"][data-spot^="own-${n}|"]`) ?? side.querySelector(`[data-spot$="|${f}"]`)!);
  spot(2, 's1');
  spot(1, 'h2');
  for (let i = 0; i < 4; i++) press('深 0.5 毫米');
  press(/记成一步/);
  await until(() => expect(fake.asked.at(-1)?.table.instances.map((i: any) => [i.label, i.file, i.kind])).toEqual([['手掌', real('手掌 v3').sha256, 'printed'], ['pin 2x12', real('左 A 销 Φ2×12').sha256, 'standard']]));
  expect(fake.sampled).toBe(0);
}, 30000);

it('拼的时候再加、再来一个、拿走；拿走能撤销', async () => {
  await open();
  choose([step('手掌.step')]);
  await until(() => expect(document.querySelector('.as-side')!.textContent).toContain('再放一个零件进来'));
  choose([step('pin 2x12.STP')]);
  await until(() => expect(list()).toEqual(['手掌', 'pin 2x12']));
  press('pin 2x12');
  press('再来一个：pin 2x12');
  await until(() => expect(list()).toEqual(['手掌', 'pin 2x12', 'pin 2x12（第 2 个）']));
  press('拿走：pin 2x12');
  expect(list()).toEqual(['手掌', 'pin 2x12（第 2 个）']);
  press('撤销');
  expect(list()).toEqual(['手掌', 'pin 2x12', 'pin 2x12（第 2 个）']);
}, 30000);

it('软的：名字像的先问，点了才算；交出去标明是人说的，能改回，刷新还在', async () => {
  fake.o.files!['左硅胶垫.step'] = real('手掌 v3');
  await open();
  choose([step('左硅胶垫.step'), step('pin 2x12.STP')]);
  await until(() => expect(list()).toEqual(['左硅胶垫', 'pin 2x12']));
  expect(screen.getAllByRole('group', { name: /是软的吗/ }).map((g) => g.getAttribute('aria-label'))).toEqual(['左硅胶垫 是软的吗？']);
  const side = () => document.querySelector('.as-side')!;
  press('对位：pin 2x12');
  const spot = (n: number, f: string) => fireEvent.click(side().querySelector(`[data-spot$="|${f}"][data-spot^="own-${n}|"]`) ?? side().querySelector(`[data-spot$="|${f}"]`)!);
  spot(2, 's1');
  spot(1, 'h2');
  for (let i = 0; i < 4; i++) press('深 0.5 毫米');
  press(/记成一步/);
  const sent = () => fake.asked.at(-1)?.table.instances.map((i: any) => [i.soft, i.from?.soft]);
  await until(() => expect(sent()).toEqual([[undefined, undefined], [undefined, undefined]]));
  press('是软的');
  await until(() => expect(sent()).toEqual([[true, 'person'], [undefined, undefined]]));
  expect(document.querySelector('.as-parts li .small')!.textContent).toMatch(/^软的 · /);
  expect(JSON.parse(localStorage.getItem('pac.bench')!).parts.map((x: any) => x.soft)).toEqual([true, undefined]);
  press('左硅胶垫');
  press('改回硬的');
  await until(() => expect(sent()).toEqual([[false, 'person'], [undefined, undefined]]));
  // 说过是硬的，不再问；选中了还能改
  expect(screen.queryByRole('group', { name: /是软的吗/ })).toBeNull();
  expect(screen.getByRole('button', { name: '这件是软的' })).toBeTruthy();
}, 30000);

it('连不上就说连不上，不会一直转', async () => {
  down = true;
  await open();
  choose([step('手掌.step')]);
  await until(() => expect(document.querySelector('.as-coming')!.textContent).toContain('手掌.step　用不了：连不上这台电脑上的检查程序'));
}, 20000);

it('没有口令的地方没有放文件的入口', async () => {
  history.replaceState(null, '', '/assemble');
  sessionStorage.clear();
  vi.resetModules();
  const { App: Fresh } = await import('../src/App');
  render(<Fresh />);
  await until(() => expect(list().length).toBe(sample.parts.length));
  expect(document.querySelector('input[type=file]')).toBeNull();
  expect(screen.queryByRole('button', { name: /加零件/ })).toBeNull();
}, 20000);

describe('台面', () => {
  const [palm, pin] = ['手掌 v3', '左 A 销 Φ2×12'].map((n) => sample.parts.find((p) => p.name === n)!.features as any);
  const piece = (id: string, features: any, pose = HERE) => ({ id, features, pose });
  it('新来的在以前、以后的每一张台面上，撤销带不走；手里那步不动', () => {
    const t = tableOf([piece('a', palm), piece('b', pin)]);
    const held = snap(t, 'b', { kind: 'coaxial', mine: 's1', to: { instance: 'a', feature: 'h2' }, flip: false }, false, false);
    const h = arrive(commit(start(t), held), [piece('c', pin)]);
    expect(h.now.held).toEqual(held.held);
    expect(undo(h).now.pieces.map((p) => p.id)).toEqual(['a', 'b', 'c']);
    expect(undo(h).next[0].pieces.map((p) => p.id)).toEqual(['a', 'b', 'c']);
  });
  it('装上了的、正在对的、被对着的都拿不走', () => {
    const t = tableOf([piece('a', palm), piece('b', pin), piece('c', pin)]);
    const held = snap(t, 'b', { kind: 'coaxial', mine: 's1', to: { instance: 'a', feature: 'h2' }, flip: false }, false, false);
    const can = (x: Table) => x.pieces.map((p) => canTake(x, p.id));
    expect(can(held)).toEqual([false, false, true]);
    expect(can(record(held))).toEqual([false, false, true]);
    expect(takeAway(held, 'a')).toBe(held);
  });
  it('后来的排在外面，不压着已经在的，转过的也算', () => {
    const on = [piece('a', palm, spun(moved(HERE, [40, 5, 0]), [0, 0, 0], [0, 1, 0], 1.2)), piece('b', pin, moved(HERE, [-30, 0, 20]))];
    const fresh = spread([{ id: 'c', features: palm }, { id: 'd', features: pin }, { id: 'e', features: palm }], undefined, on);
    const boxes = [...fresh.map(onScreenBox), onScreenBox(on[1])];
    for (const [i, a] of boxes.entries()) for (const b of boxes.slice(i + 1)) {
      expect(Math.abs(a.x - b.x) >= (a.w + b.w) / 2 - 1e-6 || Math.abs(a.y - b.y) >= (a.h + b.h) / 2 - 1e-6).toBe(true);
    }
  });
  it('重名的往后数', () => {
    expect(freshName('销', ['手掌'])).toBe('销');
    expect(freshName('销（第 2 个）', ['销', '销（第 2 个）'])).toBe('销（第 3 个）');
  });
});

it('细长、没有孔的小圆件才猜成买来的；圆盖子、带孔的先当打印的', () => {
  const like = (max: number[], more: object = {}) => guessKind({ features: [{ kind: 'shaft' }], lines: [{ turned_part: true }], box: { min: [0, 0, 0], max }, ...more } as any);
  expect(like([2, 2, 12])).toBe('standard');
  expect(like([14, 14, 5])).toBe('printed');
  expect(like([2, 2, 120])).toBe('printed');
  expect(like([4, 4, 12], { features: [{ kind: 'shaft' }, { kind: 'hole' }] })).toBe('printed');
  expect(like([4, 4, 12], { lines: [{ turned_part: true }, { turned_part: false }] })).toBe('printed');
});

it('重做「拿走」时那个件正选着：页面还在，当没选', async () => {
  await open();
  choose([step('手掌.step'), step('pin 2x12.STP')]);
  await until(() => expect(document.querySelector('.as-tag.hint')).toBeTruthy());
  press('pin 2x12');
  press('拿走：pin 2x12');
  await beat();
  press('撤销');
  await beat();
  press('pin 2x12');
  await beat();
  press('重做');
  await beat();
  expect(list()).toEqual(['手掌']);
  expect(document.querySelector('.as-side')!.textContent).toContain('再放一个零件进来');
}, 30000);

it('去别的页再回来，台上的零件和摆的位置都还在；走开时还在传的，回来也有', async () => {
  await open();
  choose([step('手掌.step')]);
  await until(() => expect(list()).toEqual(['手掌']));
  const before = keptNow('table');
  choose([step('pin 2x12.STP')]);
  act(() => go('/setup'));
  await until(() => expect(document.querySelector('.as-parts')).toBeNull());
  expect(keptNow('table')).toBe(before);
  act(() => go('/assemble'));
  await until(() => expect(list()).toEqual(['手掌', 'pin 2x12']));
});

it('新件放画面上的空处：不压别的，挑离中间近的；放不下就说放不下', () => {
  const area: [number, number, number, number] = [100, 100, 900, 700];
  expect(roomFor([50, 50], area, [])).toEqual([500, 400]);
  const busy: [number, number, number, number] = [300, 200, 700, 600];
  const [x, y] = roomFor([60, 40], area, [busy])!;
  expect(x + 30 < 300 || x - 30 > 700 || y + 20 < 200 || y - 20 > 600).toBe(true);
  expect(x - 30 >= 100 && x + 30 <= 900 && y - 20 >= 100 && y + 20 <= 700).toBe(true);
  expect(roomFor([10, 10], [0, 0, 100, 100], [[0, 0, 57, 100]])).toEqual([78, 50]);
  expect(roomFor([400, 300], area, [busy])).toBeNull();
  expect(roomFor([900, 10], area, [])).toBeNull();
});
