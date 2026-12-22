import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { buildModel } from '../src/model/model';
import { headline } from '../src/model/verdict';
import { Bench } from '../src/pages/Bench';
import { settle } from '../src/ui/Sheet';
import { StepRail } from '../src/ui/StepRail';
import { arm, item } from './arm';
import { conclude, designBundle, sampleBundle } from './fixtures';

// 3D 换成一个记得住参数的空壳：这里测的是选哪步、哪条、播到哪
const seen = vi.hoisted(() => ({ props: null as any, broken: false }));
vi.mock('../src/pages/Stage', async () => {
  const { useEffect } = await import('react');
  return {
    default: (p: any) => {
      if (seen.broken) throw new TypeError('Failed to fetch dynamically imported module');
      seen.props = p;
      useEffect(() => p.onState?.(true), []);
      return null;
    },
  };
});
beforeEach(() => {
  vi.spyOn(Element.prototype, 'getBoundingClientRect').mockReturnValue({ width: 1440, height: 900, top: 0, bottom: 900, left: 0, right: 1440 } as DOMRect);
  seen.broken = false;
  history.replaceState(null, '', '/');
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
});
const show = (b: any, id: string | null = null) => render(<Bench model={buildModel(b)} issueId={id} samples={[]} />).container;
const only = (name: string, step: string) => {
  const b: any = structuredClone(sampleBundle(name));
  b.report.items = b.report.items.filter((i: any) => i.step === step);
  // 引擎只查 14b 时写的就是这两句
  conclude(b, 14, `${name === '原样' ? '难装' : '已查的都通过'}（只查了动作 ${step}）`);
  return b;
};

const details = () => fireEvent.click(screen.getByRole('button', { name: '点开看细节' }));

describe('只查了一个动作', () => {
  it('整步不能标成通过，哪几个动作没查要写出来', () => {
    const c = show(only('试改 A', '14b'));
    expect(c.querySelector('[data-step="14"]')!.getAttribute('aria-label')).toMatch(/没查完$|没查$/);
    expect(c.querySelector('.rail-sum')!.textContent).not.toContain('能装');
    expect(c.querySelector('.verdict')!.textContent).toMatch(/查过的 \d+ 项没问题.*动作 1、3 没查/);
    expect(c.querySelector('.action-note')!.textContent).toContain('动作 2 没问题');
  });
  it('有不通过时也写', () => expect(headline(buildModel(only('原样', '14b')), 14)).toBe('难装（只查了动作 2）'));
});

describe('3D 出不来', () => {
  const two = () => {
    const b: any = structuredClone(designBundle('original'));
    const to15 = (x: any) => ({ ...structuredClone(x), id: x.id.replace('14', '15'), ...(x.step && { step: x.step.replace('14', '15'), plan_step: '15', images: x.images.map((f: string) => f.replace('14', '15')) }) });
    b.report.items.push(...b.report.items.map(to15));
    b.assembly.steps.push(...b.assembly.steps.filter((s: any) => s.action !== 'state').map(to15));
    b.report.images = ['section_14c.png', 'section_15c.png'];
    return b;
  };
  it('那块脚本下载失败，结论和问题还在，图是正在看的那一步的', async () => {
    seen.broken = true;
    vi.spyOn(console, 'error').mockImplementation(() => {});
    const c = show(two(), '15c.removal');
    await waitFor(() => expect(c.querySelector('figure img')).toBeTruthy());
    expect(c.querySelector('figure img')!.getAttribute('src')).toContain('section_15c.png');
    expect(c.textContent).toContain('难装');
    expect(screen.getByRole('button', { name: '播放这一步' }).hasAttribute('disabled')).toBe(true);
  });
  it('这一步没有图就不给，不拿别的步骤的顶', async () => {
    seen.broken = true;
    vi.spyOn(console, 'error').mockImplementation(() => {});
    const b = two();
    b.report.images = ['section_14c.png'];
    const c = show(b, '15c.removal');
    await waitFor(() => expect(c.querySelector('figure')).toBeTruthy());
    expect(c.querySelector('figure img')).toBeNull();
  });
});

it('播放：从动作 1 一路接到最后，播完停住；人动了 3D 就暂停', async () => {
  show(sampleBundle('原样'));
  const btn = await screen.findByRole('button', { name: '播放这一步' });
  await waitFor(() => expect(btn.hasAttribute('disabled')).toBe(false));
  fireEvent.click(btn);
  expect(screen.getByText(/第 14 步\s+动作 1/)).toBeTruthy();
  act(() => seen.props.onPlayed());
  expect(seen.props.playback).toBe('play');
  act(() => seen.props.onTouch());
  expect(seen.props.playback).toBe('pause');
  fireEvent.click(screen.getByRole('button', { name: '接着播' }));
  act(() => seen.props.onPlayed());
  act(() => seen.props.onPlayed());
  expect(seen.props.playback).toBeNull();
  expect(screen.getByText(/第 14 步\s+动作 3/)).toBeTruthy();
});

