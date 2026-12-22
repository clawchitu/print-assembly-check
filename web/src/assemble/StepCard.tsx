import { type ReactNode, useRef, useState } from 'react';
import { setupPath } from '../route';
import { first, gistOf } from '../model/gist';
import { type Issue, MARK_LABEL } from '../model/model';
import { GistCard, GistMore } from '../ui/GistCard';
import { Agreed } from '../ui/Verdict';
import { Act, Basis, ByEye, type CheckCardProps, Findings, Question, Waived, Waiting, asks, whyNot } from './CheckCard';
import { type Found, MOST, airOf, withAir } from './air';
import { type OutStep, actionOf } from './ask';
import type { Link, State } from './checker';
import { type Feature, isRound } from './features';
import { doubtsOf, lacks, outcomeOf } from './outcome';
import { find, onTable, sameLine, thicker } from './mate';
import { depthNow, setDepth, waysOf } from './near';
import { type Held, type Table, byPerson, openCount, pieceOf, snap } from './table';
import { STOP, dia, mm2, spotShort } from './words';

type NameOf = (id: string) => string;
const pair = (t: Table, h: Pick<Held, 'id' | 'mates'>, i = 0) => {
  const me = pieceOf(t, h.id);
  const mine = me.features.features.find((f) => f.id === h.mates[i].mine) as Feature;
  return { me, mine: onTable(me.pose, mine), other: find(t.pieces, h.mates[i].to)! };
};

type TitleProps = { table: Table; held: Pick<Held, 'id' | 'mates' | 'off' | 'picked'>; nameOf: NameOf };
function Title({ table, held, nameOf }: TitleProps) {
  const { mine } = pair(table, held);
  const to = held.mates[0].to.instance;
  return (
    <>
      <h2>{isRound(mine) ? <>把 {nameOf(held.id)} {mine.kind === 'shaft' ? '插进' : '套到'} {nameOf(to)}</> : <>把 {nameOf(held.id)} 贴到 {nameOf(to)}</>}</h2>
      {held.off > 0.01 && <p className="bad small">第二处还差 {held.off.toFixed(2)} mm 没对准：两边的孔距不一样。</p>}
    </>
  );
}
/** 孔径轴径、同一根轴线上还有谁 */
function Sizes({ table, held, nameOf }: TitleProps) {
  const { mine, other } = pair(table, held);
  const over = thicker(mine, other);
  const more = isRound(other) ? sameLine(table.pieces, other, [held.mates[0].to, { instance: held.id, feature: mine.id }]).filter((x) => x.instance !== held.id) : [];
  return (
    <>
      {isRound(mine) && isRound(other) && (
        <p className="as-sizes">
          <span>{mine.kind === 'shaft' ? '轴' : '孔'} {dia(mine.drawn_diameter)}</span>
          <span className={over >= 0.005 ? 'bad' : undefined}>{other.kind === 'shaft' ? '轴' : '孔'} {dia(other.drawn_diameter)}{over >= 0.005 && `　${mine.kind === 'shaft' ? '比轴细' : '比孔粗'} ${over.toFixed(2)}`}</span>
        </p>
      )}
      {more.length > 0 && <p className="small muted">同一根轴线上还有：{more.map((x) => `${nameOf(x.instance)} 的${spotShort(x.feature)}`).join('、')}</p>}
      {held.picked && <p className="small">这一处认不准，是人选的。</p>}
    </>
  );
}

function Line({ done, name, children }: { done: boolean; name: string; children: ReactNode }) {
  return (
    <li className={done ? 'done' : 'todo'}>
      <span className="dot" aria-hidden="true" />
      <div><b>{name}：</b>{children}</div>
    </li>
  );
}

