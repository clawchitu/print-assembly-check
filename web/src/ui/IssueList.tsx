import { type ReactNode, useState } from 'react';
import { alike, whichText } from '../model/alike';
import { type Issue, type Model, issuesOf } from '../model/model';
import { byReason } from '../model/unchecked';
import { Icon } from './icons';
import { IssueBody, IssueCard } from './IssueCard';
import { StatusMark } from './StatusMark';

/** 一步里的全部条目：不通过的一条条列，没查的原因一样的合成一行，没问题的收起来。 */
export function IssueList({ model, step, openId, group = null, onOpen, onGroup, footer, mid }: {
  model: Model;
  step: number;
  openId: string | null;
  /** 选中的一组没查的 */
  group?: Issue[] | null;
  onOpen: (issue: Issue | null) => void;
  onGroup: (issues: Issue[] | null) => void;
  footer?: (issue: Issue) => ReactNode;
  /** 没查的和没问题的中间插什么 */
  mid?: ReactNode;
}) {
  const [showPass, setShowPass] = useState(false);
  const all = issuesOf(model, step);
  const bad = all.filter((i) => i.status === 'fail');
  const un = all.filter((i) => i.status === 'unchecked');
  const ok = all.filter((i) => i.status === 'pass');
  // 展开的是其中哪一颗，就写哪一颗的
  const card = (same: Issue[], noReason = false) => {
    const open = same.find((x) => x.id === openId);
    const i = open ?? same[0];
    return <IssueCard key={same[0].id} model={model} issue={i} same={same} open={!!open} onToggle={() => onOpen(open ? null : i)} onPick={onOpen} footer={footer?.(i)} noReason={noReason} />;
  };
  const passOpen = showPass || ok.some((i) => i.id === openId);

  return (
    <div className="issue-list">
      {alike(model, bad).map((s) => card(s))}
      {un.length > 0 && (
        <section className="group">
          <h3 className="group-head muted">
            <StatusMark mark="unchecked" />
            没查的 {un.length} 项
          </h3>
          <p className="small muted group-note">没查不等于没问题。点一行，在 3D 里看说的是哪个件。</p>
          <ul>
            {byReason(model, un).map((r) => {
              const single = r.issues.length === 1 ? r.issues[0] : null;
              const open = single ? single.id === openId : r.issues.some((i) => i.id === openId) || (!!group && group.length === r.issues.length && group[0].id === r.issues[0].id);
              return (
                <li key={r.issues[0].id} className="unchecked-row" data-issue={r.issues[0].id}>
                  <button className="unchecked-head muted" aria-expanded={open} onClick={() => (single ? onOpen(open ? null : single) : onGroup(open ? null : r.issues))}>
                    <StatusMark mark="unchecked" />
                    <span>
                      <span className={open ? 'on' : undefined}>{[...new Set(r.issues.map((i) => i.heading))].join('、')}</span>
                      <span className="small">为什么没查：{r.text}</span>
                    </span>
                    <span className={single ? 'small nowrap' : 'small'}>{single ? single.action > 0 && whichText(model, [single]) : `${r.issues.length} 条`}</span>
                    <Icon name={open ? 'up' : 'down'} />
                  </button>
                  {open && single && <IssueBody model={model} issue={single} footer={footer?.(single)} noReason />}
                  {open && !single && <div className="unchecked-each">{alike(model, r.issues).map((s) => card(s, r.issues.every((i) => i.reason === r.text)))}</div>}
                </li>
              );
            })}
          </ul>
        </section>
      )}
      {mid}
      {ok.length > 0 && (
        <section className="group">
          <h3>
            <button className="group-head" aria-expanded={passOpen} onClick={() => { setShowPass(!passOpen); if (passOpen && ok.some((i) => i.id === openId)) onOpen(null); }}>
              <StatusMark mark="pass" />
              没问题的 {ok.length} 项
              <span className="small link group-more">
                {passOpen ? '收起' : '展开'}
                <Icon name={passOpen ? 'up' : 'down'} />
              </span>
            </button>
          </h3>
          {passOpen ? alike(model, ok).map((s) => card(s)) : <p className="small muted group-note">{[...new Set(ok.map((i) => i.heading))].join('，')}</p>}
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
