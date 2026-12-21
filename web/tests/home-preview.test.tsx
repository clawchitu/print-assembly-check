// @vitest-environment jsdom
import { readFileSync } from 'node:fs';
import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';

const seen: any[] = [];
vi.mock('../src/pages/Stage', () => ({ default: (p: any) => (seen.push(p), null) }));
vi.mock('../src/pages/useLayout', () => ({ useNarrow: () => false, useWide: () => true, useRect: () => ({ width: 1600, height: 900, top: 0, bottom: 900 }) }));
import { Home } from '../src/pages/Home';

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it('首页的 3D 不剖，下面的说明也不说剖开', async () => {
  vi.stubGlobal('fetch', async (url: string) => new Response(readFileSync(`public/${url.slice(url.indexOf('reports/'))}`)));
  render(<Home samples={JSON.parse(readFileSync('public/reports/samples.json', 'utf8'))} offline={false} />);
  expect((await screen.findByText(/装完的样子/)).textContent).toBe('原样　第 14 步装完的样子');
  await vi.waitFor(() => expect(seen.length).toBeGreaterThan(0));
  expect(seen.every((p) => p.section === false)).toBe(true);
});
