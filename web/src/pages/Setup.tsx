// 拼自己的零件要在自己电脑上装检查程序：怎么装、装了能做什么。网站上不收零件。
import { type ReactNode, useEffect, useState } from 'react';
import { REPO, VERSION } from '../about';
import { aiPath, assemblePath, go, homePath } from '../route';
import { Feedback } from '../ui/Feedback';
import line from './line.json';
import './setup.css';

/** 和 GitHub 上那一版是同一个文件；放上去就不再改 */
const WHEEL = `https://assembly.haoqianglyu.com/get/print_assembly_check-${VERSION}-py3-none-any.whl`;
/**
 * 一行全包，CI 在两种电脑上照这个文件跑一遍。没有 uv 才装，PATH 只改这个终端的；
 * --exclude-newer：别的包只要那天以前的，过几年贴同一行，装到的还是试过的那些
 */
type Os = 'mac' | 'windows';
export const lineFor = (os: Os) => line[os].replace('{wheel}', WHEEL);

export function Lines({ children }: { children: string }) {
  const [said, say] = useState('');
  const copy = () => navigator.clipboard.writeText(children).then(() => say('复制好了'), () => say('没复制成，选中自己复制'));
  return (
    <div className="setup-lines">
      <pre tabIndex={0}><code>{children}</code></pre>
      <p><button className="btn" onClick={() => void copy()}>复制</button><span className="small muted" role="status">{said}</span></p>
    </div>
  );
}
export const Out = ({ to, children }: { to: string; children: ReactNode }) => <a href={to} target="_blank" rel="noreferrer">{children}</a>;

export function Setup() {
  const [os, setOs] = useState<Os>(/Windows/.test(navigator.userAgent) ? 'windows' : 'mac');
  useEffect(() => {
    document.title = '拼自己的零件｜装配台';
    return () => {
      document.title = '装配台';
    };
  }, []);
  return (
    <main className="setup">
      <h1>拼自己的零件，先在自己电脑上开检查程序</h1>
      <p>零件只留在你的电脑上，网站不收。现在是试用版，很多东西还不会查，没查的都写着「没查」。{os === 'windows' && 'Windows 只在自动测试的机器上试过。'}</p>
      <p className="setup-acts" role="group" aria-label="什么电脑">{([['mac', 'Mac'], ['windows', 'Windows']] as const).map(([id, name]) => <button key={id} className="btn" aria-pressed={os === id} onClick={() => setOs(id)}>{name}</button>)}</p>

      <h2>1. 打开终端</h2>
      <p>{os === 'mac' ? '按 ⌘ 空格，输入「终端」，回车。' : '右键「开始」，点「终端」（Windows 10 上叫「Windows PowerShell」）。'}</p>

      <h2>2. 贴这一行，回车</h2>
      <Lines key={os}>{lineFor(os)}</Lines>
      <p>这一行会装两样东西：uv（管 Python 的工具）和检查程序。别的不动。</p>
      <p><b>用过 0.1.1 的，请再贴一次换成新版，以前的结论重查一遍</b>：旧版有几种情形会误报通过。接给过 AI 的，先拆掉再接一次。</p>
      <p>第一次要下载约 190 MB，几分钟，终端里滚的英文是下载进度。以后几秒就开。浏览器会自己打开。</p>
      <p className="small muted">在国内，第一次下载可能很慢。停住了就按 Ctrl+C，换个网络再贴一次，下完的那些不用重下。</p>
      <p className="small muted">给 uv 配过国内镜像（阿里云、腾讯云、华为云）而装不上：删掉命令里的 <code>--exclude-newer</code> 和它后面的日期，再贴。</p>
      <p>没打开？把终端里最后几行复制给你的 AI。</p>
      <p>哪里不对，<Feedback />：去 GitHub 上写，要有账号。零件文件不会自动带上，要不要附由你决定。</p>

      <h2>3. 用完</h2>
      <p>在终端里按 Ctrl+C{os === 'mac' && '（是 Control，不是 ⌘）'}，或者直接关掉终端。下次还是贴这一行。</p>
      <p>想让你的 AI 自己查？<button className="link" onClick={() => go(aiPath())}>给我的 AI 用 ›</button></p>

      <details>
        <summary>想删掉</summary>
        <p>接给过 AI 的，先去「给我的 AI 用」那一页拆掉，不然它下次又会装回来。</p>
        <p>先按 Ctrl+C 关掉检查程序，别的用 uv 开着的也先关，再贴这一行。查过的报告也一起删。电脑上别的程序也用 uv 的话，它们下次要重新下载。</p>
        <Lines key={os}>{line[`${os}_remove`]}</Lines>
        <p className="small muted">还剩 uv 自己和它装的 Python，约 100 MB，别的程序也可能在用。都不要了，<Out to="https://docs.astral.sh/uv/getting-started/installation/#uninstallation">这样删</Out>。</p>
      </details>
      <p className="muted small">装好占{os === 'mac' ? ' 1.2 GB' : '约 2 GB'}。Linux 用 Mac 那一行。程序是开源的：<Out to={REPO}>源代码</Out>、<Out to={`${REPO}/releases/tag/v${VERSION}`}>这一版的说明和校验值</Out>。</p>
      <p className="setup-acts"><button className="btn solid" onClick={() => go(assemblePath())}>先拼样例</button><button className="btn" onClick={() => go(homePath())}>回入口</button></p>
    </main>
  );
}