/** 吸上了、还没记：定了哪几样，没定的现在是什么样、怎么调 */
export function HeldCard({ table, nameOf, onChange, onMore, now: seen }: { table: Table; nameOf: NameOf; onChange: (t: Table) => void; onMore: () => void; now?: ReactNode }) {
  const h = table.held!;
  const { mine, other } = pair(table, h);
  const deep = depthNow(table);
  const round = isRound(mine) && isRound(other);
  const ways = round ? waysOf(mine, other) : [];
  const now = ways.find((w) => w.flip === h.mates[0].flip && w.far === h.far);
  const go = (w?: (typeof ways)[number]) => {
    if (!w) return;
    const next = snap(table, h.id, { ...h.mates[0], flip: w.flip }, w.far, h.picked);
    onChange(deep ? setDepth(next, deep.now) : next);
  };
  const flip = now && ways.find((w) => w.tip !== now.tip && w.into === now.into);
  const side = now && ways.find((w) => w.into !== now.into && w.tip === now.tip);
  const left = openCount(h);
  return (
    <div className="as-body">
      <Title table={table} held={h} nameOf={nameOf} />
      <Sizes table={table} held={h} nameOf={nameOf} />
      {seen}
      <ul className="as-open">
        <Line done name={round ? '轴线' : '贴平'}>定了</Line>
        {h.open.map((o) => {
          const by = o.settled_by;
          if (o.kind === 'slide') {
            const at = deep?.stops.find((s) => Math.abs(s.depth - deep.now) < 1e-6);
            return (
              <Line key={o.kind} done={by !== null} name="插多深">
                {by ? '定了' : <>现在{at ? STOP[at.kind] : `进去 ${mm2(deep!.now)} mm`}。沿轴线拖，或点一个刻度</>}
                {deep && !by && (
                  <div className="as-steps">
                    <button className="btn" aria-label="浅 0.5 毫米" onClick={() => onChange(setDepth(table, deep.now - 0.5))}>−</button>
                    <span>{mm2(deep.now)} mm</span>
                    <button className="btn" aria-label="深 0.5 毫米" onClick={() => onChange(setDepth(table, deep.now + 0.5))}>＋</button>
                    {side && <button className="link" onClick={() => go(side)}>从孔的另一头进</button>}
                  </div>
                )}
              </Line>
            );
          }
          if (o.kind === 'turn') return <Line key={o.kind} done={by !== null} name="转多少">{by === 'same_shape' ? '不用定，怎么转都一样' : by ? '定了' : '拖弧形把手，或再对上一处孔'}</Line>;
          if (o.kind === 'flip') return <Line key={o.kind} done={by !== null} name="哪头朝前">{by === 'same_shape' ? '不用定，两头一样' : <>两头都能进。{flip && <button className="link" onClick={() => go(flip)}>翻个头</button>}</>}</Line>;
          return <Line key={o.kind} done={by !== null} name="在面上挪到哪">{by ? '定了' : '在面上拖它，或再对上一处孔'}</Line>;
        })}
      </ul>
      {left > 0 && <button className="btn" onClick={onMore}>再对上一处…</button>}
      {left > 0 && <p className="as-note small">有 {left} 样是你摆的。查出来的结果只对现在摆的样子成立。</p>}
    </div>
  );
}

