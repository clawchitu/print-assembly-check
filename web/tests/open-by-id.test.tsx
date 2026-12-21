// @vitest-environment jsdom
import { readFileSync } from 'node:fs';
import { fireEvent, render, screen } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { Home } from '../src/pages/Home';
import { loadBundle, loadCompare } from '../src/pages/source';

const list = JSON.parse(readFileSync('public/reports/samples.json', 'utf8')) as { id: string }[];
afterEach(() => vi.unstubAllGlobals());

it('网址上的编号和报告里的不一样，不打开', async () => {
  // 不管要哪份，都给第一份样例的内容
  vi.stubGlobal('fetch', async (url: string) =>
    new Response(readFileSync(`public/reports/${url.endsWith('samples.json') ? '' : `${list[0].id}/`}${url.split('/').pop()}`)));
  expect((await loadBundle(list[0].id)).id).toBe(list[0].id);
  await expect(loadBundle(list[1].id)).rejects.toMatchObject({ kind: 'broken' });
});

it('样例没取到时，短编号说清是样例没取到，不说编号错', () => {
  render(<Home samples={[]} offline />);
  fireEvent.change(screen.getByLabelText('按编号打开检查报告'), { target: { value: list[0].id.slice(2, 10) } });
  fireEvent.click(screen.getByRole('button', { name: '打开' }));
  expect(screen.getByRole('alert').textContent).toBe('样例没取到，短编号没处找。写完整的编号，或者刷新页面再试。');
});

it('对比：没有这一对是还没比过，内容是别的一对就不打开', async () => {
  const [a, b, c] = list.map((x) => x.id);
  vi.stubGlobal('fetch', async () => new Response('', { status: 404 }));
  expect(await loadCompare(a, b)).toBeNull();
  vi.stubGlobal('fetch', async () => new Response('<!doctype html>', { headers: { 'content-type': 'text/html' } }));
  expect(await loadCompare(a, b)).toBeNull();
  vi.stubGlobal('fetch', async () => new Response(readFileSync(`public/reports/compare/${a}_${b}.json`)));
  expect((await loadCompare(a, b))!.head).toBe(b);
  await expect(loadCompare(a, c)).rejects.toMatchObject({ kind: 'broken' });
  await expect(loadCompare(b, a)).rejects.toMatchObject({ kind: 'broken' });
  vi.stubGlobal('fetch', async () => { throw new Error('断网'); });
  await expect(loadCompare(a, b)).rejects.toMatchObject({ kind: 'offline' });
});
