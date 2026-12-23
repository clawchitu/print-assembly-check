// 给我的 AI 用：把检查程序接到 Claude Code、Codex、Claude 桌面版（MCP）。命令只有 Mac 的，Windows 没试过，不给。
import { useEffect, useState } from 'react';
import { go, setupPath } from '../route';
import { lineFor, Lines, Out, REPO } from './Setup';
import './setup.css';

/** 和「怎么装」那一行里的一字不差：装的是同一份，AI 再开就不用重新下载 */
const UVX = /uvx (--exclude-newer .+) pac serve$/.exec(lineFor('mac'))![1];
const FIND = 'export PATH="$HOME/.local/bin:$PATH"; ';
// 重贴一次是换成新的，不会接两份。--scope user：在哪个文件夹里开都有
// Codex 等一次检查只等 60 秒，整套要查几分钟；codex mcp add 没有这个选项，写进它刚写的那一段里
export const TOOLS = [
  {
    name: 'Claude Code',
    add: `${FIND}claude mcp remove --scope user pac >/dev/null 2>&1; claude mcp add --scope user pac -- "$(command -v uvx)" ${UVX} pac-mcp`,
    remove: 'claude mcp remove --scope user pac',
  },
  {
    name: 'Codex',
    add: `${FIND}codex mcp add pac -- "$(command -v uvx)" ${UVX} pac-mcp && perl -i -pe '$_ .= "startup_timeout_sec = 60\\ntool_timeout_sec = 1800\\n" if /^\\[mcp_servers\\.pac\\]/' "\${CODEX_HOME:-$HOME/.codex}/config.toml"`,
    remove: 'codex mcp remove pac',
  },
  // 桌面版开的程序没有终端里的 PATH，也不认配置里的 $HOME，所以借 sh 找 uvx
  {
    name: 'Claude 桌面版',
    add: JSON.stringify({ mcpServers: { pac: { command: '/bin/sh', args: ['-c', `PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"; exec uvx ${UVX} pac-mcp`] } } }, null, 2),
    remove: null,
  },
] as const;

export function ForAi() {
  const [at, setAt] = useState(0);
  useEffect(() => {
    document.title = '给我的 AI 用｜装配台';
    return () => {
      document.title = '装配台';
    };
  }, []);
  const tool = TOOLS[at];
  return (
    <main className="setup">
      <h1>让你的 AI 自己查</h1>
      <p>接上以后，AI 能自己查一套装配、看哪里会转、查一段动作、读报告、比两份报告。</p>
      <p>经检查程序，它能看能查，改不了限位和要求，也不能替你点「看过了」、替你确认要求。AI 工具自己能不能动你电脑上的文件，在那个工具里设，我们管不着。</p>
      <p>查的时候，零件文件不出这台电脑。AI 看到的结果、尺寸和零件名，会发给你用的那家 AI 公司。</p>
      <p>现在是试用版，只给 Mac 的。Windows 上没试过，先不给。</p>

      <h2>1. 先照「<button className="link" onClick={() => go(setupPath())}>怎么装</button>」开过一次检查程序</h2>

      <h2>2. 接上</h2>
      <p className="setup-acts" role="group" aria-label="哪个 AI 工具">{TOOLS.map((t, i) => <button key={t.name} className="btn" aria-pressed={i === at} onClick={() => setAt(i)}>{t.name}</button>)}</p>
      {tool.remove
        ? <p>在终端里贴这一行，回车。{tool.name === 'Codex' && '它会在 Codex 的配置里加一项，并把它等的时间调长：整套要查几分钟，它默认只等 60 秒。'}</p>
        : <>
          <p>菜单栏点 Claude，再点「Settings…」，左边「Developer」，「Edit Config」。打开那个文件，贴进这一段，存。</p>
          <p>里面已经有东西：把这一段和里面原有的一起发给 AI，让它合好。</p>
        </>}
      <Lines key={tool.name}>{tool.add}</Lines>
      {tool.name === 'Codex' && <p>第一次用，Codex 会问你准不准，点准。</p>}
      {tool.remove ? <p>在 Mac 上用 {tool.name} 真查过一步。</p> : <p>退出 Claude 再开。还没在桌面版里真试过，只在终端里照这一段开起来查过一步。</p>}

      <h2>3. 跟 AI 说</h2>
      <p>给它一个装配包文件夹：零件的 STEP 文件，加一个 assembly.json。</p>
      <p>例：「查一下〔文件夹〕这套装配，哪里装不上。」</p>
      <p>没有 assembly.json：让 AI 照<Out to={`${REPO}/blob/main/docs/assembly-format.md`}>格式说明</Out>写一个。AI 写的要求没人确认过，报告上会写着。</p>

      <details key={at}>
        <summary>想拆掉</summary>
        {tool.remove ? <Lines>{tool.remove}</Lines> : <p>删掉贴进去的那一段，再重开 Claude。</p>}
      </details>
      <p className="setup-acts"><button className="btn" onClick={() => go(setupPath())}>回「怎么装」</button></p>
    </main>
  );
}
