import { type Mark, type Model, MARK_LABEL, severity, uncheckedSteps } from '../model/model';
import { agreedText, changeText } from '../model/requirements';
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
      <OtherSteps model={model} step={step} size={size} />
      <Coverage model={model} step={step} size={size} />
      {model.agreed.changes.length > 0 && (
        <details className="verdict-changes small">
          <summary>看哪里变了</summary>
          <ul>{model.agreed.changes.map((c) => <li key={c.ref}>{changeText(model, c)}</li>)}</ul>
        </details>
      )}
      {model.codeNames && <p className="verdict-names small muted">有些零件或孔在说明里没写名字，这里显示的是说明里的代号。</p>}
      {model.problems.map((p) => (
        <p key={p.part} className="verdict-problem">
          {p.text}。用到它的几项没有查。
        </p>
      ))}
    </div>
  );
}

/** 别的步骤查过、又不是全通过的，看这一步时也要提一句 */
export function OtherSteps({ model, step, size = 20 }: { model: Model; step: number; size?: number }) {
  const by = new Map<Mark, number[]>();
  for (const s of model.steps) if (s.n !== step && s.checked && s.mark !== 'pass') by.set(s.mark, [...(by.get(s.mark) ?? []), s.n]);
  if (!by.size) return null;
  return (
    <p className="tallies">
      {[...by].sort((a, b) => severity(a[0]) - severity(b[0])).map(([mark, list]) => (
        <span key={mark} className="tally">
          <StatusMark mark={mark} size={size} />第 {list.join('、')} 步{mark === 'unchecked' ? '有没查的' : ` ${MARK_LABEL[mark]}`}
        </span>
      ))}
    </p>
  );
}

/** 要求确认过没有。没锁定的和没查的一样要紧，带同一个记号，不写成灰字 */
export function Agreed({ model, size = 20 }: { model: Model; size?: number }) {
  const locked = model.agreed.state === 'locked';
  return <p className={locked ? 'verdict-base muted' : 'verdict-base'}>{!locked && <StatusMark mark="unchecked" size={size} />}<span>{agreedText(model)}</span></p>;
}

export function Coverage({ model, step, size = 20 }: { model: Model; step: number; size?: number }) {
  const rest = uncheckedSteps(model);
  // 正看着的这一步也没查时，「其余」就不对了
  const here = model.steps.some((s) => s.n === step && !s.checked);
  const said = !model.planKnown ? '一共几步没写，报告里没有的步骤都没查' : !rest ? '' : here ? `连这一步，一共 ${rest} 步未查` : `其余 ${rest} 步未查`;
  return (
    <>
      {said && <p className="verdict-rest"><StatusMark mark="unchecked" size={size} />{said}</p>}
      <Agreed model={model} size={size} />
    </>
  );
}
