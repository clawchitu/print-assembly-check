import { type ReactNode, useEffect, useMemo, useRef, useState } from 'react';
import { alike, whichText } from '../model/alike';
import { CATEGORY_LABEL, type Issue, type Model, issuesOf, markOf } from '../model/model';
import { hasOverview } from '../model/overview';
import { byReason } from '../model/unchecked';
import { comparePath, go, homePath, isBack, push, reportPath } from '../route';
import { ActionCaveat, ActionNote } from '../ui/ActionNote';
import { ActionTabs } from '../ui/ActionTabs';
import { AllSteps, StepTable, stepsTitle } from '../ui/AllSteps';
import { IssueBody } from '../ui/IssueCard';
import { IssueList } from '../ui/IssueList';
import { Menu } from '../ui/Menu';
import { type Stop, Sheet } from '../ui/Sheet';
import { StatusMark } from '../ui/StatusMark';
import { StepRail } from '../ui/StepRail';
import { Switch } from '../ui/Switch';
import { Verdict, WholeVerdict } from '../ui/Verdict';
import { Icon } from '../ui/icons';
import { Stage3D } from './Stage3D';
import { type Sample, imageUrl } from './source';
import { useNarrow, useOnce, useRect } from './useLayout';
import { type Player, usePlayer } from './usePlayer';
import '../ui/controls.css';
import './bench.css';

export interface BenchProps {
  model: Model;
  issueId: string | null;
  samples: Sample[];
  issueFooter?: (i: Issue) => ReactNode;
}

