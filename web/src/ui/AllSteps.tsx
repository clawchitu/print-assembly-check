import { useState } from 'react';
import { type Model, MARK_LABEL } from '../model/model';
import { Dialog } from './Dialog';
import { StatusMark } from './StatusMark';
import { Switch } from './Switch';

/** 带名称的完整清单，每行把类别写全 */
export function AllSteps({ model, step, onStep, onClose }: { model: Model; step: number; onStep: (n: number) => void; onClose: () => void }) {
  const [onlyBad, setOnlyBad] = useState(false);
  const list = model.steps.filter((s) => !onlyBad || (s.mark !== 'pass' && s.mark !== 'unchecked'));
  const hidden = model.steps.filter((s) => s.mark === 'unchecked').length;
  return (
    <Dialog title={model.planKnown ? `全部 ${model.steps.length} 步` : `报告里的 ${model.steps.length} 步`} onClose={onClose}>
      <div className="all-steps-tools">
        <Switch on={onlyBad} onChange={setOnlyBad}>只看有问题的</Switch>
      </div>
      <ol className="all-steps">
        {list.map((s) => (
          <li key={s.n}>
            <button className={s.n === step ? 'on' : undefined} aria-current={s.n === step ? 'step' : undefined} onClick={() => { onStep(s.n); onClose(); }}>
              <StatusMark mark={s.mark} />
              <span className="muted all-steps-n">{s.n}</span>
              <span className="all-steps-name">{s.name}</span>
              <span className={s.mark === 'pass' || s.mark === 'unchecked' ? 'muted small' : 'small bad-text'}>{MARK_LABEL[s.mark]}</span>
            </button>
          </li>
        ))}
      </ol>
      {onlyBad && hidden > 0 && <p className="all-steps-note small muted">另有 {hidden} 步未查，不代表没问题。</p>}
      {!model.planKnown && <p className="all-steps-note small muted">一共几步没写，这里没有的步骤都没查。</p>}
    </Dialog>
  );
}
