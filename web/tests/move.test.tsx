// 动起来：打开、播放到碰上自己停、改了就作废、照查过的改；手机只看和播放。
import fs from 'node:fs';
import path from 'node:path';
import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';

vi.mock('../src/move/MoveStage', () => ({ MoveStage: (p: any) => { stage = p; return null; } }));
let stage: any;
import { Move } from '../src/pages/Move';
import { back, go } from '../src/route';

let narrow = false;
let frames: ((t: number) => void)[] = [];
let clock = 0;
beforeEach(() => {
  narrow = false;
  frames = [];
  window.matchMedia = ((media: string) => ({ media, matches: media.includes('max') && narrow, addEventListener() {}, removeEventListener() {} })) as any;
  globalThis.fetch = (async (url: string) => new Response(fs.readFileSync(path.join(import.meta.dirname, '../public', url)), { headers: { 'content-type': 'application/json' } })) as any;
  vi.stubGlobal('requestAnimationFrame', (f: any) => frames.push(f));
  vi.stubGlobal('cancelAnimationFrame', () => { frames = []; });
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
/** 放这么多秒 */
const run = (s: number) => act(() => { for (let i = 0; i < s / 0.05; i++) { clock += 50; const now = frames; frames = []; now.forEach((f) => f(clock)); } });
const open = async () => { render(<Move />); await screen.findByRole('button', { name: '播放' }); };
const press = (name: string | RegExp) => act(() => { fireEvent.click(screen.getByRole('button', { name })); });
const head = () => screen.getByRole('heading', { level: 1 }).textContent;
const time = () => screen.getByRole('slider', { name: '第几秒' });

it('放到碰上的那一刻自己停，两个件变红；再按就接着放，还红着', async () => {
  await open();
  expect(head()).toBe('会碰：手掌底板碰肩模块');
  expect(screen.getByText(/旧限位/)).toBeTruthy();
  press('播放');
  run(9);
  expect(screen.getByRole('button', { name: '播放' })).toBeTruthy();
  expect(Number(time().getAttribute('aria-valuenow'))).toBe(6.301);
  expect([stage.role('palm_plate'), stage.role('shoulder_module'), stage.role('servo_sh')]).toEqual(['fail', 'fail', 'dim']);
  expect(stage.labels[0].lines).toEqual(['手掌底板 碰 肩模块', '肘 −118.8°']);
  press('播放');
  run(9);
  expect(Number(time().getAttribute('aria-valuenow'))).toBe(9.5);
  expect([stage.role('palm_plate'), stage.role('servo_sh')]).toEqual(['fail', 'plain']);
});
it('点「改成这样」：换成查过不碰的那段，从头开始；顶上写没查完，页面上没有「会碰」', async () => {
  await open();
  press('播放');
  run(9);
  press('改成这样');
  expect(head()).toBe('没查完');
  expect(time().getAttribute('aria-valuenow')).toBe('0');
  expect(screen.queryByText(/会碰/)).toBeNull();
  expect(screen.getByText(/^整段不碰/)).toBeTruthy();
  expect(screen.getByRole('button', { name: '肘 −115°' })).toBeTruthy();
  press('改回去');
  expect(head()).toBe('会碰：手掌底板碰肩模块');
});
it('改一个数，结果就作废；改回来又有', async () => {
  await open();
  const box = screen.getByRole('spinbutton', { name: '第 2 行用几秒' });
  act(() => { fireEvent.change(box, { target: { value: '5' } }); });
  expect(head()).toBe('改过，还没查');
  expect(screen.queryByText('点开看细节')).toBeNull();
  expect(screen.queryByText(/事先查好/)).toBeNull();
  act(() => { fireEvent.change(box, { target: { value: '4' } }); });
  expect(head()).toBe('会碰：手掌底板碰肩模块');
});
it('拖滑块、记下、起名：多一行，名字能用，结果作废', async () => {
  await open();
  const record = () => screen.getByRole<HTMLButtonElement>('button', { name: '＋ 记下现在的样子' });
  act(() => { fireEvent.click(screen.getByRole('button', { name: '歇手' })); });
  expect(record().disabled).toBe(true);
  act(() => { fireEvent.change(screen.getByRole('slider', { name: '手腕' }), { target: { value: '30' } }); });
  expect(stage.joint.j.id).toBe('wrist');
  act(() => { fireEvent.click(record()); });
  const name = screen.getByRole('textbox', { name: '第 4 行的名字' });
  fireEvent.change(name, { target: { value: '抬手腕' } });
  act(() => { fireEvent.keyDown(name, { key: 'Enter' }); });
  expect(within(screen.getByRole('table')).getByRole('button', { name: '抬手腕' })).toBeTruthy();
  expect(head()).toBe('改过，还没查');
  press('去掉第 4 行');
  expect(head()).toBe('会碰：手掌底板碰肩模块');
});
it('用过的名字盖不掉：不然别的行悄悄变了，旧结果还留着', async () => {
  await open();
  act(() => { fireEvent.change(screen.getByRole('slider', { name: '手腕' }), { target: { value: '30' } }); });
  press('＋ 记下现在的样子');
  const name = screen.getByRole('textbox', { name: '第 4 行的名字' });
  fireEvent.change(name, { target: { value: ' 举平 ' } });
  act(() => { fireEvent.keyDown(name, { key: 'Enter' }); });
  expect(screen.getByRole('alert').textContent).toBe('「举平」用过了，换一个名字');
  press('去掉第 4 行');
  act(() => { fireEvent.change(screen.getByRole('slider', { name: '手腕' }), { target: { value: '20' } }); });
  press('＋ 记下现在的样子');
  expect(screen.queryByRole('alert')).toBeNull();
  press('去掉第 4 行');
  act(() => { fireEvent.click(screen.getByRole('button', { name: '举平' })); });
  expect(screen.getByRole('slider', { name: '手腕' }).getAttribute('aria-valuetext')).toBe('0°');
  press('改成这样');
  expect(head()).toBe('没查完');
});
it('拖到动作外面：说现在摆的样子没查，点行回到动作里就不说了', async () => {
  await open();
  press('改成这样');
  act(() => { fireEvent.change(screen.getByRole('slider', { name: '肘' }), { target: { value: '-125' } }); });
  expect(screen.getByText('现在摆的样子没查')).toBeTruthy();
  press('歇手');
  expect(screen.queryByText('现在摆的样子没查')).toBeNull();
});
it('秒数能清空了重打 0.5；自己改过的能改回样例；行全去掉停在开始的姿势', async () => {
  await open();
  const box = screen.getByRole<HTMLInputElement>('spinbutton', { name: '第 2 行用几秒' });
  for (const v of ['', '0', '0.5']) {
    act(() => { fireEvent.change(box, { target: { value: v } }); });
    expect(box.value).toBe(v);
  }
  expect(screen.getByText('一共 6 秒')).toBeTruthy();
  for (const i of [3, 2, 1]) press(`去掉第 ${i} 行`);
  expect(screen.getByRole('slider', { name: '肩' }).getAttribute('aria-valuetext')).toBe('90°');
  press('改回去');
  expect(head()).toBe('会碰：手掌底板碰肩模块');
});
it('时间条用方向键；点红的那一刻跳过去', async () => {
  await open();
  act(() => { fireEvent.keyDown(time(), { key: 'End' }); });
  expect(time().getAttribute('aria-valuenow')).toBe('9.5');
  press(/第 6.30 秒，跳过去/);
  expect(time().getAttribute('aria-valuenow')).toBe('6.301');
});
it('手机上只看和播放：没有滑块、表和「记下」，照样停在碰上的那一刻', async () => {
  narrow = true;
  await open();
  expect(screen.queryByRole('table')).toBeNull();
  expect(screen.queryByText(/记下/)).toBeNull();
  expect(screen.queryByRole('slider', { name: '肘' })).toBeNull();
  expect(screen.getByText(/改动作请用电脑/)).toBeTruthy();
  press('播放');
  run(9);
  expect(screen.getByText('6.30 / 9.5 秒')).toBeTruthy();
});
it('零件取不到就直说', async () => {
  globalThis.fetch = (async () => new Response('', { status: 404 })) as any;
  render(<Move />);
  expect(await screen.findByText('零件取不到')).toBeTruthy();
});
it('从哪来回哪；直接打开地址来的回入口', async () => {
  history.replaceState(null, '', '/move');
  act(back);
  expect(location.pathname).toBe('/');
  go('/setup');
  go('/move');
  back();
  await vi.waitFor(() => expect(location.pathname).toBe('/setup'));
});

it('只有一段动作：写名字，不给下拉；有两段才能选，写明是「动作」', async () => {
  await open();
  expect(screen.getByRole('heading', { name: '往后收' })).toBeTruthy();
  expect(screen.queryByRole('button', { name: /往后收/ })).toBeNull();
  cleanup();
  const get = globalThis.fetch;
  globalThis.fetch = (async (url: string) => {
    const r = await get(url);
    if (!url.includes('moves/')) return r;
    const data = await r.json();
    return new Response(JSON.stringify({ ...data, motions: [...data.motions, { ...data.motions[0], motion: { ...data.motions[0].motion, name: '挥手' } }] }), { headers: { 'content-type': 'application/json' } });
  }) as any;
  await open();
  press('动作 往后收');
  fireEvent.click(screen.getByRole('menuitemradio', { name: '挥手' }));
  expect(screen.getByRole('button', { name: '动作 挥手' })).toBeTruthy();
});
it('收起以后窗口拉宽：那栏自己回来，没有钮；缩回去还是收着，展得开', async () => {
  const base = window.matchMedia;
  let small = true;
  const told = new Set<() => void>();
  window.matchMedia = ((media: string) => ({ ...base(media), matches: small && media.includes('max-width: 1000'), addEventListener: (_: string, f: () => void) => told.add(f), removeEventListener: (_: string, f: () => void) => told.delete(f) })) as any;
  const size = (to: boolean) => act(() => { small = to; [...told].forEach((f) => f()); });
  await open();
  press('收起关节');
  size(false);
  expect(screen.getByRole('slider', { name: '肘' })).toBeTruthy();
  expect(screen.queryByRole('button', { name: /关节$/ })).toBeNull();
  size(true);
  expect(screen.queryByRole('slider', { name: '肘' })).toBeNull();
  press('展开关节');
  expect(screen.getByRole('slider', { name: '肘' })).toBeTruthy();
});
it('小窗口能把关节那栏收起来，3D 往左占；展开又回来。大窗口没有这个钮', async () => {
  const wide = window.matchMedia;
  window.matchMedia = ((media: string) => ({ ...wide(media), matches: media.includes('max-width: 1000') })) as any;
  await open();
  const left = stage.insets.left;
  press('收起关节');
  expect(screen.queryByRole('slider', { name: '肘' })).toBeNull();
  expect(stage.insets.left).toBeLessThan(left);
  press('展开关节');
  expect(screen.getByRole('slider', { name: '肘' })).toBeTruthy();
  expect(stage.insets.left).toBe(left);
  cleanup();
  window.matchMedia = wide;
  await open();
  expect(screen.queryByRole('button', { name: '收起关节' })).toBeNull();
});
