// 自己的零件动起来：放进来、点孔设关节、排动作、松手就查。引擎是假的，见 fake-service.ts。
import fs from 'node:fs';
import path from 'node:path';
import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react';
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
import { arm } from './arm-parts';
import { FakeService } from './fake-service';

const item = (id: string, status: string, details = {}) => ({ id: `motion.${id}`, title: id, status, status_zh: status, category_zh: null, summary: `${id} 的话`, details });
const report = (items: unknown[], complete = true) => ({ schema: 'pac.motion-report/1', name: '动作 1', seconds: 2, complete, items });
const clash = (asked: any) => { const id = (n: string) => asked.table.instances.find((x: any) => x.label === n).id; return report([item('clear', 'fail', { hits: [{ row: 1, seconds: 1.2, angles: { j1: 18 }, parts: [id('nail'), id('arm')], point: [0, 0, 0], clear: { seconds: 1.1, angles: { j1: 16.5 } } }] })]); };

let fake: FakeService;
beforeAll(() => {
  window.matchMedia = ((media: string) => ({ media, matches: media.includes('reduced-motion') || media.includes('min'), addEventListener() {}, removeEventListener() {} })) as any;
  Element.prototype.getBoundingClientRect = () => ({ left: 0, top: 0, right: 1440, bottom: 900, width: 1440, height: 900 }) as DOMRect;
  globalThis.fetch = (async (url: string, init: any = {}) => {
    if (url.startsWith('/api/')) {
      const { status, body } = fake.handle(init.method ?? 'GET', url, init.headers?.['X-Pac-Key'] ?? null, init.body ?? '');
      return body instanceof Uint8Array ? new Response(body as any, { status }) : new Response(JSON.stringify(body), { status });
    }
    const f = path.join(import.meta.dirname, '../public', url);
    return fs.existsSync(f) ? new Response(fs.readFileSync(f), { headers: { 'content-type': 'application/json' } }) : new Response('', { status: 404 });
  }) as any;
});
beforeEach(() => {
  // 形状是借来的，只为画得出来；位置和孔照 arm-parts
  const mesh = new Uint8Array(fs.readFileSync(path.join(import.meta.dirname, '../public/meshes', sample.parts[0].mesh)));
  fake = new FakeService({ files: Object.fromEntries(arm().map((p, i) => [`${p.id}.step`, { sha256: `a${i}`, features: { ...p.features, sha256: `a${i}` }, mesh }])) });
  Object.assign(window, { innerWidth: 1440 });
  history.replaceState(null, '', '/move#key=k');
  takeKey();
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); });
const beat = (ms = 60) => act(() => new Promise<void>((r) => setTimeout(r, ms)));
const until = (f: () => void) => vi.waitFor(async () => { await beat(); f(); }, { timeout: 8000 });
const press = (name: string | RegExp) => fireEvent.click(screen.getByRole('button', { name }));
const type = (label: string, v: string) => { const box = screen.getByLabelText(label); fireEvent.change(box, { target: { value: v } }); fireEvent.blur(box); };
const head = () => document.querySelector('.mv-head h1')!.textContent!;
const card = () => document.querySelector('.mv-told')!.textContent!;

const open = async (names = ['foot', 'nail', 'arm', 'cover', 'screw', 'pad', 'fore']) => {
  render(<App />);
  await until(() => expect(document.querySelector('input[type=file]')).toBeTruthy());
  fireEvent.change(document.querySelector('input[type=file]')!, { target: { files: names.map((n) => new File([new Uint8Array(9)], `${n}.step`)) } });
  await until(() => expect(document.querySelector('.mv-pick')).toBeTruthy());
};
/** 点臂上的转轴孔，起名，填限位 */
const shoulder = async () => {
  press('arm');
  fireEvent.click(within(document.querySelector<HTMLElement>('.mv-spots')!).getAllByRole('button')[0]);
  type('关节的名字', '肩');
  type('最小几度', '-90');
  type('最大几度', '90');
};
const turnTo = (name: string, v: number) => fireEvent.change(screen.getByLabelText(name), { target: { value: String(v) } });
const row = (v: number) => { turnTo('肩', v); press('＋ 记下现在的样子'); };

