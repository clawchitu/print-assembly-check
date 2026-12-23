// 自己的零件动起来：放进来、点孔设关节、排动作、松手就查。引擎是假的，见 fake-service.ts。
import samples from '../public/reports/samples.json';
import { createHash } from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { act, cleanup, fireEvent, render, renderHook, screen, within } from '@testing-library/react';
import { usable } from '../src/assemble/valid';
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
import { clearBench, forgetSaved } from '../src/assemble/saved';
import { usePointing } from '../src/assemble/notDrawn';
import { takeKey } from '../src/assemble/service';
import { unzip } from '../src/assemble/unzip';
import { forget, keepAll, keptNow } from '../src/ui/useKept';
import sample from '../public/parts/walle_step14.json';
import { arm } from './arm-parts';
import { FakeService } from './fake-service';
import { zip } from './zip';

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
afterEach(() => {
  // 页面自己存的，下次一定打得开
  const kept = localStorage.getItem('pac.bench');
  cleanup();
  vi.restoreAllMocks();
  if (kept?.startsWith('{"schema"')) expect(usable(JSON.parse(kept))).toBe(true);
});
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
    expect(document.querySelector('.mv-setup')!.textContent).toMatch(/4 个件　猜/);
    fireEvent.click(screen.getByRole('checkbox', { name: 'arm' }));
    expect(head()).toBe('转轴就在这个件上，它一定跟着转');
    press('点好了');
    expect(document.querySelector('.mv-setup')!.textContent).not.toContain('猜');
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
  it('跟着转的件是猜的：全过也不给绿；去看，点「对，就这些」再查过才给', async () => {
    fake.o.move = () => report([item('clear', 'pass')]);
    await open(['foot', 'nail', 'arm']);
    await shoulder();
    press('设好了');
    row(30);
    await until(() => expect(card()).toContain('整段不碰，但跟着转的件是猜的，请看一眼对不对'));
    expect(card()).toContain('没查完');
    press('去看');
    press('对，就这些');
    expect(document.querySelector('.mv-setup')!.textContent).not.toContain('猜');
    press('设好了');
    await until(() => expect(card()).toContain('全程不碰'));
  });
  it('只留点的那个：放回去的一个个问，没说完不查；它自己有转轴就去设一个', async () => {
    await open();
    await shoulder();
    press('不对，我来点');
    expect(head()).toBe('点一个件，加进来或者拿出去');
    press('只留我点的那个');
    expect(document.querySelector('.mv-lost')!.textContent).toContain('这 4 个不知道跟谁走');
    press('fore 自己有转轴');
    expect(document.querySelector('.mv-pick .on')!.textContent).toContain('fore');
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
  it('从文件读动作，能撤销；写错了说第几行，原来的不动；存成文件再读一样', async () => {
    fake.o.move = clash;
    await ready();
    const give = (name: string, text: string) => fireEvent.change(screen.getByLabelText('选动作文件'), { target: { files: [new File([text], name)] } });
    give('坏的.csv', '时间, 肩\n0, 0\n1, 二');
    await until(() => expect(screen.getByRole('alert').textContent).toContain('坏的.csv 读不了：第 3 行，有一格不是数'));
    expect(screen.getByPlaceholderText('肩 30°')).toBeTruthy();
    give('挥手.csv', '时间, 肩\n0, 0\n1, 20\n3, -40');
    await until(() => expect(screen.getByRole('button', { name: '肩 −40°' })).toBeTruthy());
    expect(document.querySelector('.mv-table h2')!.textContent).toBe('挥手');
    expect(screen.queryByRole('alert')).toBeNull();
    let saved: Blob | null = null;
    Object.assign(URL, { createObjectURL: (b: Blob) => { saved = b; return 'blob:x'; }, revokeObjectURL() {} });
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (this: HTMLAnchorElement) { expect(this.download).toBe('挥手.json'); });
    press('文件');
    fireEvent.click(screen.getByRole('menuitemradio', { name: '存成动作文件' }));
    expect(JSON.parse(await saved!.text())).toEqual({ schema: 'pac.motion/1', name: '挥手', start: { j1: 0 }, rows: [{ to: { j1: 20 }, seconds: 1 }, { to: { j1: -40 }, seconds: 2 }] });
    press('撤销');
    expect(screen.getByRole('button', { name: '肩 30°' })).toBeTruthy();
  });
  it('写成字来改：错了说第几行，换不上；换上能撤销；算了就不变', async () => {
    fake.o.move = () => report([item('clear', 'pass')]);
    await ready();
    press('写成字');
    const box = () => screen.getByLabelText('动作，一行一个') as HTMLTextAreaElement;
    const say = (value: string) => fireEvent.change(box(), { target: { value } });
    const use = () => screen.getByRole('button', { name: '换上' }) as HTMLButtonElement;
    expect(box().value).toBe('肩 到 30 用 2 秒');
    expect(use().disabled).toBe(true);
    say('肩 到 30\n脖子 到 3');
    expect(screen.getByRole('alert').textContent).toBe('第 2 行，没有叫「脖子」的关节。有：肩');
    expect(use().disabled).toBe(true);
    say('肩 到 30 用 700 秒');
    expect(screen.getByRole('alert').textContent).toContain('一段最多 600 秒');
    press('算了');
    expect(screen.getByPlaceholderText('肩 30°')).toBeTruthy();
    press('写成字');
    say('重复 2 次\n 肩 到 10\n 肩 到 -10 用 1 秒');
    press('换上');
    await until(() => expect(fake.moved.at(-1).motion.rows).toEqual([{ to: { j1: 10 }, seconds: 2 }, { to: { j1: -10 }, seconds: 1 }, { to: { j1: 10 }, seconds: 2 }, { to: { j1: -10 }, seconds: 1 }]));
    press('撤销');
    expect(screen.getByRole('button', { name: '肩 30°' })).toBeTruthy();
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

describe('重量和电压', () => {
  it('没填说补什么，点去补就到；人说过的才交，改了旧结果就不算', async () => {
    const pull = { volts: null, load_g: null, why: ['没写哪边朝上（up）'], missing: [{ what: '重量' }], joint: 'j1' };
    fake.o.move = () => report([item('clear', 'pass'), item('gap', 'pass'), { ...item('torque.j1', 'unchecked', pull) }, item('wire', 'unchecked')]);
    await open();
    await shoulder();
    press('对，就这些');
    press('没有舵机');
    fireEvent.click(await screen.findByRole('menuitemradio', { name: /SC09/ }));
    press('设好了');
    row(30);
    await until(() => expect(card()).toContain('补上哪面朝下、电压、重量、手上拿多重，再查'));
    expect(card()).toContain('线没查：还没填');
    expect(fake.moved.at(-1).table).not.toHaveProperty('up');
    press('去补');
    // 都没说：没有一个是选着的
    expect(document.querySelectorAll('.mv-setup [aria-pressed=true], .mv-ground [aria-pressed=true]')).toHaveLength(0);
    press('第 1 面朝下');
    press('6 V');
    press('空手');
    press(/打印件一起选料/);
    fireEvent.click(screen.getByRole('menuitemradio', { name: 'PETG' }));
    type('screw一个几克', '0.4');
    const sent = fake.moved.length;
    press('好了');
    expect(head()).toBe('正在查…');
    await until(() => expect(fake.moved.length).toBe(sent + 1));
    const { table, motion } = fake.moved.at(-1);
    expect([table.up, table.volts, motion.load]).toEqual([[0, 0, 1], 6, { grams: 0 }]);
    const mine = Object.fromEntries(table.instances.map((x: any) => [x.label, x]));
    expect([mine.arm.density_gcm3.value, mine.screw.mass_g.value, mine.foot.density_gcm3]).toEqual([1.25, 0.4, undefined]);
    // 撤销一样，还留在这一页
    press('重量、电压、线 ›');
    press('撤销');
    expect((screen.getByLabelText('screw一个几克') as HTMLInputElement).value).toBe('');
    // 拿着东西：没点拿在哪以前，圈收起来，等人点
    type('手上拿几克', '100');
    expect(head()).toBe('点一下手上的东西在哪');
    expect(document.querySelector('.mv-ground')).toBeNull();
    // 不用鼠标也选得了
    fireEvent.click(within(document.querySelector<HTMLElement>('.mv-pick')!).getByRole('button', { name: 'fore' }));
    expect(document.querySelector('.mv-setup')!.textContent).toContain('拿在fore');
    press('好了');
    await until(() => expect(fake.moved.at(-1).motion.load).toMatchObject({ grams: { value: 100 }, at: [67.5, 0, 7.5] }));
  });
});

describe('自己填一根线', () => {
  const host = () => document.querySelector('.viewer-host')!;
  const tap = (x: number, y: number) => act(() => {
    for (const type of ['pointerdown', 'pointerup']) host().dispatchEvent(new MouseEvent(type, { bubbles: true, clientX: x, clientY: y }));
  });
  const spots = () => [...document.querySelectorAll('.mv-points li')].map((x) => x.textContent!.slice(1));
  it('点两头、填线长才交；加点、去点能撤销；名字用起点那个件；改了再查一次；刷新还在', async () => {
    fake.o.move = () => report([item('clear', 'pass')]);
    await open();
    await shoulder();
    press('设好了');
    row(30);
    await until(() => expect(fake.moved.length).toBe(1));
    expect(fake.moved[0].table).not.toHaveProperty('wires');
    press('重量、电压、线 ›');
    expect(document.querySelector('.mv-setup')!.textContent).toContain('没填');
    expect(document.querySelector('.mv-setup')!.textContent).toContain('网页上只能查出线不够长');
    press('加一根线');
    expect(head()).toBe('顺着走线，一个一个点线被固定住的地方');
    await until(() => expect(host()).toBeTruthy());
    // 从中间往两边找，点得到件为止
    const hit: [number, number][] = [];
    for (let k = 0; k < 400 && hit.length < 2; k++) {
      const [x, y] = [300 + (k % 25) * 28, 100 + Math.floor(k / 25) * 40];
      const n = spots().length;
      tap(x, y);
      if (spots().length > n && (!hit.length || Math.abs(hit[0][0] - x) > 60)) hit.push([x, y]);
      else if (spots().length > n) press('去掉最后一个');
    }
    expect(spots()).toHaveLength(2);
    expect(head()).toBe('点完了就填线长');
    const [from] = spots();
    press('撤销');
    expect(spots()).toHaveLength(1);
    press('重做');
    expect(spots()).toHaveLength(2);
    press('好了');
    expect(document.querySelector('.mv-wires')!.textContent).toContain('没填线长');
    press(`${from}的线`);
    type('线长几毫米', '180');
    expect(head()).toBe('点完了就填线长');
    press('好了');
    expect(document.querySelector('.mv-wires')!.textContent).toBe(`${from}的线180 毫米`);
    press('好了');
    await until(() => expect(fake.moved.length).toBe(2));
    const [wire] = fake.moved[1].table.wires;
    expect(wire).toMatchObject({ id: 'own-1', label: `${from}的线`, length: { value: 180, source: 'measured' }, points: [{ at: [expect.any(Number), expect.any(Number), expect.any(Number)] }, {}] });
    expect(wire).not.toHaveProperty('mass_g');
    await beat(400);
    cleanup();
    forget();
    render(<App />);
    await until(() => expect(fake.moved.length).toBe(3));
    expect(fake.moved[2].table.wires).toEqual([wire]);
    press('重量、电压、线 ›');
    press(`${from}的线`);
    press('不要这根线');
    press('好了');
    await until(() => expect(fake.moved.at(-1).table).not.toHaveProperty('wires'));
  }, 30000);
  /** 引擎对交上去的线都说够长：两个点重合、隔得近的，真引擎就是这么回的 */
  const reaches = (a: any) => { const wires = a.table.wires ?? []; return report([item('clear', 'pass'), ...wires.map((w: any) => ({ ...item(`wire.${w.id}`, 'pass', { wire: w.id, length: w.length, needs: 0, why: [] }), title: `${w.label}：照写的走法拉直够不够长` })), ...(wires.length ? [item('wire.pinch', 'unchecked')] : [])]); };
  const first = (): [number, number] => {
    for (let k = 0; k < 400; k++) {
      const [x, y] = [300 + (k % 25) * 28, 100 + Math.floor(k / 25) * 40];
      tap(x, y);
      if (spots().length) return [x, y];
    }
    throw new Error('点不到件');
  };
  const begin = async () => {
    fake.o.move = reaches;
    await open();
    await shoulder();
    press('对，就这些');
    press('设好了');
    row(30);
    await until(() => expect(head()).toBe('全程不碰'));
    press('重量、电压、线 ›');
    press('加一根线');
    await until(() => expect(host()).toBeTruthy());
  };
  it('同一处点了两下：不能说线够长', async () => {
    await begin();
    const [x, y] = first();
    tap(x, y);
    // 双击只算一个点，还差另一头
    expect(spots()).toHaveLength(1);
    type('线长几毫米', '180');
    press('好了');
    press('好了');
    await beat(1500);
    expect(card()).not.toContain('线够长');
    expect(head()).not.toBe('全程不碰');
  }, 30000);
  it('一根填全、一根没填线长：没填的那根要说没查，不能整段算过', async () => {
    await begin();
    const [x, y] = first();
    tap(x, y);
    type('线长几毫米', '180');
    press('好了');
    press('加一根线');
    tap(x, y);
    press('好了');
    expect(document.querySelector('.mv-wires')!.textContent).toContain('还没点到另一头');
    press('好了');
    await until(() => expect(card()).toContain('没查：还没点到另一头'));
    await beat(300);
    expect(head()).toBe('没查完');
    expect(card()).toContain('补上没填全的线，再查');
  }, 30000);
});

describe('刷新不丢', () => {
  /** 关了这一页再打开：内存里的都没了 */
  const reload = async () => {
    await beat(400);
    cleanup();
    forget();
    render(<App />);
  };
  it('零件、关节和动作都回来，不用再传；拼装页也是', async () => {
    fake.o.move = clash;
    await open();
    await shoulder();
    press('设好了');
    row(30);
    const sent = fake.sent;
    await reload();
    await until(() => expect(document.querySelector('.mv-table')).toBeTruthy());
    expect(screen.getByRole('button', { name: '肩 30°' })).toBeTruthy();
    await until(() => expect(head()).toBe('会碰：arm 碰 nail'));
    expect(fake.sent).toBe(sent);
    expect(fake.moved.at(-1).table.instances.map((x: any) => x.label)).toEqual(['foot', 'nail', 'arm', 'cover', 'screw', 'pad', 'fore']);
    press('拼装');
    await until(() => expect(document.querySelectorAll('.as-parts li')).toHaveLength(7));
  });
  it('有零件找不到了：说清楚，一个都不摆；重新开始就回到放零件', async () => {
    await open(['foot', 'arm']);
    const files = fake.o.files!;
    fake.o.files = { 'foot.step': files['foot.step'] };
    await reload();
    await until(() => expect(document.body.textContent).toContain('上次的台面取不回来'));
    expect(document.body.textContent).toContain('检查程序那边找不到 arm 了，要重新放进来');
    // 没重新开始以前还留着：文件回来了就能取
    fake.o.files = files;
    press('再试一次');
    await until(() => expect(document.querySelectorAll('.mv-pick li')).toHaveLength(2));
    fake.o.files = {};
    await reload();
    await until(() => press('重新开始'));
    expect(document.querySelector('input[type=file]')).toBeTruthy();
    await reload();
    await until(() => expect(document.querySelector('input[type=file]')).toBeTruthy());
  });
  it('清空台面：先问一句，清了刷新也不回来', async () => {
    await open(['foot', 'arm']);
    press('清空台面');
    press('算了');
    expect(document.querySelectorAll('.mv-pick li')).toHaveLength(2);
    press('清空台面');
    press('清空');
    expect(document.querySelector('.as-drop')).toBeTruthy();
    await reload();
    await until(() => expect(document.querySelector('.as-drop')).toBeTruthy());
  });
});

describe('还在读的时候', () => {
  const more = (...names: string[]) => fireEvent.change(document.querySelector('input[type=file]')!, { target: { files: names.map((n) => new File([new Uint8Array(9)], `${n}.step`)) } });
  it('清空了，还在传的不会又冒出来', async () => {
    await open(['foot']);
    fake.o.reading = ['arm.step'];
    more('arm');
    await until(() => expect(document.body.textContent).toContain('arm.step'));
    press('清空台面');
    press('清空');
    fake.o.reading = [];
    await beat(1200);
    expect(document.querySelector('.as-drop')).toBeTruthy();
    expect(document.body.textContent).not.toContain('arm');
  });
  it('读好了还没轮到上台就刷新，也不丢', async () => {
    await open(['foot']);
    press('回去');
    keepAll({ parts: [...keptNow<any[]>('parts')!, { ...keptNow<any[]>('parts')![0], id: 'own-99', name: '后来的' }] });
    await beat(400);
    cleanup();
    forget();
    history.replaceState(null, '', '/move');
    render(<App />);
    await until(() => expect([...document.querySelectorAll('.mv-pick .as-name')].map((x) => x.textContent)).toEqual(['foot', '后来的']));
  });
});

describe('打开装配包', () => {
  const pack = (label: string, names: string[]) => new File([JSON.stringify({
    schema: 'pac.assembly/2', name: label,
    parts: Object.fromEntries(names.map((n) => [n, { file: `${n}.step`, sha256: createHash('sha256').update(`文件 ${n}`).digest('hex'), label: `${n} 件`, kind: 'printed', ...(n === 'nail' && { model: 'schematic' }) }])),
    ...(names.includes('arm') && { joints: [{ id: 'shoulder', label: '肩', axis: { point: [0, 0, 0], dir: [0, 0, 1] }, base: 'foot', moves: ['arm'], drawn: 10, limits: [-90, 90] }], poses: { 举: { shoulder: 60 } } }),
  })], 'assembly.json');
  const steps = (names: string[]) => names.map((n) => new File([`文件 ${n}`], `${n}.step`));
  const drop = (...files: File[]) => fireEvent.change(document.querySelector('input[type=file]')!, { target: { files } });
  it.each([['动作没写名字', { rows: [{ to: { shoulder: 30 }, seconds: 2 }] }], ['用几秒填得很小', null]])('%s，刷新还在', async (_, move) => {
    fake.o.move = () => report([item('clear', 'pass')]);
    render(<App />);
    await until(() => expect(document.querySelector('input[type=file]')).toBeTruthy());
    drop(pack('小臂', ['foot', 'nail', 'arm']), ...(move ? [new File([JSON.stringify({ schema: 'pac.motion/1', ...move })], 'move.json')] : []), ...steps(['foot', 'nail', 'arm']));
    await until(() => expect(screen.getByLabelText('肩')).toBeTruthy());
    if (!move) {
      row(30);
      await until(() => expect(screen.getByLabelText('第 1 行用几秒')).toBeTruthy());
      type('第 1 行用几秒', '0.0005');
    }
    await until(() => expect(fake.moved.length).toBeGreaterThan(0));
    await beat(400);
    cleanup();
    forget();
    render(<App />);
    await until(() => expect(document.querySelector('.mv-head')?.textContent).toContain('小臂'));
    expect(screen.getByLabelText('第 1 行用几秒')).toHaveProperty('value', '2');
  }, 20000);
  it('早先存的（四连杆只留点的那个）：没说过的补问，本来在问的也还在问', async () => {
    await open();
    await shoulder();
    press('设好了');
    await beat(400);
    cleanup();
    forget();
    const was = JSON.parse(localStorage.getItem('pac.bench')!);
    const [a, b] = was.pieces.map((p: any) => p.id).filter((id: string) => id !== was.own.joints[0].on.instance);
    Object.assign(was.own, { joints: [{ ...was.own.joints[0], only: true }], fixed: [], told: [a], lost: [a] });
    localStorage.setItem('pac.bench', JSON.stringify(was));
    render(<App />);
    await until(() => expect(document.querySelector('.mv-table')).toBeTruthy());
    const { lost, joints } = keptNow<any>('own')!.now;
    expect(lost).toEqual(expect.arrayContaining([a, b]));
    expect(joints[0]).not.toHaveProperty('only');
  });
  it('存着、可是读不懂的台面，说取不回来，不当没存过', async () => {
    localStorage.setItem('pac.bench', '{"schema":"pac.bench/9"}');
    render(<App />);
    await until(() => expect(document.body.textContent).toContain('上次的台面取不回来'));
    expect(localStorage.getItem('pac.bench')).toBe('{"schema":"pac.bench/9"}');
    press('重新开始');
    await until(() => expect(document.querySelector('.as-drop')).toBeTruthy());
  });
  it('名字、关节、限位都照包里的来；台上有东西先问换不换；刷新还在', async () => {
    fake.o.move = () => report([item('clear', 'pass')]);
    render(<App />);
    await until(() => expect(document.querySelector('input[type=file]')).toBeTruthy());
    drop(pack('小臂', ['foot', 'nail', 'arm']), ...steps(['foot', 'nail', 'arm']));
    await until(() => expect(screen.getByLabelText('肩')).toBeTruthy());
    expect(document.querySelector('.mv-head')!.textContent).toContain('小臂');
    expect((screen.getByLabelText('肩') as HTMLInputElement).value).toBe('10');
    row(30);
    await until(() => expect(fake.moved).toHaveLength(1));
    expect(fake.moved[0].table).toMatchObject({ instances: [{ id: 'foot', label: 'foot 件' }, { id: 'nail', model: 'schematic' }, { id: 'arm' }], joints: [{ id: 'shoulder', drawn: 10, limits: [-90, 90] }], poses: { 举: { shoulder: 60 } } });
    await beat(400);
    cleanup();
    forget();
    render(<App />);
    await until(() => expect(screen.getByRole('button', { name: '肩 30°' })).toBeTruthy());
    expect(document.querySelector('.mv-head')!.textContent).toContain('小臂');
  });
  it('没用上的零件文件列出来，不说成用不了；点「知道了」收掉', async () => {
    render(<App />);
    await until(() => expect(document.querySelector('input[type=file]')).toBeTruthy());
    drop(pack('小臂', ['foot', 'arm']), ...steps(['foot', 'arm', 'pad']));
    await until(() => expect(document.querySelector('.as-coming')?.textContent).toContain('pad.step　装配包里没写到它，没放上台，没查'));
    expect(document.body.textContent).not.toContain('用不了');
    press('知道了');
    expect(document.querySelector('.as-coming')).toBeNull();
  });
  describe('包里写的步骤整套查一遍', () => {
    const read = (f: string) => JSON.parse(fs.readFileSync(path.join(import.meta.dirname, '../public/reports', samples.find((s) => s.name === '整臂新版')!.id, f), 'utf8'));
    const whole = () => document.querySelector('.as-whole')?.textContent ?? '';
    const openPack = async (...more: File[]) => {
      render(<App />);
      await until(() => expect(document.querySelector('input[type=file]')).toBeTruthy());
      drop(pack('小臂', ['foot', 'arm']), ...more, ...steps(['foot', 'arm']));
      await until(() => expect(whole()).toContain('小臂'));
    };
    it('说清查的是包里写的；查到哪了；查完不自动跳走；报告页写明在哪查的，能回台面；刷新还在', async () => {
      fake.o.whole = { report: { report: read('report.json'), assembly: read('assembly.json') } };
      fake.o.slow = 900;
      await openPack(new File(['{"schema": "确认"}'], 'baseline.json'));
      await until(() => expect(whole()).toContain('查装配包里的 28 步'));
      expect(whole()).toContain('查的是包里写的，不是台上摆的');
      expect(fake.wholes).toHaveLength(1);
      expect(JSON.parse(fake.wholes[0].assembly).name).toBe('小臂');
      expect(fake.wholes[0].agreed).toBe('{"schema": "确认"}');
      press('查装配包里的 28 步');
      await until(() => expect(whole()).toContain('查到第 9 步，共 28 步'));
      await until(() => expect(whole()).toContain('查完了'));
      expect(location.pathname).toBe('/move');
      expect(whole()).toMatch(/有问题 \d+，.*没查完 \d+，没查 \d+/);
      await beat(400);
      cleanup();
      forget();
      render(<App />);
      await until(() => expect(whole()).toContain('上次查的：12 月 22 日 14:05'));
      press('看报告');
      await until(() => expect(document.body.textContent).toContain('在这台电脑上查的，12 月 22 日 14:05。查的是装配包里写的步骤。'));
      expect(document.body.textContent).not.toContain('样例报告');
      fireEvent.click(screen.getByLabelText('回台面'));
      await until(() => expect(whole()).toContain('上次查的'));
      expect(location.pathname).toBe('/move');
    }, 20000);
    describe('有没有没画进来的东西', () => {
      const said = (n: number) => JSON.parse(fake.wholes[n - 1].assembly).not_drawn;
      beforeEach(() => localStorage.removeItem('pac.not-drawn'));
      it('没说的写没说；人点「没有」才算，写进装配包；「改」能再列', async () => {
        await openPack();
        await until(() => expect(whole()).toContain('没画进来的东西　没说'));
        expect(whole()).toContain('有没有没画进来的东西？线、扎带、密封圈、胶、弹簧');
        press('没有');
        await until(() => expect(whole()).toContain('没画进来的东西　没有'));
        expect(whole()).not.toContain('没说');
        expect(said(2)).toMatchObject({ by: 'person', items: [] });
        expect(Object.keys(said(2).parts)).toEqual(Object.keys(JSON.parse(fake.wholes[0].assembly).parts));
        expect(whole()).toContain('查装配包里的 28 步');
        // 台面取回来还在
        await beat(400);
        cleanup();
        forget();
        render(<App />);
        await until(() => expect(whole()).toContain('没画进来的东西　没有'));
      }, 20000);
      it('列一样：种类、挨着的件都要人点，名字替他起；差什么点不了「好了」', async () => {
        await openPack();
        await until(() => expect(whole()).toContain('没说'));
        press('有，列出来');
        expect(screen.getByRole('button', { name: '好了' })).toHaveProperty('disabled', true);
        press('线');
        expect(whole()).toContain('点它挨着的件');
        expect(screen.getByRole('button', { name: '好了' })).toHaveProperty('disabled', true);
        const box = within(document.querySelector<HTMLElement>('.nd-parts')!);
        fireEvent.click(box.getByRole('button', { name: 'arm 件' }));
        fireEvent.click(box.getByRole('button', { name: 'foot 件' }));
        fireEvent.click(box.getByRole('button', { name: 'foot 件' }));
        expect(box.getByRole('button', { name: 'arm 件' }).getAttribute('aria-pressed')).toBe('true');
        press('好了');
        press('再加一样');
        press('别的');
        fireEvent.change(screen.getByLabelText('是什么'), { target: { value: '磁铁' } });
        fireEvent.click(within(document.querySelector<HTMLElement>('.nd-parts')!).getByRole('button', { name: 'foot 件' }));
        press('好了');
        expect(fake.wholes).toHaveLength(1);
        press('就这些');
        await until(() => expect(whole()).toContain('没画进来的东西　2 样'));
        expect(said(2).items).toEqual([{ kind: 'wire', label: 'arm 件的线', at: ['arm'] }, { kind: 'other', label: '磁铁', at: ['foot'], note: '磁铁' }]);
      }, 20000);
      it('点到一半，包清掉或换了：3D 不再停在「点挨着的件」', async () => {
        await openPack();
        await until(() => expect(whole()).toContain('没说'));
        press('有，列出来');
        press('线');
        const { result } = renderHook(usePointing);
        expect(result.current).not.toBeNull();
        const pack = keptNow<object>('whole');
        act(() => keepAll({ whole: { ...pack, key: 'x' } }));
        expect(result.current).toBeNull();
        act(() => keepAll({ whole: pack }));
        expect(result.current).not.toBeNull();
        act(() => clearBench());
        expect([result.current, keptNow('not-drawn')]).toEqual([null, null]);
      }, 20000);
      it('以前查过的，答了自动接着算；引擎点名没说线在哪的，写出来', async () => {
        const got = read('report.json');
        got.items = [...got.items, { ...got.items[0], id: 'package.not_drawn', details: { no_cable: ['肩舵机 的线'] } }];
        fake.o.whole = { report: { report: got, assembly: read('assembly.json') } };
        await openPack();
        await until(() => expect(whole()).toContain('查装配包里的 28 步'));
        press('查装配包里的 28 步');
        await until(() => expect(whole()).toContain('查完了'));
        expect(whole()).not.toContain('没说线在哪');
        press('没有');
        await until(() => expect(whole()).toContain('没说线在哪：肩舵机 的线'));
        expect(whole()).toContain('查完了');
      }, 20000);
      it('换了件、重新放进来：以前说的只当底稿，要人再点；AI 填的也要人看', async () => {
        await openPack();
        await until(() => expect(whole()).toContain('没说'));
        press('没有');
        await until(() => expect(whole()).toContain('没画进来的东西　没有'));
        cleanup();
        forget();
        localStorage.removeItem('pac.bench');
        await openPack();
        await until(() => expect(whole()).toContain('上次说过。还是没有吗？'));
        expect(whole()).toContain('要再看一眼');
        press('还是');
        await until(() => expect(whole()).toContain('没画进来的东西　没有'));
      }, 20000);
    });
    it('停了、没查成，都没有报告可看', async () => {
      fake.o.whole = { error: '几何内核查到一半崩了，没有报告' };
      await openPack();
      await until(() => expect(whole()).toContain('查装配包里的 28 步'));
      press('查装配包里的 28 步');
      await until(() => expect(whole()).toContain('几何内核查到一半崩了，没有报告'));
      expect(whole()).not.toMatch(/查完了|看报告/);
      fake.o.whole = {};
      fake.o.slow = 1e6;
      press('查装配包里的 28 步');
      await until(() => expect(whole()).toContain('查到第 9 步'));
      press('停');
      await until(() => expect(whole()).toContain('停了，没有报告'));
      expect(whole()).not.toMatch(/查完了|看报告/);
      expect(screen.getByRole('button', { name: '查装配包里的 28 步' })).toBeTruthy();
    }, 20000);
    it('检查程序不收：照实说，件照样上台；包里没写步骤的不占地方', async () => {
      fake.o.whole = { refuse: '零件 foot 要写 file 和 sha256' };
      await openPack();
      await until(() => expect(whole()).toContain('包里写的步骤查不了：零件 foot 要写 file 和 sha256'));
      expect(screen.queryByRole('button', { name: /查装配包里/ })).toBeNull();
      expect(screen.getByLabelText('肩')).toBeTruthy();
      fake.o.whole = { actions: 0 };
      drop(pack('大臂', ['foot', 'arm']), ...steps(['foot', 'arm']));
      press(await screen.findByRole('button', { name: '换掉' }).then(() => '换掉'));
      await until(() => expect(document.querySelector('.mv-head')!.textContent).toContain('大臂'));
      await beat(200);
      expect(document.querySelector('.as-whole')).toBeNull();
    });
    it('一时没问到：能再试一次，不用刷新', async () => {
      fake.o.whole = { broken: true };
      await openPack();
      await until(() => expect(whole()).toContain('没查成：磁盘读不了'));
      fake.o.whole = {};
      press('再试一次');
      await until(() => expect(whole()).toContain('查装配包里的 28 步'));
    });
    it('检查程序那边没有了，说要重新放进来；清空台面就不提了', async () => {
      await openPack();
      await beat(400);
      cleanup();
      forget();
      fake.wholes = [];
      render(<App />);
      await until(() => expect(whole()).toContain('把装配包重新放进来'));
      press('清空台面');
      press('清空');
      await until(() => expect(document.querySelector('.as-drop')).toBeTruthy());
      expect(document.querySelector('.as-whole')).toBeNull();
    });
    it('两份确认记录不知道用哪份，就不带', async () => {
      await openPack(new File(['{"a": 1}'], 'baseline.json'), new File(['{"a": 2}'], 'baseline.json'));
      expect(fake.wholes[0]).not.toHaveProperty('agreed');
    });
  });
  it('照文件里的位置摆，能放回自己摆的', async () => {
    await open(['foot', 'arm']);
    const t = keptNow<any>('table')!;
    const mine = t.now.pieces.map((p: any, i: number) => ({ ...p, pose: [1, 0, 0, 9 * i, 0, 1, 0, 0, 0, 0, 1, 0] }));
    act(() => keepAll({ table: { ...t, now: { ...t.now, pieces: mine } } }));
    press('照文件里的位置摆');
    expect(keptNow<any>('table')!.now.pieces[1].pose[3]).toBe(0);
    press('放回我摆的');
    expect(keptNow<any>('table')!.now.pieces.map((p: any) => p.pose[3])).toEqual([0, 9]);
    expect(screen.getByText('照文件里的位置摆')).toBeTruthy();
  });
  it('已经设了关节也一样：先问换不换', async () => {
    await open(['foot', 'arm']);
    await shoulder();
    press('设好了');
    drop(pack('新的', ['foot', 'nail']), ...steps(['foot', 'nail']));
    await until(() => expect(document.body.textContent).toContain('打开「新的」会换掉台上现在的'));
    press('换掉');
    await until(() => expect(document.querySelector('.mv-head')!.textContent).toContain('新的'));
  });
  it('空台上打开，还在读时又放了自己的件：读好了先问，不悄悄换掉', async () => {
    fake.o.reading = ['nail.step'];
    render(<App />);
    await until(() => expect(document.querySelector('input[type=file]')).toBeTruthy());
    drop(pack('新的', ['foot', 'nail']), ...steps(['foot', 'nail']));
    await beat(100);
    drop(new File([new Uint8Array(9)], 'arm.step'));
    await until(() => expect(document.querySelectorAll('.mv-pick .as-name')).toHaveLength(1));
    fake.o.reading = [];
    await until(() => expect(document.body.textContent).toContain('打开「新的」会换掉台上现在的'));
    expect([...document.querySelectorAll('.mv-pick .as-name')].map((x) => x.textContent)).toEqual(['arm']);
    press('换掉');
    await until(() => expect(document.querySelectorAll('.mv-pick li')).toHaveLength(2));
  }, 15000);
  it('换掉以前先问；读坏一个就不换', async () => {
    await open(['foot', 'arm']);
    drop(pack('新的', ['foot', 'nail']), ...steps(['foot', 'nail']));
    await until(() => expect(document.body.textContent).toContain('打开「新的」会换掉台上现在的'));
    press('不换');
    expect(document.querySelectorAll('.mv-pick li')).toHaveLength(2);
    drop(pack('新的', ['foot', 'nail']), ...steps(['foot']));
    await until(() => press('换掉'));
    await until(() => expect(document.body.textContent).toContain('用不了：有 1 个零件文件没找到'));
    expect([...document.querySelectorAll('.mv-pick .as-name')].map((x) => x.textContent)).toEqual(['foot', 'arm']);
  });
});

describe('台面存成文件', () => {
  const drop = (...files: File[]) => fireEvent.change(document.querySelector('input[type=file]')!, { target: { files } });
  /** 按「存成文件」，拿到存下来的那个 */
  const save = async () => {
    let got: Blob | null = null;
    Object.assign(URL, { createObjectURL: (b: Blob) => { got = b; return 'blob:x'; }, revokeObjectURL() {} });
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (this: HTMLAnchorElement) { expect(this.download).toBe('台面.zip'); });
    press('存成文件');
    await until(() => expect(got).toBeTruthy());
    return new File([await got!.arrayBuffer()], '我的手臂.zip');
  };
  const fresh = async () => {
    cleanup();
    forget();
    forgetSaved();
    render(<App />);
    await until(() => expect(document.querySelector('.as-drop')).toBeTruthy());
  };
  it('存了再打开，零件、关节和动作一样；再放零件，编号不重', async () => {
    fake.o.move = () => report([item('clear', 'pass')]);
    await open(['foot', 'nail', 'arm']);
    await shoulder();
    press('设好了');
    row(30);
    await until(() => expect(fake.moved).toHaveLength(1));
    const was = fake.moved[0];
    const f = await save();
    await fresh();
    drop(f);
    await until(() => expect(screen.getByRole('button', { name: '肩 30°' })).toBeTruthy());
    await until(() => expect(fake.moved).toHaveLength(2));
    expect(fake.moved[1].table).toEqual(was.table);
    expect(fake.moved[1].motion).toEqual(was.motion);
    // 有关节以后也看得到问的那句
    drop(f);
    await until(() => expect(document.body.textContent).toContain('打开「我的手臂」会换掉台上现在的'));
    press('不换');
    drop(new File(['x'], 'pad.step'));
    await until(() => expect(document.querySelector('.mv-told')!.textContent).toContain('pad'));
    const ids = keptNow<{ id: string; name: string }[]>('parts')!;
    expect(ids.map((x) => x.name)).toEqual(['foot', 'nail', 'arm', 'pad']);
    expect(new Set(ids.map((x) => x.id)).size).toBe(4);
  }, 20000);
  /** 存一份台面，改坏 bench.json，再打开 */
  const tampered = async (change: (b: any) => void) => {
    fake.o.move = () => report([item('clear', 'pass')]);
    await open(['foot', 'nail', 'arm']);
    await shoulder();
    press('设好了');
    row(30);
    await until(() => expect(card()).toContain('跟着转的件是猜的'));
    const bench = JSON.parse(await (await unzip(await save()))[0].text());
    change(bench);
    drop(new File([zip({ 'bench.json': JSON.stringify(bench), ...Object.fromEntries(bench.parts.map((p: any) => [`parts/${p.sha256}.step`, 'x'])) })], '坏的.zip'));
  };
  const aStep = (b: any, mates: any[]) => { b.steps = [{ id: b.parts[1].id, n: 1, mates, open: [], far: false, picked: false, off: 0 }]; };
  it.each<[string, (b: any) => void]>([
    ['没写是谁定的', (b) => { for (const j of b.own.joints) j.from = {}; }],
    ['动作里有一行是 null', (b) => { b.own.motion.rows = [null]; }],
    ['行里的姿势没有', (b) => { b.own.motion.rows = [{ to: '没有', seconds: 1 }]; }],
    ['姿势是 null', (b) => { b.own.poses = { 歇手: null }; }],
    ['步骤没写对在哪', (b) => aStep(b, [])],
    ['步骤对着没有的件', (b) => aStep(b, [{ kind: 'coaxial', mine: 's1', to: { instance: '没有', feature: 'h1' }, flip: false }])],
    ['步骤对着没有的孔', (b) => aStep(b, [{ kind: 'coaxial', mine: '没有', to: { instance: b.parts[0].id, feature: '没有' }, flip: false }])],
  ])('%s：不收，台上还是原来的', async (name, change) => {
    await tampered(change);
    // 对着的孔有没有，要等零件读好才知道
    if (name === '步骤对着没有的孔') await until(() => press('换掉'));
    await until(() => expect(document.body.textContent).toContain('坏的.zip　用不了：里面的台面读不懂'.replace('.zip', name === '步骤对着没有的孔' ? '' : '.zip')));
    expect(screen.getByPlaceholderText('肩 30°')).toBeTruthy();
  }, 20000);
  it('读不懂的、缺零件文件的不收，台上还是原来的', async () => {
    await open(['foot', 'arm']);
    const f = await save();
    const bench = JSON.parse(await (await unzip(f))[0].text());
    const zipped = (files: Record<string, string>) => new File([zip(files)], '坏的.zip');
    for (const [files, why] of [
      [{ 'bench.json': '{' }, '里面的台面读不懂'],
      [{ 'bench.json': JSON.stringify({ ...bench, pieces: [{ id: '没有', pose: [] }] }) }, '里面的台面读不懂'],
      [{ 'bench.json': JSON.stringify({ ...bench, own: { joints: [{}] } }) }, '里面的台面读不懂'],
      [{ '说明.txt': '' }, '里面没找到 STEP 文件'],
    ] as const) {
      drop(zipped(files));
      await until(() => expect(document.body.textContent).toContain(`坏的.zip　用不了：${why}`));
      press('知道了');
    }
    // 零件这台电脑上都有，可是文件里没带、内容换过：不拿电脑上的补
    const [foot, arm] = bench.parts.map((p: any) => `parts/${p.sha256}.step`);
    for (const [files, names] of [[{}, 'foot、arm'], [{ [foot]: 'x' }, 'arm'], [{ [foot]: 'x', 'parts/nail.step': 'x' }, 'arm']] as const) {
      drop(zipped({ 'bench.json': JSON.stringify(bench), ...files }));
      await until(() => press('换掉'));
      await until(() => expect(document.body.textContent).toContain(`用不了：里面这几个零件没有，或者改过了：${names}`));
      press('知道了');
    }
    expect(arm).toContain('a2');
    fake.o.files = { 'foot.step': fake.o.files!['foot.step'] };
    expect(document.querySelectorAll('.mv-pick .as-name')).toHaveLength(2);
    press('存成文件');
    await until(() => expect(document.body.textContent).toContain('没存成：有零件文件找不到了'));
  }, 20000);
  it('zip 里是装配包、是几个 STEP，照样放得进来', async () => {
    await open(['foot']);
    drop(new File([zip({ 'x/arm.step': '1', 'x/pad.step': '2', 'x/readme.md': '' })], '零件.zip'));
    await until(() => expect([...document.querySelectorAll('.mv-pick .as-name')].map((x) => x.textContent)).toEqual(['foot', 'arm', 'pad']));
  });
  it('换了端口，开头就说上次的台面不在这里；没换不说', async () => {
    fake.o.moved = true;
    const { forgetState } = await import('../src/assemble/service');
    forgetState();
    await fresh();
    await until(() => expect(document.body.textContent).toContain('平常的端口被占了，这次换了一个'));
    fake.o.moved = false;
    forgetState();
    await fresh();
    await beat();
    expect(document.body.textContent).not.toContain('端口');
  });
});

it('设成跟着别的关节转：左栏收起来，拖领头的；反过来；改回自己转', async () => {
  fake.o.move = () => report([item('clear', 'pass')]);
  await open(['foot', 'nail', 'arm', 'fore']);
  await shoulder();
  press('设好了');
  press('加一个关节');
  press('fore');
  fireEvent.click([...document.querySelectorAll('.mv-spots button')][0]);
  await until(() => expect(screen.getByLabelText('关节的名字')).toBeTruthy());
  press('自己转');
  fireEvent.click(screen.getByRole('menuitemradio', { name: '跟着肩' }));
  const ratio = () => (screen.getByLabelText('它转几度') as HTMLInputElement).value;
  const was = ratio();
  expect(['1', '−1']).toContain(was);
  expect(document.querySelector('.mv-ratio')!.textContent).toContain('猜');
  expect(screen.getByLabelText('肩转到几度')).toBeTruthy();
  expect(document.querySelector('.mv-both')!.textContent).toMatch(/^拖肩：肩 0°　关节 2 0°$/);
  press('换方向');
  expect(ratio()).toBe(was === '1' ? '−1' : '1');
  expect(document.querySelector('.mv-ratio')!.textContent).not.toContain('猜');
  press('设好了');
  expect(document.querySelectorAll('.mv-joints .slide')).toHaveLength(1);
  row(30);
  await until(() => expect(fake.moved.at(-1)?.table.joints[1]).toMatchObject({ follows: { joint: 'j1', ratio: was === '1' ? -1 : 1 } }));
  press('肩带着 1 个');
  press('改关节 2这个关节');
  // 肩那边：有人跟着它，不能再去跟别人
  press('肩');
  expect(document.querySelector('.mv-setup')!.textContent).toContain('关节 2跟着它，它只能自己转');
  press('关节 2');
  press('跟着肩');
  fireEvent.click(screen.getByRole('menuitemradio', { name: '自己转' }));
  press('设好了');
  expect(document.querySelectorAll('.mv-joints .slide')).toHaveLength(2);
});

/** 肩和关节 2 都点过「对，就这些」，关节 2 跟着肩转，转多少还是猜的 */
const twoLinked = async () => {
  await open(['foot', 'nail', 'arm', 'fore']);
  await shoulder();
  press('对，就这些');
  press('设好了');
  press('加一个关节');
  press('fore');
  fireEvent.click(document.querySelector('.mv-spots button')!);
  await until(() => expect(screen.getByLabelText('关节的名字')).toBeTruthy());
  press('对，就这些');
  press('自己转');
  fireEvent.click(screen.getByRole('menuitemradio', { name: '跟着肩' }));
};
it('转多少是猜的：全过也不给绿；去看，点「对，就这么转」再给', async () => {
  fake.o.move = () => report([item('clear', 'pass')]);
  await twoLinked();
  press('设好了');
  row(30);
  await until(() => expect(card()).toContain('关节 2跟着转多少是猜的，请看一眼对不对'));
  expect(head()).toBe('没查完');
  expect(document.querySelector('.mv-told [data-mark="pass"]')).toBeNull();
  press('去看');
  const { value } = screen.getByLabelText('它转几度') as HTMLInputElement;
  press('对，就这么转');
  expect((screen.getByLabelText('它转几度') as HTMLInputElement).value).toBe(value);
  expect(screen.queryByRole('button', { name: '对，就这么转' })).toBeNull();
  press('设好了');
  await until(() => expect(head()).not.toBe('没查完'));
  expect(card()).not.toContain('猜的');
});
it('没说转多少：写明是哪个关节，「去说」打开的就是它', async () => {
  fake.o.move = () => report([item('clear', 'pass')]);
  await twoLinked();
  press('设好了');
  row(30);
  await until(() => expect(fake.moved.length).toBeGreaterThan(0));
  const sent = fake.moved.length;
  const own = keptNow<any>('own')!;
  act(() => keepAll({ own: { ...own, now: { ...own.now, joints: own.now.joints.map((j: any) => (j.follows ? { ...j, follows: { ...j.follows, ratio: null } } : j)) } } }));
  await until(() => expect(card()).toContain('还没说关节 2跟着转多少'));
  expect(card()).not.toContain('不知道跟谁走');
  press('去说');
  expect((screen.getByLabelText('关节的名字') as HTMLInputElement).value).toBe('关节 2');
  expect(document.querySelector('.mv-lost')).toBeNull();
  type('它转几度', '-0.5');
  press('设好了');
  await until(() => expect(fake.moved.length).toBeGreaterThan(sent));
  expect(fake.moved.at(-1).table.joints[1].follows).toEqual({ joint: 'j1', ratio: -0.5 });
}, 20000);
it('写成字来改，手上拿多重还在；在字里撤销，不动台面', async () => {
  fake.o.move = () => report([item('clear', 'pass')]);
  await open();
  await shoulder();
  press('设好了');
  row(30);
  const own = keptNow<any>('own')!;
  act(() => keepAll({ own: { ...own, now: { ...own.now, motion: { ...own.now.motion, load: { grams: 500 } } } } }));
  press('写成字');
  const box = screen.getByLabelText('动作，一行一个');
  fireEvent.change(box, { target: { value: '肩 到 20 用 2 秒' } });
  expect(fireEvent.keyDown(box, { key: 'z', metaKey: true })).toBe(true);
  expect(keptNow<any>('own')!.now.motion.rows).toEqual([{ to: { j1: 30 }, seconds: 2 }]);
  press('换上');
  await until(() => expect(fake.moved.at(-1).motion).toMatchObject({ load: { grams: 500 }, rows: [{ to: { j1: 20 }, seconds: 2 }] }));
});

it('动作里单独写了它的角度，设成跟着转时说哪几行去掉了，能撤销', async () => {
  await open(['foot', 'nail', 'arm', 'fore']);
  await shoulder();
  press('设好了');
  press('加一个关节');
  press('fore');
  fireEvent.click(document.querySelector('.mv-spots button')!);
  press('设好了');
  turnTo('关节 2', 20);
  row(30);
  press('改关节 2这个关节');
  press('自己转');
  fireEvent.click(screen.getByRole('menuitemradio', { name: '跟着肩' }));
  expect(head()).toBe('第 1 行里关节 2的角度去掉了，要拿回来就撤销');
  press('撤销');
  expect(keptNow<{ now: { motion: unknown } }>('own')!.now.motion).toMatchObject({ rows: [{ to: { j1: 30, j2: 20 } }] });
});
