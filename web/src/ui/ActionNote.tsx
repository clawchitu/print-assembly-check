import { type Model, issuesOf, unseenActions } from '../model/model';
import { StatusMark } from './StatusMark';

/** 选中的动作自己通过时说一声，同时说清这一步别的动作怎么样 */
export function ActionNote({ model, step, action }: { model: Model; step: number; action: number }) {
  const a = model.actions.find((x) => x.step === step && x.n === action);
  if (a?.status !== 'pass') return null;
  const all = issuesOf(model, step);
  const own = all.filter((i) => i.action === action);
  const count = (s: string) => {
    const by = new Map<number, number>();
    for (const i of all) if (i.action !== action && i.status === s) by.set(i.action, (by.get(i.action) ?? 0) + 1);
    return [...by].sort((x, y) => x[0] - y[0]).map(([n, k]) => `${n ? `动作 ${n} ` : ''}还有 ${k} 条`).join('，');
  };
  const bad = count('fail');
  const gaps = unseenActions(model, step).filter((n) => n !== action);
  const un = [count('unchecked') && `${count('unchecked')}未查`, gaps.length ? `动作 ${gaps.join('、')} 没查` : ''].filter(Boolean).join('，');
  return (
    <div className="action-note">
      <StatusMark mark="pass" />
      <div>
        <p className="small muted">动作 {action}　{a.raw.title}</p>
        <p><b>这个动作通过</b></p>
        {own.map((i) => (
          <p key={i.id}><b>{i.heading}：</b>{i.summary}</p>
        ))}
        {(bad || un) && <p className="small muted">第 {step} 步整体{[bad && `仍是不通过：${bad}`, un && `还没查全：${un}`].filter(Boolean).join('；')}。</p>}
      </div>
    </div>
  );
}
