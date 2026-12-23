// 拼装页连着本机检查程序：松手就查、问松紧、写明哪几样是猜的。引擎是假的，见 fake-service.ts。
import fs from 'node:fs';
import path from 'node:path';
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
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
import { takeKey } from '../src/assemble/service';
import sample from '../public/parts/walle_step14.json';
import { whyNot } from '../src/assemble/CheckCard';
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
      return new Response(JSON.stringify(body), { status });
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
const side = () => document.querySelector<HTMLElement>('.as-side')!;
const [PIN, PALM] = ['左 A 销 Φ2×12', '手掌 v3'];
const id = (who: string) => `i${sample.parts.findIndex((p) => p.name === who) + 1}`;
const press = (name: string | RegExp) => fireEvent.click(screen.getByRole('button', { name }));
/** 点开细节，已经开着就不动 */
const more = () => { const b = document.querySelector<HTMLElement>('.gist-toggle[aria-expanded="false"]'); if (b) fireEvent.click(b); };
async function pinIn(keep = true) {
  render(<App />);
  await vi.waitFor(async () => { await beat(); press('用样例零件试试'); }, { timeout: 8000 });
  await vi.waitFor(async () => { await beat(); expect(document.querySelector('.as-tag.hint')).toBeTruthy(); }, { timeout: 8000 });
  press(`对位：${PIN}`);
  fireEvent.click(side().querySelector(`[data-spot="${id(PIN)}|s1"]`)!);
  fireEvent.click(side().querySelector(`[data-spot="${id(PALM)}|h2"]`)!);
  // 刚吸上时停在孔口，往里推一点才算插进去
  for (let i = 0; i < 4; i++) press('深 0.5 毫米');
  if (keep) { press(/记成一步/); more(); }
}
const until = (f: () => void) => vi.waitFor(async () => { await beat(); f(); }, { timeout: 5000 });
const rail = () => document.querySelector('.as-rail li')!;

it('松手就查；还没说松紧的问一句，答了再查，结果上写明哪几样是猜的', async () => {
  await pinIn();
  expect(side().textContent).toMatch(/排着队|正在查/);
  await until(() => expect(screen.getByRole('group', { name: /要哪一种/ })).toBeTruthy());
  // 没答完，绝不写通过
  expect(rail().querySelector('[data-mark="pass"]')).toBeNull();
  expect(fake.asked.at(-1)).toMatchObject({ step: '1', table: { steps: [{ installed: [id(PALM)] }, { part: id(PIN), shaft: 's1', fits: {} }] } });
  press('压紧不动');
  await until(() => expect(fake.asked.at(-1).table.steps[1].fits).toEqual({ [`${id(PALM)}/h2`]: 'tight' }));
  await until(() => expect(side().querySelector('.issue-list')).toBeTruthy());
  expect(screen.queryByRole('group', { name: /要哪一种/ })).toBeNull();
  // 压进去的靠孔固定，不问靠什么
  expect(side().querySelector('.as-held')).toBeNull();
  // 底座、放还是压、从哪边进
  expect(side().querySelector('.as-guess h3')!.textContent).toBe('猜的 3 处，猜对了结果才算数');
  expect(side().querySelector('.as-guess')!.textContent).toMatch(/底座是 手掌 v3猜的.*从上往下猜的.*压紧不动你定的/);
}, 20000);

it('全过了也要看缺不缺：不知道松紧的仍是未查；答上了才写通过', async () => {
  fake.o.all = 'pass';
  await pinIn();
  await until(() => expect(screen.getByRole('group', { name: /要哪一种/ })).toBeTruthy());
  press('不知道');
  await until(() => expect(side().textContent).toContain('不知道要紧还是松，靠它的没查'));
  await until(() => expect(rail().querySelector('[data-mark]')?.getAttribute('data-mark')).toBe('unchecked'));
  press('现在答');
  await until(() => press('能转'));
  await until(() => expect(rail().querySelector('[data-mark]')?.getAttribute('data-mark')).toBe('pass'));
  expect(document.querySelector('.as-state')!.textContent).toBe('拼了 1 步，都能装 · 有猜的');
  expect(side().textContent).toContain('能装 · 有猜的');
  expect(side().textContent).toContain('要求没人确认过');
  expect(document.querySelector('.sr-only[role=status]')!.textContent).toBe('第 1 步查完了，能装，有猜的');
}, 20000);