export function Bench({ model, issueId, samples, issueFooter }: BenchProps) {
  const narrow = useNarrow();
  const p = usePlayer(model, issueId);
  const [section, setSection] = useState(true);
  const [explode, setExplode] = useState(false);
  const [cut, setCut] = useState(0);
  // 镜头平时对着这个动作碰到的几个件
  const [wide, setWide] = useState(false);
  const [steps, setSteps] = useState(false);
  const [canPlay, setCanPlay] = useState(false);
  // 链接里的问题号找不到：记下顶替它的是哪条，换到别的就不再提
  const [missed, setMissed] = useState(() => (issueId && !model.issues.some((i) => i.id === issueId) ? (p.issue?.id ?? `${p.step}/${p.action}`) : null));
  const now = p.issue?.id ?? `${p.step}/${p.action}`;
  useEffect(() => {
    if (missed !== null && missed !== now) setMissed(null);
  }, [missed, now]);
  // 上一条让得多、拉得远，换到让得少的一条时不能停在滑块外面
  const low = -12 - Math.ceil(p.scene.out);
  const cutAt = Math.max(low, cut);
  const held = useOnce('held-step');

  // 地址跟着展开的问题走，复制出去别人打开就是这一条
  // 从总览点进一步时多压一层，后退就回到总览
  const was = useRef(p.all);
  const under = useRef(false);
  useEffect(() => {
    const path = reportPath(model.id, p.issue?.id);
    const entered = was.current && !p.all;
    was.current = p.all;
    // 按「前进」回到那一条时，那一层本来就在
    const there = p.issue && path === location.pathname + location.hash;
    if (entered) under.current = true;
    if (entered && !there) push(path);
    else go(path, true);
  }, [model.id, p.issue?.id, p.all]);
  const player = useRef(p);
  player.current = p;
  useEffect(() => {
    const back = (e: PopStateEvent) => {
      if (!isBack(e) || location.hash || !hasOverview(model)) return;
      under.current = false;
      player.current.overview();
    };
    addEventListener('popstate', back);
    return () => removeEventListener('popstate', back);
  }, [model]);

  const head = useRef<HTMLElement>(null);
  const bar = useRef<HTMLDivElement>(null);
  const root = useRef<HTMLElement>(null);
  const h = useRect(head);
  const b = useRect(bar);
  const r = useRect(root);

  const stops = useMemo(() => {
    const low = 104;
    // 3D 不能小于屏高的 40%
    return { low, half: Math.max(low, Math.min(Math.round(r.height * 0.4), Math.round(r.height * 0.6) - Math.round(h.height))), full: Math.round(r.height - 56) };
  }, [r.height, h.height]);
  const [stop, setStop] = useState<Stop>('half');

  const insets = narrow
    ? { top: h.height + 16, right: 8, bottom: stop === 'low' ? stops.low : stops.half, left: 8 }
    : { top: h.height + 24, right: 420, bottom: b.height + 28, left: 24 };

  const info = model.steps.find((s) => s.n === p.step);
  const checked = issuesOf(model, p.step).length > 0;
  const versions = samples.some((s) => s.id === model.id) ? samples : [];
  const other = versions.find((s) => s.id !== model.id && s.id === versions.at(-1)?.id) ?? versions.find((s) => s.id !== model.id);
  const ready = r.width > 0 && h.height > 0;

  const title = (
    <>
      <div className="bench-name">
        <a className="icon-btn home" href={homePath()} aria-label="回入口" onClick={(e) => { e.preventDefault(); go(homePath()); }}>
          <Icon name="back" size={20} />
        </a>
        <h1>{model.name}</h1>
        {versions.length > 1 ? (
          <Menu
            label={<><span className="muted">版本</span> {model.version}</>}
            value={model.id}
            items={versions}
            onPick={(id) => go(reportPath(id))}
          />
        ) : (
          <span className="muted">{model.version}</span>
        )}
        {narrow && other && (
          <button className="icon-btn" aria-label="对比两版" onClick={() => go(comparePath(versions[0].id === model.id ? model.id : versions[0].id, versions[0].id === model.id ? other.id : model.id))}>
            <Icon name="compare" size={20} />
          </button>
        )}
      </div>
      {p.all ? <WholeVerdict model={model} size={narrow ? 18 : 20} /> : <Verdict model={model} step={p.step} size={narrow ? 18 : 20} alone={narrow} />}
    </>
  );

  // 剖面图是一个压销动作一张，只拿这一步的；别的步骤的图不能顶上
  const images = model.bundle.report.images ?? [];
  const pictureOf = (id?: string) => images.find((x) => model.issues.some((i) => i.raw.step === id && i.raw.images?.includes(x)));
  const acts = model.actions.filter((a) => a.step === p.step);
  const act = acts.find((a) => a.n === p.action)?.raw;
  // 放零件、扶着这类动作没有自己的图，看同一步的；压销的动作缺图就是缺，不拿另一根销的顶
  const picture = pictureOf(act?.id) ?? (act?.action === 'insert' ? undefined : acts.map((a) => pictureOf(a.raw.id)).find(Boolean));

  const stage = ready && (
    <Stage3D
      scene={p.scene}
      section={section}
      cutAt={cutAt}
      explode={explode && !p.playback}
      insets={insets}
      playback={p.playback}
      onPlayed={p.played}
      onTouch={p.stop}
      viewKey={p.viewKey}
      closeUp={narrow ? 1.9 : 1}
      wide={wide || p.all}
      fallback={picture && imageUrl(model.id, picture)}
      onState={setCanPlay}
      label={p.all ? '整套装完的 3D 画面' : `第 ${p.step} 步的 3D 画面${section ? (p.scene.out ? '，剖开到标出来的地方' : '，沿销轴剖开') : ''}`}
    />
  );
  const empty = !p.scene.parts.length && (
    <div className="stage-empty muted" style={{ top: insets.top, right: insets.right, bottom: insets.bottom, left: insets.left }}>
      <p>{checked ? '模型和这份报告对不上，或者没有带模型，所以不画 3D。文字结论不受影响。' : '这一步还没查，这版没有它的模型。'}</p>
    </div>
  );
  const missing = p.scene.parts.length > 0 && p.scene.missing.length > 0 && (
    <p className="stage-missing small" style={{ left: insets.left, bottom: insets.bottom + 8 }}>
      没画：{p.scene.missing.join('、')}（没有能用的模型）
    </p>
  );
  const all = steps && <AllSteps model={model} step={p.step} onStep={p.goStep} onClose={() => setSteps(false)} />;
  const allSteps = () => (!hasOverview(model) ? setSteps(true) : under.current ? history.back() : p.overview());
  const note = (
    <>
      <ActionNote model={model} step={p.step} action={p.action} />
      <ActionCaveat model={model} step={p.step} action={p.action} />
    </>
  );
  const lost = missed !== null && missed === now && <p className="pad small" role="status">链接里的那条问题，这份报告里没有。{p.issue && '先给你看最要紧的一条。'}</p>;
  const list = <IssueList model={model} step={p.step} openId={p.issue?.id ?? null} group={p.group} onOpen={p.open} onGroup={p.openGroup} footer={issueFooter} />;
  const tabs = <ActionTabs actions={model.actions.filter((a) => a.step === p.step)} value={p.action} onPick={p.pickAction} />;
  const stepHead = (
    <div className="step-head">
      <h2>第 {p.step} 步　{info?.name}</h2>
      {info?.desc && <p className="small muted">{info.desc}</p>}
    </div>
  );

  // 手机上总览占满屏，不带 3D：先看到结论，点进哪一步才去取模型
  if (narrow && p.all) {
    return (
      <main key="whole" className="bench narrow whole">
        <header className="card" ref={head}>{title}</header>
        <section className="card" aria-label={stepsTitle(model)}>
          <h2 className="whole-title">{stepsTitle(model)}</h2>
          <StepTable model={model} step={null} onStep={p.goStep} />
        </section>
      </main>
    );
  }

  if (narrow) {
    return (
      <main key="step" className="bench narrow" ref={root}>
        {stage}
        {empty}
        {missing}
        <header className="bench-head card" ref={head}>{title}</header>
        <Sheet
          label={`第 ${p.step} 步的问题`}
          stop={stop} onStop={setStop} stops={stops}
          head={
            <div className="sheet-tools">
              <PlayButton p={p} disabled={!checked || !canPlay || !p.scene.parts.length} compact />
              <Switch on={section} onChange={setSection}>剖面</Switch>
              <StepRail model={model} step={p.step} onStep={p.goStep} onHold={held.done} compact />
              <button className="btn icon-only" aria-label="全部步骤" onClick={allSteps}>
                <Icon name="list" size={20} />
              </button>
            </div>
          }
        >
          {stop === 'full' ? (
            <>
              {stepHead}
              <div className="pad">{tabs}</div>
              <div className="narrow-tools pad">
                <button className="btn" disabled={p.atStart} onClick={() => p.move(-1)}><Icon name="prev" />上一步</button>
                <button className="btn" disabled={p.atEnd} onClick={() => p.move(1)}>下一步<Icon name="next" /></button>
                <Switch on={explode} onChange={setExplode}>拆开看</Switch>
                <Switch on={wide} onChange={setWide}>看整套</Switch>
              </div>
              {explode && <p className="pad small muted">拆开的距离只是为了看清，不是装入路线。</p>}
              {note}
              {list}
            </>
          ) : (
            <>
              {lost}
              <Glance model={model} p={p} onMore={() => setStop('full')} hint={!held.used} />
            </>
          )}
        </Sheet>
        {all}
      </main>
    );
  }

  return (
    <main className="bench" ref={root}>
      {stage}
      {empty}
      {missing}
      <header className="bench-head card" ref={head}>{title}</header>
      {other && (
        <button className="btn bench-compare" onClick={() => {
          const first = versions[0].id;
          go(first === model.id ? comparePath(first, other.id) : comparePath(first, model.id));
        }}>
          <Icon name="compare" />对比两版
        </button>
      )}
      <aside key={p.all ? 'all' : p.step} className="bench-side card" aria-label={p.all ? stepsTitle(model) : `第 ${p.step} 步的问题`}>
        {p.all ? (
          <>
            <h2 className="whole-title">{stepsTitle(model)}</h2>
            <StepTable model={model} step={null} onStep={p.goStep} />
          </>
        ) : (
          <>
            {stepHead}
            {lost}
            <div className="pad">{tabs}</div>
            {note}
            {list}
          </>
        )}
      </aside>
      <div className="bench-bar card" ref={bar}>
        {!p.all && <div className="bar-row">
          <button className="btn" disabled={p.atStart} onClick={() => p.move(-1)}><Icon name="prev" />上一步</button>
          <PlayButton p={p} disabled={!checked || !canPlay || !p.scene.parts.length} />
          <button className="btn" disabled={p.atEnd} onClick={() => p.move(1)}>下一步<Icon name="next" /></button>
          <span className="small muted">第 {p.step} 步{checked && `　动作 ${p.action}`}</span>
          <div className="bar-right">
            {explode && <span className="small muted">拆开的距离只是为了看清，不是装入路线</span>}
            {section && checked && (
              <label className="cut small muted">
                切面位置
                <input type="range" min={low} max={12} step={0.1} value={cutAt} aria-valuetext={`离销轴 ${(cutAt + p.scene.out).toFixed(1)} 毫米`} onChange={(e) => setCut(Math.abs(Number(e.target.value)) < 0.4 ? 0 : Number(e.target.value))} />
              </label>
            )}
            <Switch on={section} onChange={setSection}>剖面</Switch>
            <Switch on={explode} onChange={setExplode}>拆开看</Switch>
            <Switch on={wide} onChange={setWide}>看整套</Switch>
          </div>
        </div>}
        <div className="bar-row rail-row">
          <button className="btn tall" aria-pressed={p.all} onClick={allSteps}><Icon name="list" />全部步骤</button>
          <StepRail model={model} step={p.all ? null : p.step} onStep={p.goStep} />
        </div>
      </div>
      {all}
    </main>
  );
}

