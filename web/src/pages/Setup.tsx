// 拼自己的零件要在自己电脑上装检查程序：怎么装、装了能做什么。网站上不收零件。
import { type ReactNode, useEffect, useState } from 'react';
import { assemblePath, go, homePath } from '../route';
import './setup.css';

const REPO = 'https://github.com/clawchitu/print-assembly-check';
const GET = `git clone ${REPO}
cd print-assembly-check
uv sync
cd web && npm ci && npm run build && cd ..`;
const RUN = 'uv run pac serve';

function Lines({ children }: { children: string }) {
  const [said, say] = useState('');
  const copy = () => navigator.clipboard.writeText(children).then(() => say('复制好了'), () => say('没复制成，选中自己复制'));
  return (
    <div className="setup-lines">
      <pre tabIndex={0}><code>{children}</code></pre>
      <p><button className="btn" onClick={() => void copy()}>复制</button><span className="small muted" role="status">{said}</span></p>
    </div>
  );
}
const Out = ({ to, children }: { to: string; children: ReactNode }) => <a href={to} target="_blank" rel="noreferrer">{children}</a>;

export function Setup() {
  useEffect(() => {
    document.title = '拼自己的零件｜装配台';
    return () => {
      document.title = '装配台';
    };
  }, []);
  return (
    <main className="setup">
      <h1>拼自己的零件，要在自己电脑上装检查程序</h1>
      <p>网站不收零件，也不在网上算。装好以后，零件只留在你的电脑上：放自己的 STEP 文件，随便怎么摆，松手就查。</p>

      <h2>先要有这三样</h2>
      <ul>
        <li><Out to="https://git-scm.com/downloads">Git</Out></li>
        <li><Out to="https://docs.astral.sh/uv/getting-started/installation/">uv</Out>（它会自己准备 Python）</li>
        <li><Out to="https://nodejs.org/">Node.js</Out> 24</li>
      </ul>

      <h2>装，只要一次</h2>
      <p>在终端里运行：</p>
      <Lines>{GET}</Lines>

      <h2>以后每次用</h2>
      <p>在 print-assembly-check 文件夹里运行：</p>
      <Lines>{RUN}</Lines>
      <p>浏览器会自己打开。用完在终端里按 Ctrl+C。</p>

      <p className="muted small">在 Mac 上用过；Linux 上只跑过自动测试，Windows 没试过。程序是开源的，<Out to={REPO}>源代码在这里</Out>。</p>
      <p className="setup-acts"><button className="btn solid" onClick={() => go(assemblePath())}>先拼样例</button><button className="btn" onClick={() => go(homePath())}>回入口</button></p>
    </main>
  );
}