it('引擎猜得出松紧的不问人，标猜的，能改', async () => {
  fake.o = { suggest: 'slip', all: 'pass' };
  await pinIn(false);
  // 还没记的也一样：结论旁边要写明
  await until(() => expect(side().textContent).toContain('照现在这样放：能装，有猜的'));
  press(/记成一步/);
  more();
  await until(() => expect(fake.asked.at(-1).table.steps[1].from[`fits.${id(PALM)}/h2`]).toBe('guess'));
  await until(() => expect(side().querySelector('.as-guess')!.textContent).toContain('里能转猜的'));
  expect(screen.queryByRole('group', { name: /要哪一种/ })).toBeNull();
  const row = [...side().querySelectorAll('.as-guess li')].find((l) => l.textContent!.includes('能转'))!;
  fireEvent.click(row.querySelector('button')!);
  press('压紧不动');
  await until(() => expect(fake.asked.at(-1).table.steps[1]).toMatchObject({ fits: { [`${id(PALM)}/h2`]: 'tight' }, from: { [`fits.${id(PALM)}/h2`]: 'person' } }));
}, 20000);

it('认不准的孔：先问是不是穿过它，图上圈出来，是的再问松紧；答完才点名交出去', async () => {
  fake.o = { vague: 'must', suggest: 'slip', all: 'pass' };
  await pinIn();
  const asks = () => screen.getByRole('group', { name: /是不是要穿过/ });
  await until(() => expect(asks()).toBeTruthy());
  expect(asks().textContent).toContain('认不准的');
  expect(document.querySelectorAll('.as-ask-one fieldset')).toHaveLength(1);
  await until(() => expect(rail().querySelector('[data-mark]')?.getAttribute('data-mark')).toBe('unchecked'));
  // 不替人猜
  expect(fake.asked.at(-1).table.steps[1].fits).toEqual({});
  const n = fake.asked.length;
  press('是，要穿过');
  expect(screen.getByRole('group', { name: /要哪一种/ })).toBeTruthy();
  await beat(400);
  // 只说了穿过、没说松紧：没有新东西可查
  expect(fake.asked).toHaveLength(n);
  press('压紧不动');
  await until(() => expect(fake.asked.at(-1).table.steps[1]).toMatchObject({ fits: { [`${id(PALM)}/h2`]: 'tight' }, from: { [`fits.${id(PALM)}/h2`]: 'person' } }));
  // 有缺口的孔判不了：未查，写明要人看、别来回改
  await until(() => expect(side().textContent).toMatch(/检查程序没法按整圆判 .*怎么改都还是没查/));
  expect(rail().querySelector('[data-mark]')?.getAttribute('data-mark')).toBe('unchecked');
  expect(screen.queryByRole('group', { name: /是不是要穿过|要哪一种/ })).toBeNull();
}, 20000);
it('认不准的孔说不穿过、不知道：都还是未查，能改口', async () => {
  fake.o = { vague: 'extra', all: 'pass' };
  await pinIn();
  await until(() => press('不穿过'));
  await until(() => expect(side().textContent).toMatch(/你说不穿过 .*这一步还是没查/));
  await until(() => expect(side().querySelector('.issue-list')).toBeTruthy());
  // 别的都过了也不写通过
  expect(rail().querySelector('[data-mark]')?.getAttribute('data-mark')).toBe('unchecked');
  press('改');
  press('不知道');
  expect(side().textContent).toContain('不知道是不是穿过它，靠它的没查');
  press('现在答');
  expect(screen.getByRole('group', { name: /是不是要穿过/ })).toBeTruthy();
}, 20000);

