import { type ReactNode, useState } from 'react';
import { alike, whichText } from '../model/alike';
import { type Issue, type Model, issuesOf } from '../model/model';
import { Icon } from './icons';
import { IssueCard } from './IssueCard';
import { StatusMark } from './StatusMark';

/** 一步里的全部条目：不通过的一条条列，未查的都写原因，通过的收起来。 */
export function IssueList({ model, step, openId, onOpen, footer }: {
  model: Model;
  step: number;
  openId: string | null;
  onOpen: (issue: Issue | null) => void;
  footer?: (issue: Issue) => ReactNode;
}) {
  const [showPass, setShowPass] = useState(false);
  const all = issuesOf(model, step);
  const bad = all.filter((i) => i.status === 'fail');
  const un = all.filter((i) => i.status === 'unchecked');
  const ok = all.filter((i) => i.status === 'pass');
  // 展开的是其中哪一颗，就写哪一颗的
  const card = (same: Issue[]) => {
    const open = same.find((x) => x.id === openId);
    const i = open ?? same[0];
    return <IssueCard key={same[0].id} model={model} issue={i} same={same} open={!!open} onToggle={() => onOpen(open ? null : i)} onPick={onOpen} footer={footer?.(i)} />;
  };
  const passOpen = showPass || ok.some((i) => i.id === openId);

  return (
    <div className="issue-list">
      {alike(model, bad).map(card)}
      {un.length > 0 && (
        <section className="group">
          <h3 className="group-head muted">
            <StatusMark mark="unchecked" />
            未查 {un.length}
          </h3>
          <p className="small muted group-note">未查的不算通过。</p>
          <ul>
            {alike(model, un).map((same) => [same[0], same] as const).map(([i, same]) => (
              <li key={i.id} className="unchecked-row" data-issue={i.id}>
                <StatusMark mark="unchecked" />
                <div className="muted">
                  <p>{i.title}</p>
                  <p className="small">没查的原因：{i.reason}</p>
                </div>
                {i.action > 0 && <span className={same.length > 1 ? 'small muted' : 'small muted nowrap'}>{whichText(model, same)}</span>}
              </li>
            ))}
          </ul>
        </section>
      )}
      {ok.length > 0 && (
        <section className="group">
          <h3>
            <button className="group-head" aria-expanded={passOpen} onClick={() => { setShowPass(!passOpen); if (passOpen && ok.some((i) => i.id === openId)) onOpen(null); }}>
              <StatusMark mark="pass" />
              通过 {ok.length}
              <span className="small link group-more">
                {passOpen ? '收起' : '展开'}
                <Icon name={passOpen ? 'up' : 'down'} />
              </span>
            </button>
          </h3>
          {passOpen ? alike(model, ok).map(card) : <p className="small muted group-note">{[...new Set(ok.map((i) => i.heading))].join('，')}</p>}
        </section>
      )}
      {!all.length && <p className="group-note muted">这一步没有检查结果。</p>}
      {model.notes.length > 0 && all.length > 0 && <Notes notes={model.notes} />}
    </div>
  );
}

function Notes({ notes }: { notes: string[] }) {
  return (
    <details className="notes small muted">
      <summary>备注 {notes.length} 条</summary>
      {notes.map((n) => (
        <p key={n}>{n}</p>
      ))}
    </details>
  );
}
