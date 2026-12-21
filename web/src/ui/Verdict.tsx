import { type Model, MARK_LABEL, uncheckedSteps } from '../model/model';
import { type Tally, headline, tally } from '../model/verdict';
import { StatusMark } from './StatusMark';
import './verdict.css';

export function Tallies({ list, unit = '', size = 20 }: { list: Tally[]; unit?: string; size?: number }) {
  return (
    <span className="tallies">
      {list.map((t) => (
        <span key={t.mark} className={t.mark === 'unchecked' ? 'tally muted' : 'tally'}>
          <StatusMark mark={t.mark} size={size} />
          {MARK_LABEL[t.mark]} {t.n}
          {unit}
        </span>
      ))}
    </span>
  );
}

/** 一句结论 + 按类拆开的数 + 其余几步没查。两段一样大：没查的和查出来的一样要紧。 */
export function Verdict({ model, step, size = 20, showStep = true }: { model: Model; step: number; size?: number; showStep?: boolean }) {
  return (
    <div className="verdict">
      <p className="verdict-line">
        {showStep && <b>第 {step} 步</b>}
        <span>{headline(model, step)}</span>
      </p>
      <Tallies list={tally(model, step)} size={size} />
      <Coverage model={model} size={size} />
      {model.problems.map((p) => (
        <p key={p.part} className="verdict-problem">
          {p.text}。用到它的几项没有查。
        </p>
      ))}
    </div>
  );
}

export function Coverage({ model, size = 20 }: { model: Model; size?: number }) {
  const rest = uncheckedSteps(model);
  if (model.planKnown && !rest) return null;
  return (
    <p className="verdict-rest">
      <StatusMark mark="unchecked" size={size} />
      {model.planKnown ? `其余 ${rest} 步未查` : '一共几步没写，这里没列的都没查'}
    </p>
  );
}