it('查得久能停：停了写未查，再查一次才接着查', async () => {
  fake.o = { slow: 1500, suggest: null, all: 'pass' };
  await pinIn();
  await until(() => expect(fake.asked).toHaveLength(1));
  press('不查了');
  expect(side().textContent).toContain('你叫停了，这一步没查');
  expect(rail().querySelector('[data-mark]')?.getAttribute('data-mark')).toBe('unchecked');
  await until(() => expect(fake.cancelled).toHaveLength(1));
  const n = fake.asked.length;
  await beat(600);
  expect(fake.asked).toHaveLength(n);
  fake.o.slow = 0;
  press('再查一次');
  await until(() => expect(fake.asked.length).toBe(n + 1));
  await until(() => expect(side().querySelector('.issue-list, .as-ask-one')).toBeTruthy());
}, 20000);

it('查的时候接着改：旧的叫停，撤销回到查过的样子马上有结果', async () => {
  fake.o = { slow: 700, suggest: null, all: 'pass' };
  await pinIn(false);
  await until(() => expect(side().textContent).toContain('照现在这样放：正在查'));
  press('深 0.5 毫米');
  await until(() => expect(fake.cancelled).toEqual(['j1']));
  press(/记成一步/);
  more();
  await until(() => expect(side().textContent).toContain('要哪一种'));
  // 问题先出来，结果要等查完
  await until(() => expect(side().querySelector('.issue-list')).toBeTruthy());
  const n = fake.asked.length;
  // 记成一步没有换样子，不再查一遍
  expect(n).toBe(2);
  press('改成反方向');
  await until(() => expect(fake.asked).toHaveLength(3));
  press('撤销');
  await beat(400);
  expect(side().textContent).toContain('要哪一种');
  expect(fake.asked).toHaveLength(3);
}, 20000);

it('还停在孔口：直接说还没插进去，不交；记下来也是未查', async () => {
  await pinIn(false);
  for (let i = 0; i < 4; i++) press('浅 0.5 毫米');
  await beat(400);
  const n = fake.asked.length;
  await until(() => expect(side().textContent).toContain('照现在这样放：没查。还没插进孔里，往里推一点再查'));
  press(/记成一步/);
  more();
  await until(() => expect(side().textContent).toContain('还没插进孔里'));
  expect(rail().querySelector('[data-mark]')?.getAttribute('data-mark')).toBe('unchecked');
  expect(side().querySelector('.as-guess')!.textContent).toContain('压进去、拧进去');
  expect(fake.asked).toHaveLength(n);
}, 20000);

it('不等碰撞查完就先问松紧', async () => {
  fake.o = { slow: 60000 };
  await pinIn();
  await until(() => expect(screen.getByRole('group', { name: /要哪一种/ })).toBeTruthy());
  expect(side().textContent).toContain(`正在查 ${PIN}`);
}, 20000);

it('猜的方向走不通：给一个「改成从这边进」，点了算人选的', async () => {
  fake.o = { suggest: 'slip', other: [0, 0, 1] };
  await pinIn();
  await until(() => press('改成从这边进'));
  await until(() => expect(fake.asked.at(-1).table.steps[1]).toMatchObject({ way: { dir: [0, 0, 1] }, from: { way: 'person' } }));
  await until(() => expect(side().querySelector('.issue-list')).toBeTruthy());
  expect(screen.queryByRole('button', { name: '改成从这边进' })).toBeNull();
}, 20000);

it('连不上了：写未查，拼的都还在；再查一次接得上', async () => {
  down = true;
  await pinIn();
  await until(() => expect(side().textContent).toMatch(/没查.*连不上这台电脑上的检查程序了。拼好的都还在/));
  expect(document.querySelector('.as-state')!.textContent).toBe('拼了 1 步，都没查');
  down = false;
  press('再查一次');
  await until(() => expect(side().textContent).toContain('要哪一种'));
}, 20000);

it('没有报告的都写得出为什么，不会只有「未查」两个字', () => {
  const got = (missing: string[]) => ({ at: 'done' as const, got: { schema: 'pac.check/1' as const, key: 'k', step: '2', report: null, holes: [], guessed: [], missing: missing.map((step) => ({ step, need: 'fit', text: '缺' })) } });
  expect(whyNot('on', got([]))).toContain('没给出结果');
  expect(whyNot('on', got(['1']))).toContain('前面的步还缺东西');
  // 自己缺的，下面会问
  expect(whyNot('on', got(['2']))).toBeNull();
});