describe('设关节', () => {
  it('放进来照文件里的位置摆；点臂上的孔，猜出跟着转的，写明是猜的', async () => {
    await open();
    expect(head()).toBe('还没告诉它哪里会转。点会转的那个件上的孔或轴');
    await shoulder();
    expect(document.querySelector('.mv-setup')!.textContent).toMatch(/5 个件　猜/);
    expect(head()).toBe('拖一下，看跟着转的件对不对');
    press('设好了');
    expect(card()).toContain('还没排动作');
    expect(fake.moved).toHaveLength(0);
  });
  it('限位没设的写「没设」；拖到一处点「到这为止」就填上', async () => {
    await open();
    press('arm');
    fireEvent.click(document.querySelector('.mv-spots button')!);
    expect(screen.getByLabelText('最大几度').getAttribute('placeholder')).toBe('没设');
    turnTo('关节 1转到几度', 40);
    press('最大到这为止：40°');
    expect((screen.getByLabelText('最大几度') as HTMLInputElement).value).toBe('40');
  });
  it('自己点：清单里去掉一个，「猜」没了；转轴那个去不掉，说为什么', async () => {
    await open();
    await shoulder();
    press('不对，我来点');
    fireEvent.click(screen.getByRole('checkbox', { name: 'pad' }));
    expect(document.querySelector('.mv-setup')!.textContent).toMatch(/4 个件/);
    expect(document.querySelector('.mv-setup')!.textContent).not.toContain('猜');
    fireEvent.click(screen.getByRole('checkbox', { name: 'arm' }));
    expect(head()).toBe('转轴就在这个件上，它一定跟着转');
  });
  it('有件不知道跟谁走：没说以前不查，说了才查', async () => {
    fake.o.move = () => report([item('clear', 'pass')]);
    await open(['foot', 'nail', 'arm', 'bead']);
    await shoulder();
    press('设好了');
    row(30);
    await beat(700);
    expect(card()).toContain('bead不知道跟谁走'.replace('bead', 'bead '));
    expect(fake.moved).toHaveLength(0);
    press('去说');
    press('bead 不动');
    press('设好了');
    await until(() => expect(fake.moved).toHaveLength(1));
    expect(fake.moved[0].table.fixed).toEqual([fake.moved[0].table.instances.find((x: any) => x.label === 'bead').id]);
  });
  it('只留点的那个：写明连着它一起动的不会跟着转', async () => {
    await open();
    await shoulder();
    expect(document.querySelector('.mv-only')).toBeNull();
    press('不对，我来点');
    expect(head()).toBe('点一个件，加进来或者拿出去');
    press('只留我点的那个');
    expect(document.querySelector('.mv-only')!.textContent).toBe('连着它一起动的别的件，这一版不会跟着转，查的只算这 1 个');
  });
  it('撤销回到没设以前，重做又有', async () => {
    await open();
    press('arm');
    fireEvent.click(document.querySelector('.mv-spots button')!);
    press('撤销');
    expect(head()).toContain('还没告诉它哪里会转');
    fireEvent.keyDown(document.body, { key: 'z', metaKey: true, shiftKey: true });
    expect(screen.getByLabelText('关节 1')).toBeTruthy();
  });
});

describe('松手就查', () => {
  const ready = async () => {
    await open();
    await shoulder();
    press('设好了');
    row(30);
  };
  it('记一行就交；会碰的先说会碰，改了一行旧结果当场不算，改回去马上又有', async () => {
    fake.o.move = clash;
    await ready();
    expect(head()).toBe('正在查…');
    await until(() => expect(head()).toBe('会碰：arm 碰 nail'));
    expect(fake.moved[0]).toMatchObject({ motion: { rows: [{ to: { j1: 30 }, seconds: 2 }] }, table: { joints: [{ id: 'j1', label: '肩', limits: [-90, 90] }] } });
    type('第 1 行用几秒', '3');
    expect(head()).toBe('正在查…');
    expect(document.querySelector('.mv-time .clear')).toBeNull();
    press('撤销');
    expect(head()).toBe('会碰：arm 碰 nail');
  });
  it('没查完的能再查一次', async () => {
    let n = 0;
    fake.o.move = () => report([item('clear', 'unchecked', { unknowns: ['时间到了'] })], n++ > 0);
    await ready();
    await until(() => expect(card()).toContain('没查完'));
    press('再查一次');
    await until(() => expect(fake.moved).toHaveLength(2));
  });
  it('点着的那一行被撤销掉了，就不再说换掉它', async () => {
    fake.o.move = clash;
    await ready();
    row(50);
    fireEvent.keyDown(screen.getByRole('button', { name: '第 2 行，按上下键挪' }), { key: 'ArrowUp' });
    press('肩 30°');
    press('撤销');
    press('撤销');
    turnTo('肩', 70);
    expect(document.querySelectorAll('.mv-table tbody tr')).toHaveLength(2);
    expect(document.body.textContent).not.toContain('换掉第');
  });
  it('点过一行又拖了，能换掉那一行；行能挪', async () => {
    fake.o.move = clash;
    await ready();
    row(60);
    fireEvent.click(screen.getByRole('button', { name: '第 2 行，按上下键挪' }));
    fireEvent.keyDown(screen.getByRole('button', { name: '第 2 行，按上下键挪' }), { key: 'ArrowUp' });
    const names = () => [...document.querySelectorAll('.mv-table tbody tr td:nth-child(2)')].map((td) => td.textContent);
    expect(names()).toEqual(['画的样子', '肩 60°', '肩 30°']);
    fireEvent.click(screen.getByRole('button', { name: '肩 30°' }));
    turnTo('肩', -20);
    press('换掉第 2 行');
    expect(names()).toEqual(['画的样子', '肩 60°', '肩 −20°']);
  });
  it('切到拼装页再回来，关节和动作都在', async () => {
    fake.o.move = clash;
    await ready();
    press('拼装');
    await until(() => expect(document.querySelectorAll('.as-parts li')).toHaveLength(7));
    press('动起来');
    await until(() => expect(document.querySelector('.mv-table')).toBeTruthy());
    expect(screen.getByRole('button', { name: '肩 30°' })).toBeTruthy();
  });
});
