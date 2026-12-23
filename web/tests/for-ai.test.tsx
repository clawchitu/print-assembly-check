// @vitest-environment jsdom
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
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
  expect(pre()).toEqual([TOOLS[0].add, 'claude mcp remove --scope user print-assembly-check']);
  fireEvent.click(screen.getByRole('button', { name: 'Codex' }));
  expect(pre()).toEqual([TOOLS[1].add, 'codex mcp remove print-assembly-check']);
  fireEvent.click(screen.getByRole('button', { name: 'Claude 桌面版' }));
  expect(pre()).toEqual([TOOLS[2].add]);
  expect(container.textContent).toContain('删掉贴进去的那一段');
  fireEvent.click(screen.getByRole('button', { name: '回「怎么装」' }));
  expect(location.pathname).toBe('/setup');
});

it('装的和「怎么装」那一行是同一份：参数一字不差，才不用重新下载', () => {
  const same = /uvx (--exclude-newer .+) pac serve$/.exec(line.mac)![1].replace('{wheel}', `https://assembly.haoqianglyu.com/get/print_assembly_check-${VERSION}-py3-none-any.whl`);
  const [claude, codex, desktop] = TOOLS.map((t) => t.add);
  expect(claude).toContain(`claude mcp add --scope user print-assembly-check -- "$(command -v uvx)" ${same} pac-mcp`);
  expect(codex).toContain(`codex mcp add print-assembly-check -- "$(command -v uvx)" ${same} pac-mcp && `);
  expect(JSON.parse(desktop).mcpServers['print-assembly-check'].args[1]).toContain(`; exec uvx ${same} pac-mcp`);
});

it('真贴一遍：没有 uvx 就停；Codex 等的时间写在对的那一段，配置是链接的也改得到，贴两遍不会写两份', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'for ai '));
  const bin = path.join(dir, 'bin');
  fs.mkdirSync(bin);
  // 假的 codex、claude：记下说了什么，codex 像真的那样把那一段整个重写
  const put = (name: string, text: string) => fs.writeFileSync(path.join(bin, name), `#!/bin/sh\n${text}\n`, { mode: 0o755 });
  put('claude', 'echo "$@" >> "$HOME/said"');
  put('codex', 'echo "$@" >> "$HOME/said"; printf \'model = "x"\\n[mcp_servers.other]\\ncommand = "a"\\n[mcp_servers.print-assembly-check]\\ncommand = "b"\\n[z]\\nq = 1\\n\' > "$CODEX_HOME/config.toml"');
  const real = path.join(dir, 'real.toml');
  fs.writeFileSync(real, '');
  fs.symlinkSync(real, path.join(dir, 'config.toml'));
  const paste = (text: string) => execFileSync('/bin/sh', ['-c', text], { env: { HOME: dir, CODEX_HOME: dir, PATH: `${bin}:/usr/bin:/bin` }, encoding: 'utf8' });
  try {
    for (const t of TOOLS.slice(0, 2)) expect(paste(t.add)).toBe('先照「怎么装」开一次\n');
    expect(fs.existsSync(path.join(dir, 'said'))).toBe(false);
    put('uvx', '');
    for (const t of [TOOLS[0], TOOLS[1], TOOLS[1]]) paste(t.add);
    expect(fs.readFileSync(path.join(dir, 'said'), 'utf8')).toContain(`mcp add --scope user print-assembly-check -- ${bin}/uvx --exclude-newer`);
    expect(fs.readFileSync(real, 'utf8')).toBe('model = "x"\n[mcp_servers.other]\ncommand = "a"\n[mcp_servers.print-assembly-check]\nstartup_timeout_sec = 60\ntool_timeout_sec = 1800\ncommand = "b"\n[z]\nq = 1\n');
    expect(fs.lstatSync(path.join(dir, 'config.toml')).isSymbolicLink()).toBe(true);
  } finally {
    fs.rmSync(dir, { recursive: true });
  }
});
