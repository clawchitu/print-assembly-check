import { useMemo, useState } from 'react';
import { type Model, MARK_LABEL, slightMark } from '../model/model';
import { type Kind, KIND_LABEL, KIND_MARK, countKinds, overviewOf, worstFirst } from '../model/overview';
import { Dialog } from './Dialog';
import { StatusMark } from './StatusMark';
import { Tallies } from './Verdict';
import './steps.css';

export const stepsTitle = (m: Model) => (m.planKnown ? `全部 ${m.steps.length} 步` : `报告里的 ${m.steps.length} 步`);

/** 每步一行：结果、一句原因、各有几条。上面几种点一下，只看那一种 */
export function StepTable({ model, step, onStep }: { model: Model; step: number | null; onStep: (n: number) => void }) {
  const [only, setOnly] = useState<Kind | null>(null);
  const rows = useMemo(() => overviewOf(model), [model]);
  const counts = useMemo(() => countKinds(rows), [rows]);
  const list = useMemo(() => worstFirst(rows), [rows]).filter((r) => !only || r.kind === only);
  const open = rows.filter((r) => KIND_MARK[r.kind] === 'unchecked').length;
  return (
    <>
      <div className="step-kinds" role="group" aria-label="只看哪一种">
        {counts.map(({ kind }) => (
          <button key={kind} aria-pressed={only === kind} onClick={() => setOnly(only === kind ? null : kind)}>
            <StatusMark mark={KIND_MARK[kind]} />
            {KIND_LABEL[kind]}
          </button>
        ))}
      </div>
      {only && KIND_MARK[only] !== 'unchecked' && open > 0 && <p className="all-steps-note small muted">另有 {open} 步没查或没查完，不代表没问题。</p>}
      <ol className="all-steps">
        {list.map(({ step: s, kind, why, share, tally }) => (
          <li key={s.n}>
            <button className={s.n === step ? 'on' : undefined} data-kind={kind} aria-current={s.n === step ? 'step' : undefined} onClick={() => onStep(s.n)}>
              <StatusMark mark={s.mark} />
              <span className="all-steps-n muted">{s.n}</span>
              <span className="all-steps-name">{s.name}</span>
              <span className={kind === 'fail' || kind === 'small' ? `small bad-text${slightMark(s.mark)}` : 'muted small'}>{kind === 'fail' || kind === 'small' ? MARK_LABEL[s.mark] : kind === 'rest' ? KIND_LABEL.gap : KIND_LABEL[kind]}</span>
              <span className="all-steps-why small">{why}</span>
              {(share || tally.length > 1) && (
                <span className="all-steps-sum small muted">
                  {share && <span>{share}</span>}
                  {tally.length > 1 && <Tallies list={tally} size={12} />}
                </span>
              )}
            </button>
          </li>
        ))}
      </ol>
      {!model.planKnown && <p className="all-steps-note small muted">一共几步没写，这里没有的步骤都没查。</p>}
    </>
  );
}

export function AllSteps({ model, step, onStep, onClose }: { model: Model; step: number; onStep: (n: number) => void; onClose: () => void }) {
  return (
    <Dialog title={stepsTitle(model)} onClose={onClose}>
      <StepTable model={model} step={step} onStep={(n) => { onStep(n); onClose(); }} />
    </Dialog>
  );
}