type Tried = Found | 'none' | 'stopped' | null;
export interface StepCardProps extends CheckCardProps {
  link: Link;
  state: State | null;
  out: OutStep | null;
  onAgain: () => void;
  onUndo?: () => void;
  /** 贴死了会撞的，试出来留多少空就不撞 */
  air?: Tried;
  /** 不查这一步了 */
  onStop?: () => void;
  onStopAir?: () => void;
  onTryAir?: () => void;
  onTable?: (t: Table) => void;
  /** 最重的那条要是「空隙小」，说的是哪两处之间 */
  leadMargin?: CheckCardProps['margin'];
}
/** 记下的一步和它的结果：外面只有几行，其余点开看 */
export function StepCard({ link, state, out, onAgain, onUndo, air = null, onTable: put = () => {}, onStop, onStopAir, onTryAir, leadMargin = null, ...p }: StepCardProps) {
  const { table, step, nameOf } = p;
  const [opened, setOpened] = useState(false);
  const [group, setGroup] = useState<Issue[] | null>(null);
  const n = byPerson(step);
  const why = whyNot(link, state, nameOf);
  const seen = state?.at === 'done' ? state.got : state?.at === 'busy' ? state.look : undefined;
  const holes = seen?.holes ?? [];
  const got = state?.at === 'done' ? state.got : null;
  const need = seen ? asks(seen.missing, holes, table, step) : null;
  const ask = seen && need && <Question need={seen.missing} holes={holes} {...p} />;
  const details = (
    <>
      {got && <Findings got={got} lead={leadMargin && outcomeOf(got).model ? gistOf(outcomeOf(got).model!, step.n).lead : []} group={group} setGroup={setGroup} mid={out && <Basis got={got} out={out} holes={holes} {...p} />} {...p} />}
      {!got && out && <Basis got={got} out={out} holes={holes} {...p} />}
      <div className="gist-side">
        <h3>其他</h3>
        {got && <ByEye got={got} {...p} />}
        {seen && !need && <Question need={seen.missing} holes={holes} {...p} />}
        <Waived got={got} {...p} />
        <Sizes table={table} held={step} nameOf={nameOf} />
        <AirRow step={step} table={table} nameOf={nameOf} onTable={put} />
        {n > 0 && <p className="small">有 {n} 样是你摆的。查出来的结果只对现在摆的样子成立。</p>}
        {got && outcomeOf(got).model && <Agreed model={outcomeOf(got).model!} size={16} />}
        {onUndo && <button className="btn" onClick={onUndo}>撤销这一步</button>}
      </div>
    </>
  );
  const shared = { opened, onOpen: setOpened, children: details };
  const card = () => {
    if (!got || why) {
      return (
        <GistCard mark="unchecked" word={MARK_LABEL.unchecked} why="" how={null} more="" open="" ask={<>
          <p>{why}</p>
          {state?.at === 'unkept' ? <a className="btn" href={setupPath()} target="_blank" rel="noreferrer">怎么装</a> : link !== 'off' && link !== 'key' && !got && <button className="btn" onClick={onAgain}>再查一次</button>}
          {ask}
        </>} {...shared} />
      );
    }
    const o = outcomeOf(got);
    const g = o.model ? gistOf(o.model, step.n, lacks(got)) : { mark: o.mark, word: MARK_LABEL.unchecked, lead: [], why: '', how: null, more: '', open: '' };
    // 猜的方向进不去、换一边能进：没有结论，可是有事要人做
    const stuck = !g.lead.length && got.other_ways?.length ? o.model?.issues.find((i) => i.step === step.n && i.check === 'path' && i.status === 'unchecked') : undefined;
    return (
      <GistCard
        {...g} {...shared} doubts={doubtsOf(o)} ask={ask} bad={got.skipped?.map((text) => ({ mark: 'unchecked', text }))}
        {...(need === 'ask' && g.mark === 'unchecked' && { word: '等你答一个问题', why: '', open: g.open && `${g.open}，有的等你答` })}
        {...(stuck && { word: '没查完', why: first(stuck.reason), how: { text: '换成走得通的方向，再查一次', tried: '' } })}
        {...(leadMargin && g.how && actionOf(table, step) === 'place' && { how: { text: `要是本来就想让它靠着 ${nameOf(leadMargin.sides[0].instance)} 定位，点下面这个。不是的话要改模型，点开看`, tried: '' } })}
        act={<Act got={got} lead={leadMargin} {...p} />}
        onMore={() => p.onIssue(o.model!.issues.find((i) => i.step === step.n && i.status === 'fail' && !g.lead.includes(i)) ?? null)}
      />
    );
  };
  return (
    <div className="as-body">
      <p className="small muted">第 {step.n} 步</p>
      <Title table={table} held={step} nameOf={nameOf} />
      {!got && !why && <Waiting s={state ?? { at: 'waiting' }} table={table} nameOf={nameOf} name={nameOf(step.id)} guess={out?.from.way === 'guess'} onStop={onStop} onStopAir={onStopAir} />}
      <AirSaid air={got && air} step={step} table={table} nameOf={nameOf} onTable={put} onTry={onTryAir} />
      {!got && !why ? <Pending ask={ask} {...shared} /> : card()}
    </div>
  );
}
/** 还在查：要问的先问，靠什么查的能先看、先改 */
function Pending({ ask, opened, onOpen, children }: { ask: ReactNode; opened: boolean; onOpen: (v: boolean) => void; children: ReactNode }) {
  return <>{ask}<GistMore opened={opened} onOpen={onOpen}>{children}</GistMore></>;
}

