import { type ReactNode, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { GROUPS, GROUP_LABEL, type Pair, compareCoverage, comparePairs, incomparable, pairText, requirementChanges, requirementNotice, versionName } from '../model/compare';
import { CATEGORY_LABEL, type Issue, type Mark, type Model, markOf, spaced, worst, unseenActions } from '../model/model';
import { buildScene } from '../model/scene';
import { agreedText } from '../model/requirements';
import { headline, tally } from '../model/verdict';
import { comparePath, go, reportPath } from '../route';
import type { Viewer } from '../three/viewer';
import { IssueBody } from '../ui/IssueCard';
import { type Stop, Sheet } from '../ui/Sheet';
import { StatusMark } from '../ui/StatusMark';
import { Switch } from '../ui/Switch';
import { Agreed, Tallies } from '../ui/Verdict';
import { Icon } from '../ui/icons';
import { Notice } from './Notice';
import { Stage3D } from './Stage3D';
import { useNarrow, useRect } from './useLayout';
import '../ui/controls.css';
import '../ui/issue.css';
import './bench.css';
import './compare.css';

type Side = 'left' | 'right';
const PANE_MIN = 420;
const SIDE_W = 380;

export function Compare({ left, right, issueId, issueFooter }: { left: Model; right: Model; issueId: string | null; issueFooter?: (m: Model, i: Issue) => ReactNode }) {
  const why = incomparable(left, right);
  // 两份报告写的是同一个版本名时，名字分不出谁是谁，改按左右叫
  const named = useMemo(() => {
    const twins = left.version === right.version;
    return { left: twins ? { ...left, versionKnown: false } : left, right: twins ? { ...right, versionKnown: false } : right };
  }, [left, right]);
  if (why) {
    return (
      <Notice title="这两版不能对比">
        <p>{why}</p>
        <p className="notice-links">
          {(['left', 'right'] as const).map((s) => {
            const m = s === 'left' ? left : right;
            return <a key={s} href={reportPath(m.id)} onClick={(e) => { e.preventDefault(); go(reportPath(m.id)); }}>只看 {versionName(m, s)}</a>;
          })}
        </p>
      </Notice>
    );
  }
  return <Both {...named} issueId={issueId} issueFooter={issueFooter} />;
}

function Both({ left, right, issueId, issueFooter }: { left: Model; right: Model; issueId: string | null; issueFooter?: (m: Model, i: Issue) => ReactNode }) {
  const narrow = useNarrow();
  const root = useRef<HTMLElement>(null);
  const head = useRef<HTMLElement>(null);
  const r = useRect(root);
  const h = useRect(head);
  const two = !narrow && (r.width - SIDE_W) / 2 >= PANE_MIN;

  const cover = useMemo(() => compareCoverage(left, right), [left, right]);
  const wanted = issueId ? (right.issues.find((i) => i.id === issueId) ?? left.issues.find((i) => i.id === issueId)) : undefined;
  const [step, setStep] = useState(() => wanted?.step ?? worstStep(left, right, cover.steps));
  const pairs = useMemo(() => {
    const at = (p: Pair) => GROUPS.indexOf(p.group);
    return comparePairs(left, right, step).sort((a, b) => at(a) - at(b));
  }, [left, right, step]);
  const [openId, setOpenId] = useState<string | null>(wanted?.id ?? null);
  const pair = pairs.find((p) => p.id === openId) ?? pairs[0];
  const [side, setSide] = useState<Side>(pair?.group === 'solved' ? 'left' : 'right');
  const [nudge, setNudge] = useState(0);
  const [section, setSection] = useState(true);
  const [linked, setLinked] = useState(true);
  const [stop, setStop] = useState<Stop>('half');

  useEffect(() => {
    if (openId) go(comparePath(left.id, right.id, openId), true);
  }, [left.id, right.id, openId]);
  useEffect(() => {
    if (wanted) {
      setOpenId(wanted.id);
      setStep(wanted.step);
    }
  }, [wanted]);

  const pick = (p: Pair) => {
    // 解决了的，先看原来哪里不对，再点一次看现在；别的看新的那版
    const again = p.id === pair?.id && openId !== null;
    setSide(p.group === 'solved' || p.group === 'changed' ? (again && side === 'left' ? 'right' : 'left') : 'right');
    setOpenId(p.id);
    setNudge((n) => n + 1);
  };

  const changes = useMemo(() => requirementChanges(left, right), [left, right]);
  const notice = requirementNotice(changes, pairs);
  const model = (s: Side) => (s === 'left' ? left : right);
  // 两版的动作数可能不同，各用各的序号；一边没有这一项时，找它自己的同一个动作
  const actionIn = (m: Model, own?: Issue | null) => own?.action || m.actions.find((a) => a.raw.id === pair?.show.raw.step)?.n || 0;
  const [foundL, foundR] = [actionIn(left, pair?.left), actionIn(right, pair?.right)];
  const [actL, actR] = [foundL || 1, foundR || 1];
  const scenes = useMemo(
    () => ({ left: buildScene(left, step, actL, pair?.left ?? null), right: buildScene(right, step, actR, pair?.right ?? null) }),
    [left, right, step, actL, actR, pair],
  );
  // 一起转的时候，零件多的那边取景，另一边跟着
  const lead: Side = scenes.left.parts.length > scenes.right.parts.length ? 'left' : 'right';

  const [viewers, setViewers] = useState<Partial<Record<Side, Viewer>>>({});
  const ready = { left: useCallback((v: Viewer) => setViewers((o) => ({ ...o, left: v })), []), right: useCallback((v: Viewer) => setViewers((o) => ({ ...o, right: v })), []) };
  const { left: vl, right: vr } = viewers;
  useEffect(() => {
    if (!two || !linked || !vl || !vr) return;
    const [a, b] = lead === 'left' ? [vl, vr] : [vr, vl];
    b.follow(a.view);
    const off = [a.onView((v) => b.follow(v)), b.onView((v) => a.follow(v))];
    return () => off.forEach((f) => f());
  }, [two, linked, vl, vr, lead]);

  const stops = useMemo(() => {
    const low = 96;
    return { low, half: Math.max(low, Math.min(Math.round(r.height * 0.4), Math.round(r.height * 0.6) - Math.round(h.height))), full: Math.round(r.height - 56) };
  }, [r.height, h.height]);

  const stage = (s: Side, insets: { top: number; right: number; bottom: number; left: number }, key: string) => {
    const scene = scenes[s];
    const m = model(s);
    return (
      <>
        <Stage3D
          scene={scene} section={section} insets={insets} viewKey={key}
          closeUp={narrow ? 1.9 : 1}
          still={two && linked && s !== lead}
          onReady={ready[s]}
          label={`${versionName(m, s)} 第 ${step} 步的 3D 画面${section ? '，沿销轴剖开' : ''}`}
        />
        {!scene.parts.length && (
          <div className="stage-empty muted" style={insets}><p>{spaced(versionName(m, s))}这一步没有模型。</p></div>
        )}
        {scene.parts.length > 0 && pair && !(s === 'left' ? foundL : foundR) && (
          <p className="stage-missing small" style={{ left: insets.left, bottom: insets.bottom + 8 }}>{spaced(versionName(m, s))}没有这个动作，画的是这一步的动作 1</p>
        )}
      </>
    );
  };

  const list = (
    <div className="pairs">
      {changes.length > 0 && (
        <section className="group">
          {/* 手机半开时要先看到新冒出来的，这里只占一行，点开看全 */}
          <details className="req" open={!narrow}>
            <summary className="group-head"><Icon name="warn" size={20} />{GROUP_LABEL.changed} {changes.length}<span className="small link group-more">看哪里<Icon name="down" /></span></summary>
            <p className="req-notice small">{notice}</p>
            <ul className="changes">{changes.map((c, i) => <li key={i}>{c.text}</li>)}</ul>
          </details>
          <PairRows pairs={pairs.filter((p) => p.group === 'changed')} left={left} right={right} open={pair?.id} onPick={pick} footer={issueFooter} />
        </section>
      )}
      {GROUPS.slice(1).map((g) => {
        const mine = pairs.filter((p) => p.group === g);
        if (!mine.length) return null;
        return <Group key={g} group={g} pairs={mine} left={left} right={right} open={pair?.id} onPick={pick} footer={issueFooter} />;
      })}
      {!pairs.length && <p className="group-note muted">这一步没有检查结果。</p>}
    </div>
  );
  const names = `${spaced(versionName(left, 'left'))}和 ${spaced(versionName(right, 'right'))}比，改出了什么`;
  const stepName = right.steps.find((s) => s.n === step)?.name ?? '';
  const steps = cover.steps.length > 1 && (
    <div className="step-pick" role="group" aria-label="看哪一步">
      {cover.steps.map((n) => (
        <button key={n} className="btn" aria-pressed={n === step} onClick={() => { setStep(n); setOpenId(null); setSide('right'); }}><StatusMark mark={stepMark(left, right, n)} size={16} />第 {n} 步 {stepWord(left, right, n)}</button>
      ))}
    </div>
  );
  const exit = () => go(reportPath(right.id));
  const segments = (
    <div className="tabs" role="tablist" aria-label="3D 显示哪一版">
      {(['left', 'right'] as const).map((s) => (
        <button key={s} role="tab" aria-selected={side === s} onClick={() => setSide(s)}>{versionName(model(s), s)}</button>
      ))}
    </div>
  );
  const [oldAsk, newAsk] = [agreedText(left), agreedText(right)];
  const locked = left.agreed.state === 'locked' && right.agreed.state === 'locked';
  // 两版说法不一样时，写在各自的小卡里，顶上一行放不下
  const apart = oldAsk !== newAsk;
  const asked = locked && left.agreed.key !== right.agreed.key ? '两版各自锁定了要求，但不是同一份' : apart ? '' : oldAsk;
  const coverage = (cover.text || asked) && <p className="compare-cover">{(cover.text || !locked) && <StatusMark mark="unchecked" size={narrow ? 16 : 20} />}<span>{cover.text && <b>{cover.text}</b>}{asked && <span className="muted">{cover.text && '。'}{asked}</span>}</span></p>;
  const mini = (s: Side, name = true) => (
    <>
      {name && <p><b>{versionName(model(s), s)}</b>　<span className="small muted">{model(s).versionNote}</span></p>}
      <p className="mini-line">{headline(model(s), step)}</p>
      <Tallies list={tally(model(s), step)} size={18} />
      {apart && <div className="small"><Agreed model={model(s)} size={16} /></div>}
    </>
  );

  if (narrow) {
    return (
      <main className="bench narrow compare" ref={root}>
        {r.width > 0 && h.height > 0 && stage(side, { top: h.height + 16, right: 8, bottom: stop === 'low' ? stops.low : stops.half, left: 8 }, `${pair?.id}/${nudge}`)}
        <header className="bench-head card" ref={head}>
          <div className="bench-name">
            <button className="icon-btn home" aria-label="退出对比" onClick={exit}><Icon name="back" size={20} /></button>
            <h1>退出对比</h1>
            <span className="muted">第 {step} 步</span>
          </div>
          {coverage}
          {segments}
          {/* 两版的结论叠在同一格里占地方，切版时框不变高，3D 就不会跳 */}
          <div className="mini-stack">
            {(['left', 'right'] as const).map((s) => <div key={s} className="mini" aria-hidden={s !== side} data-on={s === side}>{mini(s, false)}</div>)}
          </div>
        </header>
        <Sheet label="两版的差别" stop={stop} onStop={setStop} stops={stops} head={
          <div className="sheet-tools">
            <p className="compare-names small muted">{names}</p>
            <Switch on={section} onChange={setSection}>剖面</Switch>
          </div>
        }>
          {steps}
          {list}
        </Sheet>
      </main>
    );
  }

  return (
    <main className="compare wide" ref={root}>
      <header className="compare-bar" ref={head}>
        <h1>{right.name}</h1>
        <span className="muted">版本对比　第 {step} 步</span>
        {coverage}
        <div className="bar-right">
          <Switch on={section} onChange={setSection}>剖面</Switch>
          {two && <Switch on={linked} onChange={setLinked}>两边一起转</Switch>}
          <button className="btn" onClick={exit}>退出对比</button>
        </div>
      </header>
      {r.width > 0 && (two ? (['left', 'right'] as const).map((s) => <Pane key={s} head={mini(s)}>{(top) => stage(s, { top, right: 16, bottom: 24, left: 16 }, `${pair?.id}/${nudge}`)}</Pane>)
        : <Pane head={<>{segments}<div className="mini-stack">{(['left', 'right'] as const).map((s) => <div key={s} className="mini" aria-hidden={s !== side} data-on={s === side}>{mini(s, false)}</div>)}</div></>}>{(top) => stage(side, { top, right: 16, bottom: 24, left: 16 }, `${pair?.id}/${nudge}`)}</Pane>)}
      <aside className="compare-side" aria-label="两版的差别">
        <div className="step-head">
          <h2>第 {step} 步　{stepName}</h2>
          <p className="small muted">{names}</p>
        </div>
        {steps}
        {list}
      </aside>
    </main>
  );
}

/** 一格 3D，上面压一张小结论卡；取景要扣掉这张卡 */
function Pane({ head, children }: { head: ReactNode; children: (top: number) => ReactNode }) {
  const card = useRef<HTMLDivElement>(null);
  const c = useRect(card);
  return (
    <section className="pane">
      {c.height > 0 && children(c.height + 32)}
      <div className="pane-card card" ref={card}>{head}</div>
    </section>
  );
}

type RowsProps = { pairs: Pair[]; left: Model; right: Model; open?: string; onPick: (p: Pair) => void; footer?: (m: Model, i: Issue) => ReactNode };

function Group({ group, ...rest }: RowsProps & { group: Pair['group'] }) {
  const [shown, setShown] = useState(false);
  const open = group !== 'always_pass' || shown || rest.pairs.some((p) => p.id === rest.open);
  const mark: Mark = group === 'unchecked' ? 'unchecked' : group === 'solved' || group === 'always_pass' ? 'pass' : worst(rest.pairs.map((p) => markOf(p.show)));
  const head = <><StatusMark mark={mark} />{GROUP_LABEL[group]} {rest.pairs.length}</>;
  return (
    <section className={`group pair-${group}`}>
      <h3>
        {group === 'always_pass' ? (
          <button className="group-head" aria-expanded={open} onClick={() => setShown(!shown)}>
            {head}
            {!open && rest.pairs.some((p) => p.affected) && <span className="small muted group-sub"><Icon name="warn" />有 {rest.pairs.filter((p) => p.affected).length} 条的要求也改了</span>}
            <span className="small link group-more">{open ? '收起' : '展开'}<Icon name={open ? 'up' : 'down'} /></span>
          </button>
        ) : (
          <span className={group === 'unchecked' ? 'group-head muted' : 'group-head'}>{head}</span>
        )}
      </h3>
      {open && <PairRows {...rest} />}
    </section>
  );
}

function PairRows({ pairs, left, right, open, onPick, footer }: RowsProps) {
  return (
    <ul>
      {pairs.map((p) => {
        const on = p.id === open;
        // 未查组里有一边不通过的，那边的类别和记号要露出来
        const bad = [p.right, p.left].find((i) => i?.status === 'fail');
        const mark = p.group === 'unchecked' ? 'unchecked' : p.group === 'solved' || p.group === 'always_pass' ? 'pass' : p.group === 'changed' ? 'unchecked' : markOf(p.show);
        return (
          <li key={p.id} className={on ? 'pair on' : 'pair'} data-pair={p.id}>
            <button aria-pressed={on} onClick={() => onPick(p)}>
              <StatusMark mark={mark} />
              <span className="pair-main">
                <span>
                  {bad?.category && (
                    p.group === 'solved' || p.group === 'changed' ? <span className="muted">原来{CATEGORY_LABEL[bad.category]}　</span>
                    : p.group === 'unchecked' ? null
                    : <b className="issue-cat">{CATEGORY_LABEL[bad.category]}</b>
                  )}
                  <b className={p.group === 'unchecked' ? 'muted' : undefined}>{p.show.heading}</b>
                </span>
                {p.group === 'unchecked' && bad?.category && (
                  <span className="pair-bad small"><StatusMark mark={markOf(bad)} size={14} />{spaced(bad === p.left ? versionName(left, 'left') : versionName(right, 'right'))}{CATEGORY_LABEL[bad.category]}</span>
                )}
                {!(on && p.group !== 'unchecked' && p.group !== 'solved' && p.group !== 'always_pass') && <span className="small muted pair-text">{pairText(p, left, right)}</span>}
                {p.note && <span className="small pair-note"><Icon name="warn" />{p.note}</span>}
              </span>
            </button>
            {on && p.show.status === 'fail' && <IssueBody model={p.right ? right : left} issue={p.show} footer={footer?.(p.right ? right : left, p.show)} />}
          </li>
        );
      })}
    </ul>
  );
}

/** 步骤按钮上写这一步最要紧的一组，别的步骤里新冒出来的在这里就看得到 */
const WEIGHT = ['appeared', 'remains', 'changed', 'unchecked', 'solved', 'always_pass'] as const;
const topGroup = (left: Model, right: Model, n: number) => {
  const all = comparePairs(left, right, n).map((p) => p.group);
  if (unseenActions(left, n).length + unseenActions(right, n).length) all.push('unchecked');
  return WEIGHT.find((g) => all.includes(g)) ?? 'unchecked';
};
const stepWord = (left: Model, right: Model, n: number) => GROUP_LABEL[topGroup(left, right, n)];
const stepMark = (left: Model, right: Model, n: number): Mark => {
  const g = topGroup(left, right, n);
  if (g === 'appeared' || g === 'remains') return worst(comparePairs(left, right, n).filter((p) => p.group === g).map((p) => markOf(p.show)));
  return g === 'solved' || g === 'always_pass' ? 'pass' : 'unchecked';
};

/** 先看哪一步：两版里最重的那步 */
function worstStep(left: Model, right: Model, steps: number[]): number {
  const rank = (n: number) => WEIGHT.indexOf(topGroup(left, right, n));
  return [...steps].sort((a, b) => rank(a) - rank(b))[0] ?? right.steps[0]?.n ?? 0;
}
