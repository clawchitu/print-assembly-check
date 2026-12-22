import { type ReactNode, useId, useState } from 'react';
import { type Evidence, type Remedy, detailOf } from '../model/detail';
import { whichText } from '../model/alike';
import { failText, type Issue, type Model, markOf, slight } from '../model/model';
import { Icon } from './icons';
import { StatusMark } from './StatusMark';
import './issue.css';

const REMEDY_LABEL: Record<Remedy['kind'], string> = { no_reprint: '不用重打', change_model: '改模型' };

export function Body({ parts }: { parts: { lead?: string; text: string }[] }) {
  return parts.map((p, i) => (
    <p key={i}>
      {p.lead && <b>{p.lead}</b>}
      {p.text}
    </p>
  ));
}

export interface IssueCardProps {
  model: Model;
  issue: Issue;
  open: boolean;
  onToggle: () => void;
  /** 成组的几颗里和它结果一样的，连它自己；onPick 换看另一颗 */
  same?: Issue[];
  onPick?: (i: Issue) => void;
  /** 证据下面再放什么（「复制给我的 AI」从外面传进来） */
  footer?: ReactNode;
  /** 只写最要紧的：一句原因和不用重打的办法 */
  brief?: boolean;
  /** 没查的原因上面已经写了 */
  noReason?: boolean;
}

export function IssueCard({ model, issue, open, onToggle, same = [issue], onPick, footer, brief, noReason }: IssueCardProps) {
  const id = useId();
  return (
    <section className={issue.status === 'fail' ? `issue bad${slight(issue)}` : 'issue'} data-issue={issue.id}>
      <h3>
        <button className="issue-head" aria-expanded={open} aria-controls={id} onClick={onToggle}>
          <StatusMark mark={markOf(issue)} />
          <span className="issue-title">
            {issue.category && <b className="issue-cat">{failText(issue)}</b>}
            <span className={open ? 'on' : undefined}>{issue.heading}</span>
          </span>
          {issue.action > 0 && <span className={same.length > 1 ? 'small muted' : 'small muted nowrap'}>{whichText(model, same)}</span>}
          <Icon name={open ? 'up' : 'down'} />
        </button>
      </h3>
      <div id={id} hidden={!open}>
        {open && same.length > 1 && (
          <p className="issue-same small muted">
            这几颗结果一样，现在看的是动作 {issue.action}
            {same.filter((i) => i !== issue).map((i) => (
              <button key={i.id} className="link" onClick={() => onPick?.(i)}>看动作 {i.action}</button>
            ))}
          </p>
        )}
        {open && <IssueBody model={model} issue={issue} brief={brief} footer={footer} noReason={noReason} />}
      </div>
    </section>
  );
}

/** noReason：没查的原因上面已经写了 */
export function IssueBody({ model, issue, brief, footer, noReason }: { model: Model; issue: Issue; brief?: boolean; footer?: ReactNode; noReason?: boolean }) {
  const d = detailOf(model, issue);
  const quick = d.remedies.filter((r) => r.kind === 'no_reprint');
  return (
    <div className="issue-body">
      {issue.sub && !brief && <p className="small muted">{issue.sub}</p>}
      {brief ? <p>{d.short}</p> : !noReason && <Body parts={d.body} />}
      {(brief ? quick : d.remedies).map((r, i) => (
        <div className="remedy" key={i}>
          <span className={r.kind === 'no_reprint' ? 'tag solid' : 'tag'}>{REMEDY_LABEL[r.kind]}</span>
          <p>
            {r.text}
            {r.verified !== undefined && <span className="muted small">{r.verified ? '（已验证）' : '（建议，未验证）'}</span>}
          </p>
        </div>
      ))}
      {!brief &&
        (d.noRemedy.length === 2 ? ['办法'] : d.noRemedy.map((k) => `${REMEDY_LABEL[k]}的办法`)).map((t) => (
          <p key={t} className="muted">
            引擎没给{t}
          </p>
        ))}
      {d.unknown && (!brief || quick.length > 0) && (
        <p className="unknown small">
          <StatusMark mark="unchecked" />
          <span>
            <b>还不知道的：</b>
            {d.unknown}
          </span>
        </p>
      )}
      {!brief && (d.evidence || footer) && (
        <div className="issue-foot">
          {d.evidence && <EvidenceTable e={d.evidence} />}
          {footer}
        </div>
      )}
    </div>
  );
}

function EvidenceTable({ e }: { e: Evidence }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  return (
    <div>
      <button className="evidence-head small link" aria-expanded={open} aria-controls={id} onClick={() => setOpen(!open)}>
        证据：{e.title}
        <Icon name={open ? 'up' : 'down'} />
      </button>
      <div id={id} hidden={!open} className="evidence">
        <table>
          <thead>
            <tr>
              {e.head.map((h) => (
                <th key={h} scope="col">{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {e.rows.map((r, i) => (
              <tr key={i}>
                {r.map((c, j) => (
                  <td key={j} className={c.tone}>{c.text}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
        {e.foot.map((f) => (
          <p key={f} className="small muted">{f}</p>
        ))}
      </div>
    </div>
  );
}
