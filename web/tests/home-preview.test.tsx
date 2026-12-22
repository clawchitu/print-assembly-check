// @vitest-environment jsdom
import { readFileSync } from 'node:fs';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';

const seen: any[] = [];
vi.mock('../src/pages/Stage', () => ({ default: (p: any) => (seen.push(p), null) }));
vi.mock('../src/pages/useLayout', () => ({ useNarrow: () => false, useWide: () => true, useRect: () => ({ width: 1600, height: 900, top: 0, bottom: 900 }) }));
import { Home } from '../src/pages/Home';

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const home = (only: (name: string) => boolean = () => true) => {
  vi.stubGlobal('fetch', async (url: string) => new Response(readFileSync(`public/${url.slice(url.indexOf('reports/'))}`)));
  const all: { id: string; name: string }[] = JSON.parse(readFileSync('public/reports/samples.json', 'utf8'));
  render(<Home samples={all.filter((s) => only(s.name))} offline={false} />);
};

it.each([['整条手臂', '整臂新版', '整臂新版　整套装完的样子'], ['只查了一步', '原样', '原样　第 14 步装完的样子']])('首页的 3D 不剖，下面的说明也不说剖开：%s', async (_, name, said) => {
  home((n) => n === name);
  expect((await screen.findByText(/装完的样子/)).textContent).toBe(said);
  await vi.waitFor(() => expect(seen.length).toBeGreaterThan(0));
  expect(seen.every((p) => p.section === false)).toBe(true);
});

it('整条手臂和单独一步不能对比，说清楚为什么；同一套的两版可以', async () => {
  home();
  await vi.waitFor(() => expect(screen.queryByText('正在取…')).toBeNull());
  const button = () => screen.getByRole('button', { name: '对比这两版' }) as HTMLButtonElement;
  const pick = (name: string) => fireEvent.click(screen.getByRole('checkbox', { name: `对比 ${name}` }));
  pick('整臂新版');
  pick('原样');
  expect(button().disabled).toBe(true);
  expect(screen.getByText('「整臂新版」和「原样」查的不是同一套东西，不能对比。')).toBeTruthy();
  pick('原样');
  pick('整臂旧版');
  expect(button().disabled).toBe(false);
});
