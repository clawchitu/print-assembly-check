import { type ReactNode, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { type Comparison, GROUPS, GROUP_LABEL, type Pair, type RawCompare, type Reason, compareCoverage, coverageShort, goneSteps, incomparable, otherStep, pairText, readCompare, sameStep, versionName } from '../model/compare';
import { type Issue, type Mark, type Model, failText, markOf, slight, spaced, worst, unseenActions } from '../model/model';
import { buildScene, cutText } from '../model/scene';
import { agreedShort, agreedText } from '../model/requirements';
import { sameWords } from '../model/unchecked';
import { headline, tally } from '../model/verdict';
import { comparePath, go, reportPath } from '../route';
import type { Viewer } from '../three/viewer';
import { IssueBody } from '../ui/IssueCard';
import { type Stop, Sheet } from '../ui/Sheet';
import { StatusMark } from '../ui/StatusMark';
import { Switch } from '../ui/Switch';
import { Agreed, Fixing, Tallies } from '../ui/Verdict';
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
const MANY = 8;

type Props = { left: Model; right: Model; issueId: string | null; issueFooter?: (m: Model, i: Issue) => ReactNode };

/** 对比不了时，还能各看各的 */
export function OnlyOne({ left, right }: { left: Model; right: Model }) {
  return (
    <p className="notice-links">
      {([['left', left], ['right', right]] as const).map(([s, m]) => (
        <a key={s} href={reportPath(m.id)} onClick={(e) => { e.preventDefault(); go(reportPath(m.id)); }}>只看 {versionName(m, s)}</a>
      ))}
    </p>
  );
}

/** compare：引擎做好的对比；null 是还没比过 */
export function Compare({ compare, left, right, ...rest }: Props & { compare: RawCompare | null }) {
  // 两份报告写的是同一个版本名时，名字分不出谁是谁，改按左右叫
  const named = useMemo(() => {
    const twins = left.version === right.version;
    return { left: twins ? { ...left, versionKnown: false } : left, right: twins ? { ...right, versionKnown: false } : right };
  }, [left, right]);
  const result = useMemo(() => (compare?.comparable ? readCompare(compare, left, right) : null), [compare, left, right]);
  if (result) return <Both {...named} {...rest} result={result} />;
  const only = <OnlyOne {...named} />;
  if (!compare) {
    return (
      <Notice title="这两份还没对比过">
        <p>对比由检查引擎来做，这个页面不自己比。在装了引擎的电脑上运行下面两行（旧的那份写前面），再刷新这一页：</p>
        <pre className="notice-code">{`pac compare ${left.id} ${right.id} --json > compare.json\nnpm run add-compare -- compare.json`}</pre>
        {only}
      </Notice>
    );
  }
  return (
    <Notice title={compare.comparable ? '对比打不开' : '这两版不能对比'}>
      <p>{compare.comparable ? '对比的文件和这两份报告对不上，可能坏了或放错了。用引擎重新对比一遍再放进来。' : incomparable(left, right, compare.not_comparable_reason)}</p>
      {!compare.comparable && !!compare.rules_changed?.length && <><p>改了这几条：</p><ul>{compare.rules_changed.map((x) => <li key={x}>{x}</li>)}</ul></>}
      {only}
    </Notice>
  );
}

function Both({ result, left, right, issueId, issueFooter }: Props & { result: Comparison }) {
  const narrow = useNarrow();
  const root = useRef<HTMLElement>(null);
  const head = useRef<HTMLElement>(null);
  const r = useRect(root);
  const h = useRect(head);
  const two = !narrow && (r.width - SIDE_W) / 2 >= PANE_MIN;

  const cover = useMemo(() => compareCoverage(left, right), [left, right]);
  const wanted = issueId ? result.pairs.find((p) => p.id === issueId) : undefined;
  const allSteps = useMemo(() => [...new Set([...result.pairs.map((p) => p.step), ...goneSteps(left, right).map((n) => -n)])].sort((a, b) => Math.abs(a) - Math.abs(b) || b - a), [result, left, right]);
  const at = (n: number) => result.pairs.filter((p) => p.step === n);
  // 步骤分法不一样时，两版各用自己的那一步；没有就是 0，画不出东西，页面会说没有这一步
  const other = (n: number) => otherStep(left, right, n);
  const inLeft = (n: number) => { const o = other(n); return n < 0 ? -n : o ? (o.at ?? 0) : (sameStep(right, left, n) ?? 0); };
  // 有动作没查的，这一步不能标成通过
  const top = (n: number) => topGroup(at(n), unseenActions(left, inLeft(n)).length + unseenActions(right, n).length > 0);
  const [step, setStep] = useState(() => wanted?.step ?? worstStep(allSteps.filter((n) => n > 0 && !other(n)), top) ?? right.steps[0]?.n ?? 0);
  const pairs = useMemo(() => {
    const at = (p: Pair) => GROUPS.indexOf(p.group);
    // 两版的这个号不是同一步，引擎按编号对出来的几条不能拿来看
    return otherStep(left, right, step) ? [] : result.pairs.filter((p) => p.step === step).sort((a, b) => at(a) - at(b));
  }, [result, step, left, right]);
  const [openId, setOpenId] = useState<string | null>(wanted?.id ?? null);
  const pair = pairs.find((p) => p.id === openId) ?? pairs[0];
  const [side, setSide] = useState<Side>(pair?.group === 'solved' || pair?.group === 'changed' ? 'left' : 'right');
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

  const jump = (ids: string[]) => {
    const mine = result.pairs.filter((x) => ids.includes(x.id));
    const p = mine.find((x) => !other(x.step)) ?? mine[0];
    if (!p) return;
    setStep(p.step);
    pick(p);
    requestAnimationFrame(() => root.current?.querySelector(`[data-pair="${CSS.escape(p.id)}"]`)?.scrollIntoView({ block: 'nearest' }));
  };
  const [leftStep, rightStep] = [pair?.left?.step ?? inLeft(step), Math.max(step, 0)];
  const stepOf = (s: Side) => (s === 'left' ? leftStep : rightStep);
  const model = (s: Side) => (s === 'left' ? left : right);
  // 两版的动作数可能不同，各用各的序号；一边没有这一项时，找它自己的同一个动作
  const actionIn = (m: Model, own?: Issue | null) => own?.action || m.actions.find((a) => a.raw.id === pair?.show.raw.step)?.n || 0;
  const [foundL, foundR] = [actionIn(left, pair?.left), actionIn(right, pair?.right)];
  const [actL, actR] = [foundL || 1, foundR || 1];
  const scenes = useMemo(
    () => ({ left: buildScene(left, leftStep, actL, pair?.left ?? null), right: buildScene(right, rightStep, actR, pair?.right ?? null) }),
    [left, right, leftStep, rightStep, actL, actR, pair],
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
          label={`${versionName(m, s)} 第 ${stepOf(s)} 步的 3D 画面${section ? cutText(scene) : ''}`}
        />
        {!scene.parts.length && (
          <div className="stage-empty muted" style={insets}><p>{spaced(versionName(m, s))}{stepOf(s) ? '这一步没有模型' : '没有这一步'}。</p></div>
        )}
        {scene.parts.length > 0 && pair && !(s === 'left' ? foundL : foundR) && (
          <p className="stage-missing small" style={{ left: insets.left, bottom: insets.bottom + 8 }}>{spaced(versionName(m, s))}没有这个动作，画的是这一步的动作 1</p>
        )}
      </>
    );
  };

  const stepName = (step < 0 ? left.steps.find((s) => s.n === -step) : right.steps.find((s) => s.n === step))?.name ?? '';
  const moved = other(step);
  const list = (
    <div className="pairs">
      {GROUPS.map((g) => {
        const mine = pairs.filter((p) => p.group === g);
        if (!mine.length) return null;
        return <Group key={g} group={g} pairs={mine} left={left} right={right} open={pair?.id} onPick={pick} footer={issueFooter} />;
      })}
      {moved ? (
        <div className="moved">
          {moved.to ? (
            <p><b>「{stepName}」换过号，现在是第 {moved.to} 步。</b></p>
          ) : (
            <p>
              <b>{moved.from ? `两版的第 ${step} 步不是同一件事。` : `「${stepName}」换过号。`}</b>
              {moved.from && `原来的第 ${moved.from.n} 步是「${moved.from.name}」。`}
              {moved.at ? `「${stepName}」原来是第 ${moved.at} 步。` : moved.several ? `原来叫「${stepName}」的步骤不止一个，分不清是哪个。` : `原来没有叫「${stepName}」的步骤。`}
            </p>
          )}
          <p className="small muted">引擎按编号对比，这一步没有逐条的对比。{narrow ? '上面' : '左边'}是两版各自查这一步的结果，要看每一条，打开那一份。</p>
          <OnlyOne left={left} right={right} />
        </div>
      ) : !pairs.length && <p className="group-note muted">{step < 0 ? '新版里没有同名的步骤，没有逐条的对比。' : '这一步没有检查结果。'}</p>}
    </div>
  );
  const names = `${spaced(versionName(left, 'left'))}和 ${spaced(versionName(right, 'right'))}比，改出了什么`;
  const stopping = <Stop result={result} open={!narrow} onJump={jump} />;
  const apartAt = (n: number) => !!other(n) || (n < 0 && !at(n).length);
  const stepButton = (n: number) => (
    <button key={n} className="btn" aria-pressed={n === step} onClick={() => { setStep(n); setOpenId(null); setSide('right'); }}><StatusMark mark={apartAt(n) ? 'unchecked' : stepMark(at(n), top(n))} size={16} />{stepLabel(n)} {apartAt(n) ? (n > 0 ? (other(n)?.from ? '不是同一步' : '换过号') : other(n) ? '换过号' : '新版没有') : GROUP_LABEL[top(n)]}</button>
  );
  // 步骤多的时候先列两版不一样的，一样的收着
  const differs = (n: number) => n === step || apartAt(n) || at(n).some((p) => p.left?.status !== p.right?.status || p.left?.category !== p.right?.category || p.wider);
  const rest = allSteps.length > MANY ? allSteps.filter((n) => !differs(n)) : [];
  const steps = allSteps.length > 1 && (
    <div className="step-pick" role="group" aria-label="看哪一步">
      {allSteps.filter((n) => !rest.includes(n)).map(stepButton)}
      {rest.length > 0 && (
        <details>
          <summary className="link">另外 {rest.length} 步，两版每一条的结果都一样</summary>
          <div>{rest.map(stepButton)}</div>
        </details>
      )}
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
  const askedShort = locked && left.agreed.key !== right.agreed.key ? '两版锁定的要求不是同一份' : apart ? '' : agreedShort(left);
  // 平时一行，点开看是哪几步、全文怎么说
  const coverage = (cover || asked) && (
    <details className="compare-cover">
      <summary>{(cover || !locked) && <StatusMark mark="unchecked" size={narrow ? 16 : 20} />}{cover && <b>{coverageShort(left, right)}</b>}{askedShort && <span className={cover ? 'muted' : undefined}>{askedShort}</span>}</summary>
      <div>{cover && <p>{cover}。</p>}{asked && <p>{asked}。</p>}</div>
    </details>
  );
  const fixing = <Fixing text={left.fixing || right.fixing} size={narrow ? 16 : 20} />;
  const mini = (s: Side, name = true) => (
    <>
      {name && <p><b>{versionName(model(s), s)}</b>　<span className="small muted">{model(s).versionNote}</span></p>}
      <p className="mini-line">{stepOf(s) ? headline(model(s), stepOf(s)) : `${spaced(versionName(model(s), s))}没有这一步`}</p>
      <Tallies list={tally(model(s), stepOf(s))} size={18} />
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
            <span className="muted">{stepLabel(step)}</span>
          </div>
          {fixing}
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
          {stopping}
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
        <span className="muted">版本对比　{stepLabel(step)}</span>
        {fixing}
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
        {stopping}
        <div className="step-head">
          <h2>{stepLabel(step)}　{stepName}</h2>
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
  const mark: Mark = group === 'unchecked' || group === 'changed' ? 'unchecked' : group === 'solved' || group === 'always_pass' ? 'pass' : worst(rest.pairs.map((p) => markOf(p.show)));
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
      {alikePairs(pairs, left, right).map((same) => {
        const p = same.find((x) => x.id === open) ?? same[0];
        const on = p.id === open;
        // 未查组里有一边不通过的，那边的类别和记号要露出来
        const bad = [p.right, p.left].find((i) => i?.status === 'fail');
        const mark = p.group === 'unchecked' ? 'unchecked' : p.group === 'solved' || p.group === 'always_pass' ? 'pass' : p.group === 'changed' ? 'unchecked' : markOf(p.show);
        return (
          <li key={same[0].id} className={on ? 'pair on' : 'pair'} data-pair={p.id}>
            <button aria-pressed={on} onClick={() => onPick(p)}>
              <StatusMark mark={mark} />
              <span className="pair-main">
                <span>
                  {bad?.category && (
                    p.group === 'solved' || p.group === 'changed' ? <span className="muted">原来{failText(bad)}　</span>
                    : p.group === 'unchecked' ? null
                    : <b className={`issue-cat${slight(bad)}`}>{failText(bad)}</b>
                  )}
                  <b className={p.group === 'unchecked' ? 'muted' : undefined}>{p.show.heading}</b>
                  {same.length > 1 && <span className="small muted">　{same.length} 条一样</span>}
                </span>
                {p.group === 'unchecked' && bad?.category && (
                  <span className={`pair-bad small${slight(bad)}`}><StatusMark mark={markOf(bad)} size={14} />{spaced(bad === p.left ? versionName(left, 'left') : versionName(right, 'right'))}{failText(bad)}</span>
                )}
                {!(on && p.group !== 'unchecked' && p.group !== 'solved' && p.group !== 'always_pass') && <span className="small muted pair-text">{pairText(p, left, right)}</span>}
                {p.note && <span className="small pair-note"><Icon name="warn" />{p.note}</span>}
              </span>
            </button>
            {on && same.length > 1 && (
              <p className="pair-same small muted">
                现在看的是动作 {p.show.action}
                {same.filter((x) => x !== p).map((x) => <button key={x.id} className="link" onClick={() => onPick(x)}>看动作 {x.show.action}</button>)}
              </p>
            )}
            {on && p.show.status === 'fail' && <IssueBody model={p.right ? right : left} issue={p.show} footer={footer?.(p.right ? right : left, p.show)} />}
          </li>
        );
      })}
    </ul>
  );
}

/** 说的话一样的几条合成一行，数写明；一颗一颗的只差在第几个 */
function alikePairs(pairs: Pair[], left: Model, right: Model): Pair[][] {
  const out = new Map<string, Pair[]>();
  for (const p of pairs) {
    const key = JSON.stringify([p.group, p.show.check, p.show.heading, p.left?.status, p.right?.status, p.left?.category, p.right?.category, sameWords(p.right ? right : left, pairText(p, left, right)), sameWords(p.right ? right : left, p.note)]);
    out.set(key, [...(out.get(key) ?? []), p]);
  }
  return [...out.values()];
}

const stepLabel = (n: number) => (n < 0 ? `原来的第 ${-n} 步` : `第 ${n} 步`);

/** 要不要先停下来。说的是整份报告，换步骤时不变 */
function Stop({ result, open, onJump }: { result: Comparison; open: boolean; onJump: (ids: string[]) => void }) {
  const { stop, notes } = result;
  return (
    <section className="stop">
      {stop.length ? (
        <details open={open}>
          <summary className="group-head"><Icon name="warn" size={20} /><span>先别接着改，有 {stop.length} 件事要人看<span className="stop-first small muted">{stop[0].text}{stop.length > 1 && '……'}</span></span><span className="small link group-more">看原因<Icon name="down" /></span></summary>
          <ul>{stop.map((r) => <Why key={r.text} reason={r} onJump={onJump} />)}</ul>
        </details>
      ) : <p className="stop-none">和原来比，没有变坏的地方。还有问题的、没查的，照旧要处理。</p>}
      {notes.map((n) => <p key={n} className="stop-note small muted">{n}</p>)}
    </section>
  );
}

function Why({ reason: { text, ids, changes }, onJump }: { reason: Reason; onJump: (ids: string[]) => void }) {
  return (
    <li>
      {ids.length ? <button className="link" onClick={() => onJump(ids)}>{text}</button> : text}
      {/* 多的时候先收着，不把下面新冒出来的挤出去 */}
      {changes && <details open={changes.length < 3}><summary className="link small">看哪里</summary><ul className="small">{changes.map((c) => <li key={c}>{c}</li>)}</ul></details>}
    </li>
  );
}

/** 步骤按钮上写这一步最要紧的一组，别的步骤里新冒出来的在这里就看得到 */
const WEIGHT = ['appeared', 'remains', 'changed', 'unchecked', 'solved', 'always_pass'] as const;
type Top = (typeof WEIGHT)[number];
const topGroup = (pairs: Pair[], gap: boolean): Top => WEIGHT.find((g) => pairs.some((p) => p.group === g) || (gap && g === 'unchecked')) ?? 'unchecked';
const stepMark = (pairs: Pair[], g: Top): Mark => {
  if (g === 'appeared' || g === 'remains') return worst(pairs.filter((p) => p.group === g).map((p) => markOf(p.show)));
  return g === 'solved' || g === 'always_pass' ? 'pass' : 'unchecked';
};

/** 先看哪一步：两版里最重的那步 */
function worstStep(steps: number[], top: (n: number) => Top): number | undefined {
  return [...steps].sort((a, b) => WEIGHT.indexOf(top(a)) - WEIGHT.indexOf(top(b)))[0];
}
