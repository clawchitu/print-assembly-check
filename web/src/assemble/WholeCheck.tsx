// 左栏顶上：从装配包打开的，能把包里写的步骤整套查一遍。和台上的零件、关节分开放：查的不是台上摆的。
import { go, reportPath } from '../route';
import { StatusMark } from '../ui/StatusMark';
import { keep, useKept } from '../ui/useKept';
import { Busy } from './CheckCard';
import { type Pack, useWhole } from './whole';

/** 从报告回来，回到哪一页 */
export const BACK_KEY = 'whole-back';

export function WholeCheck() {
  const [pack] = useKept<Pack | null>('whole', null);
  if (!pack) return null;
  return (
    <section className="as-whole" aria-label="装配包">
      <h2>{pack.name}</h2>
      {pack.why ? <p className="small muted">包里写的步骤查不了：{pack.why}</p> : <Of key={pack.key} pack={pack} />}
    </section>
  );
}

function Of({ pack }: { pack: Pack }) {
  const { now, start, stop } = useWhole(pack.key);
  if (now.at === 'wait') return null;
  if (now.at === 'lost') return <p className="small muted">要查包里写的步骤，把装配包重新放进来。</p>;
  if (now.at === 'gone') return <p className="small bad-text" role="alert">{now.why}</p>;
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
  const { steps, actions } = now.about;
  if (!actions) return <p className="small muted">包里没写怎么装，没有步骤可查。</p>;
  return <>
    {now.note && <p className="small" role="alert"><StatusMark mark="unchecked" size={14} /> {now.note}</p>}
    <button className="btn" onClick={start}>查装配包里的{steps ? ` ${steps} 步` : '步骤'}</button>
    <p className="small muted">要几分钟。查的是包里写的，不是台上摆的。</p>
  </>;
}