it('点一条问题：地址跟着变，动作跟着换', () => {
  const c = show(sampleBundle('原样'));
  details();
  fireEvent.click(c.querySelector('[data-issue="14c.removal"] button')!);
  expect(location.hash).toBe('#14c.removal');
  expect(screen.getByRole('tab', { name: /动作 3/ }).getAttribute('aria-selected')).toBe('true');
});

it('点开细节：外面说过的那一条先收着，点它才展开；网址里点名的直接展开', () => {
  const c = show(sampleBundle('原样'));
  details();
  const first = () => c.querySelector('.issue-list .issue-head')!;
  const id = first().closest('[data-issue]')!.getAttribute('data-issue')!;
  expect(first().getAttribute('aria-expanded')).toBe('false');
  fireEvent.click(first());
  expect(first().getAttribute('aria-expanded')).toBe('true');
  fireEvent.click(first());
  expect(first().getAttribute('aria-expanded')).toBe('false');
  // 在别的动作里点它：动作跟着换，它照样展开
  fireEvent.click(screen.getByRole('tab', { name: /动作 1/ }));
  if (!c.querySelector('.issue-list')) details();
  fireEvent.click(c.querySelector(`[data-issue="${id}"] .issue-head`)!);
  expect(c.querySelector(`[data-issue="${id}"] .issue-head`)!.getAttribute('aria-expanded')).toBe('true');
  cleanup();
  const d = show(sampleBundle('原样'), id);
  details();
  expect(d.querySelector(`[data-issue="${id}"] .issue-head`)!.getAttribute('aria-expanded')).toBe('true');
});

it('链接里的问题号找不到：说出来，换到别的就不再提', () => {
  const c = show(sampleBundle('原样'), '14c.gone');
  expect(c.textContent).toContain('这份报告里没有');
  details();
  fireEvent.click(c.querySelector('[data-issue="14c.removal"] button')!);
  expect(c.textContent).not.toContain('这份报告里没有');
});

it('总步数没写时，清单不说「全部」', () => {
  const b: any = structuredClone(sampleBundle('原样'));
  b.report.plan = { known: false, steps: b.report.plan.steps.filter((s: any) => s.id === '14').map((s: any) => ({ ...s, n: null })) };
  show(b);
  fireEvent.click(screen.getByRole('button', { name: '全部步骤' }));
  expect(screen.getByText('报告里的 1 步')).toBeTruthy();
  expect(screen.getByText(/这里没有的步骤都没查/)).toBeTruthy();
});

it('长按步骤格只看名字：抬手消失，不跳步', () => {
  vi.useFakeTimers();
  const go = vi.fn();
  const { container } = render(<StepRail model={buildModel(sampleBundle('原样'))} step={14} onStep={go} compact />);
  const cell = container.querySelector('[data-step="13"]')!;
  document.elementFromPoint = () => cell;
  fireEvent.pointerDown(cell, { pointerType: 'touch', clientX: 50, clientY: 50 });
  act(() => void vi.advanceTimersByTime(500));
  expect(document.querySelector('.rail-tip')!.textContent).toContain('装右内连杆');
  fireEvent.lostPointerCapture(container.querySelector('.rail-strip')!);
  fireEvent.click(cell);
  expect(document.querySelector('.rail-tip')).toBeNull();
  expect(go).not.toHaveBeenCalled();
});

it('抽屉松手落到最近一档，甩得快就多走一档', () => {
  const stops = { low: 100, half: 340, full: 780 };
  expect(settle(400, 0, stops)).toBe('half');
  expect(settle(400, 3, stops)).toBe('full');
  expect(settle(300, -2, stops)).toBe('low');
});

it('说明里的尺寸只写一个数、孔没起名字：不出 undefined，也不露内部编号', () => {
  const b: any = structuredClone(sampleBundle('原样'));
  b.assembly.holes[0].diameter = 2;
  delete b.assembly.holes[1].label;
  for (const i of b.report.items) i.summary = i.summary.replaceAll('左内连杆 Ø', 'link_a_l.A Ø');
  for (const l of b.report.items.find((i: any) => i.id === '14c.fits').details.layers) if (l.hole === 'link_a_l.A') l.label = 'link_a_l.A';
  const m = buildModel(b);
  expect(m.bundle.assembly.holes![0].diameter).toEqual({ value: 2, source: 'model' });
  const c = show(b, '14c.press');
  fireEvent.click(screen.getByRole('button', { name: /孔径和间隙/ }));
  expect(c.textContent).toContain('有些零件或孔在说明里没写名字，这里显示的是说明里的代号。');
  expect(c.textContent).not.toContain('undefined');
});

