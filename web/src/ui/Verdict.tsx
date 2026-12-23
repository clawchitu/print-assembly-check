import { gistOf, othersText } from '../model/gist';
import { ITEM_LABEL, type Mark, type Model, MARK_LABEL, issuesOf, severity, uncheckedSteps } from '../model/model';
import { agreedShort, agreedText, changeText, unseenText } from '../model/requirements';
import { KIND_LABEL, KIND_MARK, countKinds, overviewOf } from '../model/overview';
import { type Tally, topLine } from '../model/verdict';
import { StatusMark } from './StatusMark';
import './verdict.css';

/** unit：数的是步，不是一条一条的 */
export function Tallies({ list, unit = '', size = 20 }: { list: Tally[]; unit?: string; size?: number }) {
  return (
    <span className="tallies">
      {list.map((t) => (
        <span key={t.mark} className={t.mark === 'unchecked' ? 'tally muted' : 'tally'}>
          <StatusMark mark={t.mark} size={size} />
          {t.label ?? (t.mark === 'pass' && !unit ? ITEM_LABEL.pass : MARK_LABEL[t.mark])} {t.n}
          {unit}
        </span>
      ))}
    </span>
  );
}

/** 资料有错的样例：写在结论前面，别让人照着去改零件 */
export function Fixing({ text, size = 20 }: { text: string; size?: number }) {
  return text ? <p className="verdict-fixing" role="note"><StatusMark mark="unchecked" size={size} />{text}</p> : null;
}

/** 顶上两行：这一步怎么样；没查的有多少，别的步骤怎么样。按类拆开的数、要求有没有人确认过，在右边的细节里 */
export function Verdict({ model, step, size = 20 }: { model: Model; step: number; size?: number }) {
  const { mark, open } = gistOf(model, step);
  const all = issuesOf(model, step).length > 0;
  const rest = [all && open && `这一步${open}`, othersText(model, step)].filter(Boolean).join(' · ');
  // 只有真的整套都没问题才不多说：一共几步没写的，不知道还差什么
  const bare = model.planKnown && mark === 'pass' && model.steps.every((s) => s.mark === 'pass');
  return (
    <div className="verdict">
      <Fixing text={model.fixing} size={size} />
      <p className="verdict-line">
        <b>第 {step} 步</b>
        <span>{topLine(model, step)}</span>
      </p>
      {rest && !bare && <p className="verdict-rest small">{(open || model.steps.some((s) => s.n !== step && s.mark === 'unchecked') || !model.planKnown) && <StatusMark mark="unchecked" size={16} />}{rest}</p>}
      {/* 确认过又改了的、记录坏了的，和从来没确认过不一样：不收 */}
      {(model.agreed.state === 'changed' || model.agreed.state === 'invalid') && <Agreed model={model} size={size} />}
      <Caveats model={model} />
    </div>
  );
}

/** 整套的结论：每种结果各几步。except：正看着的那一步，不算在里面 */
export function Whole({ model, except, size = 20 }: { model: Model; except?: number; size?: number }) {
  const rows = overviewOf(model).filter((r) => r.step.n !== except);
  return (
    <>
      <p className="tallies verdict-whole">
        <span className={except === undefined ? 'verdict-of' : undefined}>{except === undefined ? (model.planKnown ? `整套 ${rows.length} 步：` : `报告里的 ${rows.length} 步：`) : `其余 ${rows.length} 步：`}</span>
        {countKinds(rows).map(({ kind, n }) => (
          <span key={kind} className={KIND_MARK[kind] === 'unchecked' ? 'tally muted' : 'tally'}>
            <StatusMark mark={KIND_MARK[kind]} size={size} />
            {KIND_LABEL[kind]} {n}
          </span>
        ))}
      </p>
      {!model.planKnown && <p className="verdict-rest"><StatusMark mark="unchecked" size={size} />一共几步没写，报告里没有的步骤都没查</p>}
      <Agreed model={model} size={size} />
    </>
  );
}

/** 整份报告的结论，不说哪一步 */
export function WholeVerdict({ model, size = 20 }: { model: Model; size?: number }) {
  return (
    <div className="verdict">
      <Fixing text={model.fixing} size={size} />
      <Whole model={model} size={size} />
      {unseenText(model) && <p className="verdict-rest"><StatusMark mark="unchecked" size={size} />{unseenText(model)}</p>}
      <Caveats model={model} />
    </div>
  );
}

function Caveats({ model }: { model: Model }) {
  return (
    <>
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
    </>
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

/** 要求确认过没有。没锁定的和没查的一样要紧，带同一个记号，不写成灰字。平时只有一行短的，点开看全文 */
export function Agreed({ model, size = 20 }: { model: Model; size?: number }) {
  const locked = model.agreed.state === 'locked';
  return (
    <details className={locked ? 'verdict-base muted' : 'verdict-base'}>
      <summary>{!locked && <StatusMark mark="unchecked" size={size} />}{agreedShort(model)}</summary>
      <p>{agreedText(model)}。</p>
    </details>
  );
}

export function Coverage({ model, step, size = 20 }: { model: Model; step: number; size?: number }) {
  const rest = uncheckedSteps(model);
  // 正看着的这一步也没查时，「其余」就不对了
  const here = model.steps.some((s) => s.n === step && !s.checked);
  const said = !model.planKnown ? '一共几步没写，报告里没有的步骤都没查' : !rest ? '' : here ? `连这一步，一共 ${rest} 步没查` : `其余 ${rest} 步没查`;
  return (
    <>
      {said && <p className="verdict-rest"><StatusMark mark="unchecked" size={size} />{said}</p>}
      <Agreed model={model} size={size} />
    </>
  );
}
