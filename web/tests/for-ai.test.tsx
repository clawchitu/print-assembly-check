// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, expect, it } from 'vitest';
import { App } from '../src/App';
import { TOOLS } from '../src/pages/ForAi';
import line from '../src/pages/line.json';
import { VERSION } from '../src/pages/Setup';

afterEach(cleanup);

it('从「怎么装」点过来；三个工具各给各的，拆掉的也跟着换', () => {
  history.replaceState(null, '', '/setup');
  const { container } = render(<App />);
  fireEvent.click(screen.getByRole('button', { name: /给我的 AI 用/ }));
  expect(location.pathname).toBe('/ai');
  const pre = () => [...container.querySelectorAll('pre')].map((e) => e.textContent);
  expect(pre()).toEqual([TOOLS[0].add, 'claude mcp remove --scope user pac']);
  fireEvent.click(screen.getByRole('button', { name: 'Codex' }));
  expect(pre()).toEqual([TOOLS[1].add, 'codex mcp remove pac']);
  fireEvent.click(screen.getByRole('button', { name: 'Claude 桌面版' }));
  expect(pre()).toEqual([TOOLS[2].add]);
  expect(container.textContent).toContain('删掉贴进去的那一段');
  fireEvent.click(screen.getByRole('button', { name: '回「怎么装」' }));
  expect(location.pathname).toBe('/setup');
});

it('装的和「怎么装」那一行是同一份：参数一字不差，才不用重新下载', () => {
  const same = /uvx (--exclude-newer .+) pac serve$/.exec(line.mac)![1].replace('{wheel}', `https://assembly.haoqianglyu.com/get/print_assembly_check-${VERSION}-py3-none-any.whl`);
  const [claude, codex, desktop] = TOOLS.map((t) => t.add);
  expect(claude).toContain(`claude mcp add --scope user pac -- "$(command -v uvx)" ${same} pac-mcp`);
  expect(codex).toContain(`codex mcp add pac -- "$(command -v uvx)" ${same} pac-mcp && `);
  expect(JSON.parse(desktop).mcpServers.pac.args[1]).toContain(`; exec uvx ${same} pac-mcp`);
});