describe('第 1 轮', () => {
  it('看第 15 步时，不拿第 14 步的结论', () => {
    const b: any = structuredClone(sampleBundle('原样'));
    const to15 = (x: any) => ({ ...structuredClone(x), id: x.id.replace('14', '15'), ...(x.step && { step: x.step.replace('14', '15'), plan_step: '15', images: x.images.map((f: string) => f.replace('14', '15')) }) });
    b.report.items.push(...b.report.items.map(to15).map((i: any) => ({ ...i, status: 'unchecked' })));
    b.assembly.steps.push(...b.assembly.steps.filter((s: any) => s.action !== 'state').map(to15));
    conclude(b, 15, '还不能下结论：左内连杆放入路线等 12 项没查');
    const c = show(b);
    fireEvent.click(c.querySelector('[data-step="15"]')!);
    expect(c.querySelector('.verdict-line')!.textContent).toBe('第 15 步没查');
  });
  it('动作通过时，这一步没查的也要说', () => {
    const c = show(structuredClone(sampleBundle('试改 A')));
    fireEvent.click([...c.querySelectorAll('[role="tab"]')].find((t) => t.textContent!.includes('动作 2'))!);
    expect(c.querySelector('.action-note')!.textContent).toContain('动作 2 没问题');
    expect(c.querySelector('.gist')!.textContent).toMatch(/装上后拆不出.*还有 4 项没查/);
  });
  it('同一步两根销，只有第一根有图：看第二根时不给图', async () => {
    const b: any = structuredClone(sampleBundle('原样'));
    const to = (x: any) => ({ ...structuredClone(x), id: x.id.replace('14c', '14d'), ...(x.step && { step: '14d', images: [] }) });
    b.assembly.steps.push(to(b.assembly.steps.find((s: any) => s.id === '14c')));
    b.report.items.push(...b.report.items.filter((i: any) => i.step === '14c').map(to));
    show(b, '14c.removal');
    await waitFor(() => expect(seen.props?.fallback).toContain('section_14c.png'));
    cleanup();
    seen.props = null;
    show(b, '14d.removal');
    await waitFor(() => expect(seen.props).toBeTruthy());
    expect(seen.props.fallback).toBeUndefined();
  });
  it('链接里的问题找不到：换到别的再点回来，提示不再出现；没有不通过的报告换步骤也清掉', () => {
    const c = show(structuredClone(sampleBundle('原样')), 'nope');
    const heads = () => [...c.querySelectorAll<HTMLElement>('.issue-head')];
    expect(c.textContent).toContain('这份报告里没有');
    details();
    fireEvent.click(heads()[1]);
    fireEvent.click(heads()[0]);
    expect(c.textContent).not.toContain('这份报告里没有');
    cleanup();
    const b: any = structuredClone(sampleBundle('原样'));
    b.report.items = b.report.items.filter((i: any) => i.status !== 'fail');
    const d = show(b, 'nope');
    expect(d.textContent).toContain('这份报告里没有');
    fireEvent.click(d.querySelector('[data-step="3"]')!);
    expect(d.textContent).not.toContain('这份报告里没有');
  });
});

it('切面拉到最外再换到让得少的一条：切面不留在滑块外面', async () => {
  const spot = (id: string, y: number) => item(id, '1b', '1', 'fail', { category: 'low_margin', subject: { part: 'screw' }, anchors: [{ at: [45, y, 5], text: '这里' }] });
  show(arm([spot('1b.a', 1), spot('1b.b', 5)]), '1b.a');
  const bar = () => screen.getByRole('slider', { name: '切面位置' }) as HTMLInputElement;
  await waitFor(() => expect(seen.props.scene.out).toBeCloseTo(4));
  fireEvent.change(bar(), { target: { value: '-16' } });
  expect(seen.props.cutAt).toBe(-16);
  details();
  fireEvent.click(screen.getByRole('button', { name: /空隙小.*b/ }));
  expect([seen.props.scene.out, seen.props.cutAt, bar().min]).toEqual([0, -12, '-12']);
});

it('手机上打开指着别条的链接：抽屉拉满，看得到那一条', () => {
  const was = window.matchMedia;
  window.matchMedia = ((media: string) => ({ media, matches: media.includes('max'), addEventListener() {}, removeEventListener() {} })) as any;
  Object.assign(window, { innerWidth: 390 });
  try {
    expect(show(designBundle('original'), '14c.press').querySelector('[aria-expanded="true"] ~ .gist-details')).toBeTruthy();
    cleanup();
    expect(show(designBundle('original')).querySelector('[aria-expanded="true"] ~ .gist-details')).toBeNull();
  } finally {
    window.matchMedia = was;
    Object.assign(window, { innerWidth: 1024 });
  }
});

it('说「能装」的时候，外面就写着打了什么折扣', () => {
  const b: any = arm([item('1a.path', '1a', '1', 'pass'), item('1b.path', '1b', '1', 'pass')]);
  b.report.actions['1a'] = {};
  const word = show(b).querySelector('.gist-word')!.textContent!;
  expect(word).toMatch(/^能装 · 装配要求没人确认过，3 处尺寸没定准$/);
});