function PlayButton({ p, disabled, compact }: { p: Player; disabled: boolean; compact?: boolean }) {
  const text = p.playback === 'play' ? '暂停' : p.playback === 'pause' ? '接着播' : '播放这一步';
  return (
    <button className={compact ? 'btn accent icon-only' : 'btn accent play'} disabled={disabled} aria-label={text} onClick={p.toggle}>
      <Icon name={p.playback === 'play' ? 'pause' : 'play'} size={compact ? 20 : 16} />
      {!compact && text}
    </button>
  );
}

/** 抽屉半开时：不用滚就看到标题、一句原因、不用重打的办法 */
function Glance({ model, p, onMore, hint }: { model: Model; p: Player; onMore: () => void; hint: boolean }) {
  const i = p.issue;
  const step = model.steps.find((s) => s.n === p.step);
  const why = p.group && byReason(model, p.group)[0];
  // 下面还有地方，露出接着的一条不通过，让人知道不止这一条
  const bad = alike(model, issuesOf(model, p.step).filter((x) => x.status === 'fail'));
  const at = bad.findIndex((same) => same.some((x) => x.id === i?.id));
  const next = at < 0 ? bad.slice(0, 1) : bad.length > 1 ? [bad[(at + 1) % bad.length]] : [];
  return (
    <div className="glance">
      {i ? (
        <section className={i.status === 'fail' ? 'issue bad' : 'issue'}>
          <h3>
            <button className="issue-head" onClick={onMore}>
              <StatusMark mark={markOf(i)} />
              <span className="issue-title">
                {i.category && <b className="issue-cat">{CATEGORY_LABEL[i.category]}</b>}
                <span className="on">{i.heading}</span>
              </span>
              {i.action > 0 && <span className="small muted">{at < 0 ? `动作 ${i.action}` : whichText(model, bad[at])}</span>}
              <Icon name="up" />
            </button>
          </h3>
          <IssueBody model={model} issue={i} brief />
        </section>
      ) : why ? (
        <section className="issue">
          <h3>
            <button className="issue-head" onClick={onMore}>
              <StatusMark mark="unchecked" />
              <span className="issue-title on">没查 {why.issues.length} 条</span>
              <Icon name="up" />
            </button>
          </h3>
          <div className="issue-body"><p>没查的原因：{why.text}</p></div>
        </section>
      ) : (
        <div className="step-head">
          <h2>第 {p.step} 步　{step?.name}</h2>
          <p className="small muted">{issuesOf(model, p.step).length ? `动作 ${p.action}：${model.actions.find((a) => a.step === p.step && a.n === p.action)?.raw.title ?? ''}` : step?.desc}</p>
        </div>
      )}
      {next.map((same) => [same[0], same] as const).map(([n, same]) => (
        <button key={n.id} className="issue-head glance-next" onClick={() => p.open(n)}>
          <StatusMark mark={markOf(n)} />
          <span className="issue-title">
            {n.category && <b className="issue-cat">{CATEGORY_LABEL[n.category]}</b>}
            {n.heading}
          </span>
          {n.action > 0 && <span className="small muted">{whichText(model, same)}</span>}
          <Icon name="down" />
        </button>
      ))}
      <button className="glance-more link" onClick={onMore}>展开看全部<Icon name="up" /></button>
      {hint && <p className="glance-hint small muted">长按格子，看那一步是哪一类。</p>}
    </div>
  );
}
