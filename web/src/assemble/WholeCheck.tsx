// 左栏顶上：从装配包打开的，能把包里写的步骤整套查一遍。和台上的零件、关节分开放：查的不是台上摆的。
import { type ReactNode, useState } from 'react';
import { go, reportPath } from '../route';
import { StatusMark } from '../ui/StatusMark';
import { keep, keptNow, useKept } from '../ui/useKept';
import { Busy } from './CheckCard';
import { lostSoft } from './Soft';
import { NotDrawn } from './Unseen';
import type { BenchPart } from './useParts';
import { type Pack, useWhole } from './whole';

/** 从报告回来，回到哪一页 */
export const BACK_KEY = 'whole-back';

export function WholeCheck() {
  const [pack, setPack] = useKept<Pack | null>('whole', null);
  /** 刚说完、以前查过的：接着就查，零件不用重量，几秒的事 */
  const [again, setAgain] = useState('');
  if (!pack) return null;
  const old = lostSoft(keptNow<BenchPart[]>('parts') ?? []) && <p className="as-old small" role="note"><StatusMark mark="unchecked" size={14} /><span>这张台面是以前存的，没记下包里哪些件是软的，现在都当硬的查。把装配包重新放进来就有了。</span></p>;
  return <>{old}{pack.why ? <Box name={pack.name}><p className="small muted">包里写的步骤查不了：{pack.why}</p></Box> : <Of key={pack.key} pack={pack} ask={again === pack.key} onSaid={(key, had) => { if (had) setAgain(key); setPack({ ...pack, key }); }} />}</>;
}
const Box = ({ name, children }: { name: string; children: ReactNode }) => <section className="as-whole" aria-label="装配包"><h2>{name}</h2>{children}</section>;

function Of({ pack, ask, onSaid }: { pack: Pack; ask: boolean; onSaid: (key: string, had: boolean) => void }) {
  const all = useWhole(pack.key, ask);
  const { now } = all;
  // 包里没写怎么装的（只摆着、会动的），没有步骤可查，不占地方
  return now.at === 'wait' || (now.at === 'ready' && !now.about.actions) ? null : <Box name={pack.name}><Told {...all} />{(now.at === 'ready' || now.at === 'done') && <NotDrawn about={now.about} pack={pack} cables={now.at === 'done' ? now.cables : []} onSaid={(key) => onSaid(key, now.at === 'done')} />}</Box>;
}
function Told({ now, start, stop, retry }: ReturnType<typeof useWhole>) {
  if (now.at === 'lost') return <p className="small muted">要查包里写的步骤，把装配包重新放进来。</p>;
  if (now.at === 'gone') return <p className="as-row small"><span className="bad-text" role="alert">{now.why}</span><button className="btn" onClick={retry}>再试一次</button></p>;
  if (now.at === 'busy') {
    const { at, of } = now.job;
    return <p className="as-row small"><Busy size={14} /><span>{at ? `查到第 ${at} 步，共 ${of} 步` : now.job.status === 'queued' ? '排着队' : '正在读零件'}</span><button className="btn" onClick={stop}>停</button></p>;
  }
  if (now.at === 'done') {
    return (
      <div role="status">
        <p className="small">{now.fresh ? '查完了' : `上次查的：${now.when}`}</p>
        <p className="as-row small"><span>{now.says}</span><button className="btn" onClick={() => { keep(BACK_KEY, location.pathname); go(reportPath(now.id)); }}>看报告</button></p>
      </div>
    );
  }
  if (now.at === 'wait') return null;
  const { steps } = now.about;
  return <>
    {now.note && <p className="small" role="alert"><StatusMark mark="unchecked" size={14} /> {now.note}</p>}
    <button className="btn" onClick={start}>查装配包里的{steps ? ` ${steps} 步` : '步骤'}</button>
    <p className="small muted">要几分钟。查的是包里写的，不是台上摆的。</p>
  </>;
}
