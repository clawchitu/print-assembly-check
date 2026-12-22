import { type Model, partLabel, issuesOf, unseenActions } from '../model/model';
import { sizeField } from '../model/words';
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
        {(bad || un) && <p className="small muted">第 {step} 步整体{[bad && `仍是不通过：${bad}`, un && `还有没查的：${un}`].filter(Boolean).join('；')}。</p>}
      </div>
    </div>
  );
}

/** 引擎只按画的样子查：旁边的件位置靠估的尺寸定，或者尺寸还没和模型核对过。结论打了折扣，要说出来 */
export function ActionCaveat({ model, step, action }: { model: Model; step: number; action: number }) {
  const id = model.actions.find((x) => x.step === step && x.n === action)?.raw.id;
  const a = id === undefined ? undefined : model.bundle.report.actions?.[id];
  const drawn = a?.as_drawn ?? [];
  // 字段一样的件写在一起
  const by = new Map<string, string[]>();
  for (const [p, keys] of Object.entries(a?.not_compared ?? {})) {
    const what = keys.map(sizeField).join('、');
    by.set(what, [...(by.get(what) ?? []), partLabel(model.bundle, p)]);
  }
  if (!drawn.length && !by.size) return null;
  return (
    <details className="caveat small muted">
      <summary>这个动作只按画的样子查，有 {drawn.length + by.size} 处还没定准</summary>
      {drawn.map((d) => (
        <p key={d.id}>{d.label}：画的是 {d.value} mm{d.range ? `，实际可能是 ${d.range[0]}～${d.range[1]} mm` : '，可能差多少没写'}。</p>
      ))}
      {[...by].map(([what, who]) => (
        <p key={what}>{who.join('、')}：{what}还没和模型核对。</p>
      ))}
    </details>
  );
}