type AirProps = Pick<StepCardProps, 'table' | 'step' | 'nameOf'> & { onTable: (t: Table) => void };
/** 面对着面留多少空：拨、填都行。试出来的写明不是设计值，人动过就算人定的 */
function AirRow({ table, step, nameOf, onTable: put }: AirProps) {
  const way = airOf(table, step);
  const mm = step.air?.mm ?? 0;
  if (!way) return mm ? <p className="small">和 {nameOf(step.air!.at.instance)} 之间留空 {mm2(mm)} mm。上面又贴了别的件，现在改不了。</p> : null;
  const set = (x: number) => {
    const next = withAir(table, step.n, { mm: x, by: 'person' });
    // 填的和试出来的一样，也算人定的
    if (next && (next.steps[step.n - 1].air!.mm !== mm || step.air?.by === 'guess')) put(next);
  };
  return (
    <div className="as-steps as-air small">
      <span>和 {nameOf(way.at.instance)} 之间留空</span>
      <button className="btn" aria-label="少留 0.1 毫米" disabled={mm <= 0} onClick={() => set(mm - 0.1)}>−</button>
      <Mm key={mm} mm={mm} onSet={set} />
      <button className="btn" aria-label="多留 0.1 毫米" disabled={mm >= MOST} onClick={() => set(mm + 0.1)}>＋</button>
      {step.air?.by === 'guess' ? <i>试出来的最小值</i> : mm === 0 && <i>贴死</i>}
    </div>
  );
}
/** 填完按回车、点到别处都算 */
function Mm({ mm, onSet }: { mm: number; onSet: (x: number) => void }) {
  const [text, write] = useState(mm2(mm));
  const touched = useRef(false);
  const done = () => {
    const x = text.trim() === '' ? NaN : Number(text);
    if (touched.current && Number.isFinite(x)) onSet(x);
    touched.current = false;
    // 填得不对、超出范围的，照现在的数写回来
    write(mm2(Number.isFinite(x) ? Math.min(MOST, Math.max(0, x)) : mm));
  };
  return <label><input type="number" aria-label="留空多少毫米" min={0} max={MOST} step={0.01} value={text} onChange={(e) => { touched.current = true; write(e.target.value); }} onBlur={done} onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); touched.current = true; e.currentTarget.blur(); } }} />mm</label>;
}
/** 为了不撞留的空，和试过没用的，照实说 */
function AirSaid({ air, table, step, nameOf, onTable: put, onTry }: AirProps & { air: Tried; onTry?: () => void }) {
  const by = table.steps.find((s) => s.air?.by === 'guess' && s.air.for === step.n && s.air.mm > 0);
  const gap = (s: Table['steps'][number]) => `${nameOf(s.id)} 和 ${nameOf((s.air?.mm ? s.air.at : airOf(table, s)?.at ?? s.mates[0].to).instance)} 之间`;
  if (by) return <p className="as-note small">贴死会撞，{gap(by)}先留了 {mm2(by.air!.mm)} mm。这是试出来的最小值，不是设计值。{airOf(table, by) && `知道设计留多少，${by.n === step.n ? '点开细节直接填。' : `到第 ${by.n} 步的细节里直接填。`}`}</p>;
  if (air === 'none') return <p className="as-note small">试过留 0.1～0.5 mm 的空，没找到不撞的摆法。</p>;
  if (air === 'stopped') return <p className="as-note small">留一点空会不会就不撞，没试完，还不知道。{onTry && <button className="link" onClick={onTry}>再试</button>}</p>;
  if (!air) return null;
  const s = table.steps.find((x) => x.n === air.step)!;
  const next = withAir(table, air.step, { mm: air.mm, by: 'guess', for: step.n });
  return <p className="as-note small">这是贴死了才撞：{gap(s)}留 {mm2(air.mm)} mm 就不撞，是试出来的最小值，不是设计值。{next && <button className="link" onClick={() => put(next)}>这样摆</button>}</p>;
}

export function ConfirmBar({ table, shake, onKeep, onRelease }: { table: Table; shake: boolean; onKeep: () => void; onRelease: () => void }) {
  const left = openCount(table.held!);
  return (
    <div className={shake ? 'card as-confirm shake' : 'card as-confirm'} role="group" aria-label="这一步要不要">
      <div>
        <button className="btn solid" onClick={onKeep}>记成一步<kbd>回车</kbd></button>
        <button className="btn" onClick={onRelease}>不对，松开<kbd>Esc</kbd></button>
      </div>
      {left > 0 && <p className="small muted">还有 {left} 样没定</p>}
    </div>
  );
}
