// 拼装页：把零件拖到一起，孔对孔、面贴面吸上，一步一步记下来。
// 从 pac serve 给的地址打开才能放自己的零件、随便摆都查得了；网站上打开只有样例零件，照着拼的几步有事先查好的结果（kept.ts），别的摆法是没查。
import { type CSSProperties, useEffect, useMemo, useRef, useState } from 'react';
import { AlignPanel } from '../assemble/AlignPanel';
import { WholeCheck } from '../assemble/WholeCheck';
import { Busy, whyNot } from '../assemble/CheckCard';
import type { State } from '../assemble/checker';
import { SoftAsk, SoftMark } from '../assemble/Soft';
import { Stage, type StageProps } from '../assemble/Stage';
import { ConfirmBar, HeldCard, StepCard } from '../assemble/StepCard';
import { type Spot, alignOf } from '../assemble/align';
import { type Piece, find } from '../assemble/mate';
import { firstTry, spread } from '../assemble/layout';
import { type Near, snapTo } from '../assemble/near';
import { type History, type Table, arrive, canTake, commit, groupOf, letGo, pieceOf, record, redo, say as sayIn, start, stepOf, tableOf, takeAway, undo } from '../assemble/table';
import { type Said, lotOf } from '../assemble/ask';
import { type Now, brief, countNow, doubtsOf, fullText, outcomeOf, stateText, waitsForAll } from '../assemble/outcome';
import { useChecks } from '../assemble/useChecks';
import { drawThumbs } from '../assemble/thumbs';
import { HERE, moved, placed, scale, add, sub } from '../assemble/pose';
import { withAir } from '../assemble/air';
import { type Side, marginOf } from '../assemble/margin';
import { namesOf } from '../assemble/names';
import { countText, mm2, mmBelow } from '../assemble/words';
import type { Finish } from '../model/interim';
import { type Issue, issuesOf } from '../model/model';
import type { ScenePart } from '../model/scene';
import type { Vec3 } from '../model/types';
import type { PartGeometry } from '../three/loader';
import { openEdges } from '../three/loader';
import { StatusMark } from '../ui/StatusMark';
import { PageSwitch } from '../ui/PageSwitch';
import { keptNow, useKept } from '../ui/useKept';
import { Switch } from '../ui/Switch';
import { Icon } from '../ui/icons';
import { go, homePath, setupPath, movePath } from '../route';
import { Notice } from './Notice';
import { useRect, useTight } from './useLayout';
import { AddMore, OwnNeeds, Start, useDrop } from '../assemble/PartsIn';
import { GUIDE, carries, nextOf, placeNext } from '../assemble/guide';
import { keyNow } from '../assemble/service';
import { type BenchPart, type Parts, loadMesh, useParts } from '../assemble/useParts';
import { Reopen } from '../assemble/Reopen';
import { LibraryPanel } from '../assemble/LibraryPanel';
import './assemble.css';

const INSETS = { top: 40, right: 420, bottom: 110, left: 280 };
/** 小窗口，右边那张卡窄一些 */
const TIGHT = { ...INSETS, right: 340 };
/** 标准件开着，左边多盖住一条 */
const SHELVED = { ...INSETS, left: 612 };
const FINISH: Record<string, Finish> = { printed: 'printed', bought: 'bought', standard: 'steel' };
const HOME: [number, number, number] = [0, 0, 0];

/** 自己电脑上打开的，先取回上次的台面 */
export function Assemble() {
  return keyNow() !== null ? <Reopen><AssemblePage /></Reopen> : <AssemblePage />;
}
function AssemblePage() {
  const narrow = !matchMedia('(min-width: 760px)').matches && innerWidth < 760;
  const [own] = useState(() => keyNow() !== null);
  const up = useParts();
  /** 打开了一个装配包：从头来 */
  const [round] = useKept('round', 0);
  /** 网站上想放自己的零件：不收，说清要装什么 */
  const [wants, setWants] = useState(false);
  const over = useDrop(narrow ? null : own ? up : { add: () => setWants(true), none: () => setWants(true) });
  useEffect(() => {
    document.title = '拼装｜装配台';
    if (!narrow && !own) up.addSamples();
    return () => {
      document.title = '装配台';
    };
  }, [narrow, own]);
  if (narrow) return <Notice title="拼装要在电脑上做"><p>手机上可以看做好的检查报告，也可以<button className="link" onClick={() => go(movePath())}>看手臂动起来</button>。</p></Notice>;
  if (up.list.length) return <Bench key={round} list={up.list} all={up} up={own ? up : null} over={over} wants={wants} />;
  if (own) return <Start up={up} over={over} />;
  if (up.failed) return <Notice title="零件取不到"><p>检查一下网络，再刷新这一页。</p></Notice>;
  return <p className="pad muted" role="status">正在取零件…</p>;
}

/** 台上的，和拿走了还能撤销回来的 */
const everOn = (h: History) => [...h.past, ...h.next].reduce((all, t) => [...all, ...t.pieces.filter((p) => !all.some((q) => q.id === p.id))], h.now.pieces);
const closed = new WeakMap<PartGeometry, boolean>();
const isClosed = (g: PartGeometry) => {
  if (!closed.has(g)) closed.set(g, openEdges(g.idx) === 0);
  return closed.get(g)!;
};
/** list：该在台上的；every（all）：标准件谁都能放；up：能放自己的零件时才有 */
function Bench({ list, all: every, up, over, wants }: { list: BenchPart[]; all: Parts; up: Parts | null; over: boolean; wants: boolean }) {
  // 真的在台上的：新来的等模型好了、手也松开了，才一起放上来
  // 从动起来切回来的，那边新加的也当新来的
  const [parts, setParts] = useState(() => {
    const on = keptNow<History>('table');
    return on ? list.filter((p) => everOn(on).some((q) => q.id === p.id)) : list;
  });
  const nameOf = (id: string) => parts.find((p) => p.id === id)!.name;
  const try1 = useMemo(() => firstTry(parts), [parts]);
  const [history, setHistory] = useKept<History>('table', () => start(tableOf(spread(parts, try1?.id))));
  /** 拖到一半的样子 */
  const [live, setLive] = useState<Table | null>(null);
  const table = live ?? history.now;
  const { held, steps } = table;

  const reach = useRef<((x: number, y: number) => Vec3) | null>(null);
  const room = useRef<StageProps['room']['current']>(null);
  const head = useRef<HTMLElement>(null);
  const headH = useRect(head).height;
  const tight = useTight();
  const list1 = useRef<HTMLUListElement>(null);

  // ───────── 模型 ─────────
  const [geometry, setGeometry] = useState<Map<string, PartGeometry> | null>(null);
  const [lost, setLost] = useState(false);
  const [thumbs, setThumbs] = useState<Record<string, string> | null>(null);
  const [loaded, setLoaded] = useState<{ list: BenchPart[]; geometry: Map<string, PartGeometry> } | null>(null);
  useEffect(() => {
    let on = true;
    Promise.all(list.map(async (p) => [p.mesh, await loadMesh(p.mesh)] as const)).then((all) => on && setLoaded({ list, geometry: new Map(all) }), () => on && setLost(true));
    return () => {
      on = false;
    };
  }, [list]);
  useEffect(() => {
    if (!loaded || live) return;
    const fresh = loaded.list.filter((p) => !parts.some((q) => q.id === p.id));
    if (fresh.length) {
      const mid = ({ features: { box } }: BenchPart) => scale(add(box.min, box.max), 0.5);
      // 人拖过来的放在松手的地方，别的自己找空处
      const byHand = fresh.filter((p) => p.at).map((p) => ({ id: p.id, features: p.features, pose: moved(HERE, sub(p.at!, mid(p))) }));
      const rest = fresh.filter((p) => !p.at);
      // 画面上有空处就放在那，镜头不用动；放不下再排到外面去
      const put = (on: Piece[]) => {
        const spots = room.current?.(rest.map((p) => p.features), on);
        return spots ? rest.map((p, i) => ({ id: p.id, features: p.features, pose: moved(HERE, sub(spots[i], mid(p))) })) : spread(rest, undefined, on);
      };
      setHistory((h) => arrive(h, [...byHand, ...(rest.length ? put([...everOn(h), ...byHand]) : [])]));
      setSay(`放上台 ${fresh.length} 个：${fresh.map((p) => p.name).join('、')}`);
    }
    setParts(loaded.list);
    setGeometry(loaded.geometry);
    setLoaded(null);
    // 新来的排在清单最后，滚过去让人看见
    if (fresh.length && geometry) setTimeout(() => list1.current?.scrollTo?.({ top: list1.current.scrollHeight }));
  }, [loaded, live, parts]);
  // 拿走的不画、不列
  const here = table.pieces.map((p) => p.id).join();
  const shownParts = useMemo(() => parts.filter((p) => here.split(',').includes(p.id)), [parts, here]);
  const scene = useMemo(() => (geometry ? shownParts : []).map((p): ScenePart => ({
    name: p.id, label: p.name, mesh: p.mesh, closed: isClosed(geometry!.get(p.mesh)!), finish: FINISH[p.kind] ?? 'printed',
    role: 'plain', about: false, offset: HOME, from: null, isNew: false, explode: HOME,
  })), [shownParts, geometry]);
  useEffect(() => {
    const todo = scene.filter((p) => !thumbs?.[p.name]);
    if (!geometry || !todo.length) return;
    let on = true;
    drawThumbs(todo.map((part) => ({ part, g: geometry.get(part.mesh)! }))).then((pics) => on && setThumbs((t) => ({ ...t, ...pics })));
    return () => {
      on = false;
    };
  }, [scene, geometry]);

  // ───────── 做一件事 ─────────
  const [chosenPart, pick] = useState<string | null>(null);
  // 选着的件可能被重做拿走了
  const picked = table.pieces.some((p) => p.id === chosenPart) ? chosenPart : null;
  const [aligning, setAligning] = useState<string | null>(null);
  /** 「对位…」里先选好的，自己的那一处 */
  const [mine, setMine] = useState<string | null>(null);
  const [point, setPoint] = useState<Spot | null>(null);
  /** 清单里连小面也列出来的那几个件 */
  const [wide, setWide] = useState<string[]>([]);
  const [say, setSay] = useState('');
  const [busy, setBusy] = useState(0);
  /** 选着看的那一步，默认是刚记的 */
  const [open, setOpen] = useState<number | null>(null);
  // 松了手的样子才查，拖到一半的不查
  const checks = useChecks(history.now, parts, history.now.held ? history.now.steps.length + 1 : (open ?? history.now.steps.length), (f, n) => {
    const from = history.now;
    // 手里正拿着一个：等他放下
    if (live || from.held) return false;
    // 人自己定过、又装了别的退不开了、后面还有能重做的（一改就没了）：不替他改，卡上会写
    const next = from.steps[f.step - 1].air?.by === 'person' || history.next.length ? null : withAir(from, f.step, { mm: f.mm, by: 'guess', for: n });
    if (!next) return true;
    setHistory((h) => (h.now === from ? commit(h, next) : h));
    setSay(`第 ${n} 步贴死会撞，${nameOf(from.steps[f.step - 1].id)} 先留 ${mm2(f.mm)} mm 的空，是试出来的最小值，能撤销`);
    return true;
  });
  // 样例才有得照着拼
  const samples = parts.some((p) => p.sample) && parts.every((p) => p.sample || p.library);
  const guide = samples ? nextOf(table) : null;
  const guided = samples && steps.length > 0 && !guide;
  /** 「帮我摆好」摆不上去的那张台面，改了就不算了 */
  const [stuck, setStuck] = useState<{ on: Table; why: string } | null>(null);
  const doNext = () => {
    const t = guide && placeNext(table, guide);
    if (!t) {
      const why = guide && carries(table, guide) ? `${nameOf(guide.id)} 上已经装了别的，单独搬会散开。先撤销到装那一件以前` : '前面的件不在原来的地方，这一步摆不上去。先撤销几步，或者自己拖';
      setStuck({ on: table, why });
      return setSay(why);
    }
    put(t, `第 ${t.steps.length} 步：${guide.say}`);
    setOpen(t.steps.length);
    pick(null);
    closeList();
  };
  const nowOf = (n: number) => brief(checks.of(n));
  /** 点开的那一条，记它的号；没点过就是最重的那条不通过，null 是人收起来了 */
  const [chosen, setChosen] = useState<{ n: number; id: string | null } | null>(null);
  /** 正在问松紧的那个孔 */
  const [asking, setAsking] = useState<{ instance: string; feature: string } | null>(null);
  /** 标准件开着没有 */
  const [shelf, setShelf] = useState(false);
  const put = (t: Table, words = '') => {
    setLive(null);
    setBusy(0);
    setHistory((h) => commit(h, t));
    if (words) setSay(words);
  };
  const told = (t: Table) => `吸上了：${nameOf(t.held!.id)} 对上 ${nameOf(t.held!.mates[0].to.instance)}`;
  const closeList = () => {
    setAligning(null);
    setMine(null);
    setPoint(null);
    setWide([]);
  };
  const drop = (t: Table) => {
    const fresh = !!t.held && (!history.now.held || t.held.mates.length !== history.now.held.mates.length);
    // 开着清单时拖着吸上了：换成它的卡。一次只有一处没记的
    if (fresh) closeList();
    put(t, fresh ? told(t) : '');
  };
  const keep = () => {
    if (!table.held) return;
    const n = steps.length + 1;
    put(record(table), checks.link === 'on' ? `第 ${n} 步记下了` : `第 ${n} 步记下了，没查`);
    setOpen(n);
    pick(null);
    closeList();
  };
  const release = () => {
    if (!table.held) return;
    put(letGo(table), '松开了，回到原来的地方');
    closeList();
  };
  const back = () => {
    setLive(null);
    setHistory(undo);
    setSay('撤销了');
    setOpen(null);
    closeList();
  };
  const again = () => {
    setLive(null);
    setHistory(redo);
    setSay('重做了');
    setOpen(null);
    closeList();
  };
  /** 人指名了要对这一处：用的就是牌子上说的那一对 */
  const use = ({ target, mine }: Near) => {
    const me = pieceOf(table, picked!);
    const next = snapTo(table, me.id, me.features.features.find((f) => f.id === mine.id)!, target, true);
    put(next, told(next));
  };

  const align = useMemo(() => {
    if (!aligning || !geometry) return null;
    return alignOf(table, aligning, pieceOf(table, aligning).features.features.find((f) => f.id === mine) ?? null, (id) => geometry.get(parts.find((p) => p.id === id)!.mesh)!, wide);
  }, [table, aligning, mine, geometry, parts, wide]);
  const aimAt = (s: Spot | null) => setPoint(s && s.instance === aligning ? { instance: s.instance, feature: s.feature, whole: true } : s);
  /** 清单里点的、3D 里点的都走这里 */
  const choose = (s: Spot) => {
    if (live || !align) return;
    setPoint(null);
    if (s.instance === aligning) return setMine(s.feature);
    const next = align.result(pieceOf(table, aligning!).features.features.find((f) => f.id === mine)!, s.instance, find(table.pieces, s)!, s.side)!;
    put(next, told(next));
    closeList();
  };

  // 手里还拖着的时候不收这几个键：松手时会把它们改的盖掉
  const act = { keep, release, back, again, close: shelf ? () => setShelf(false) : closeList, held: !!held, busy: !!live };
  const keys = useRef(act);
  keys.current = act;
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      const k = keys.current;
      // 正在填数：撤销、回车都是填的那一格自己的
      if ((e.target as Element).closest?.('input[type=number], input[type=search]') && e.key !== 'Escape') return;
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'z') {
        e.preventDefault();
        if (k.busy) return;
        return e.shiftKey ? k.again() : k.back();
      }
      if (k.busy || e.defaultPrevented || e.metaKey || e.ctrlKey || e.altKey) return;
      // 焦点在别的按钮上时，回车是按那个按钮。按住不放只算一下
      if (e.key === 'Enter' && !e.repeat && !(e.target as Element).closest?.('button, a, input')) k.keep();
      // 在标准件里按的，关的是它，不碰手里的件
      if (e.key === 'Escape') (k.held && !(e.target as Element).closest?.('.as-library') ? k.release : k.close)();
    };
    addEventListener('keydown', key);
    return () => removeEventListener('keydown', key);
  }, []);

  // ───────── 剖面 ─────────
  // 吸到孔上自动沿轴线切开；人当场关掉就听人的，松开或记下以后回到原来的开关
  const [section, setSection] = useState(false);
  const [refused, refuse] = useState(false);
  const inHole = held?.mates[0].kind === 'coaxial';
  useEffect(() => refuse(false), [inHole]);
  const cut = inHole ? !refused : section;

  const status = (id: string) => {
    const s = stepOf(table, id);
    if (held?.id === id) return <span className="now">{live ? '吸上了，松手停在这' : '吸上了'}</span>;
    if (s) return <span className="unchecked"><Mark now={nowOf(s.n)} size={14} />第 {s.n} 步·{fullText(nowOf(s.n), '·')}</span>;
    const base = steps.find((q) => q.mates.some((m) => m.to.instance === id));
    return <span className="muted">{base ? '别的件装它上面' : '在台上'}</span>;
  };
  const shown = steps.find((s) => s.n === (open ?? steps.length));
  const shownNow = !held && !aligning ? shown : undefined;
  const result = shownNow ? checks.of(shownNow.n) : null;
  const model = result?.at === 'done' ? outcomeOf(result.got).model : null;
  const mineNow = shownNow && model ? issuesOf(model, shownNow.n) : [];
  const issue: Issue | null = chosen && chosen.n === shownNow?.n ? (mineNow.find((i) => i.id === chosen.id) ?? null) : (mineNow.find((i) => i.status === 'fail') ?? null);
  const setIssue = (i: Issue | null) => shownNow && setChosen({ n: shownNow.n, id: i?.id ?? null });
  const lead = mineNow[0]?.status === 'fail' ? mineNow[0] : null;
  /** 一条「空隙小」说的是哪两处之间 */
  const marginAt = (i: Issue | null) => {
    if (!shownNow || !i) return null;
    const { pose } = pieceOf(table, lotOf(table, shownNow.n).bases[0]);
    return { pose, m: marginOf(table, shownNow, pose, i, (id) => geometry?.get(parts.find((p) => p.id === id)!.mesh)) };
  };
  const leadMargin = useMemo(() => {
    const m = marginAt(lead)?.m;
    return m ? { ...m, names: [] } : null;
  }, [table, shownNow, lead, geometry, parts]);
  // 引擎说的位置是相对底座的，换回台上
  const where = useMemo(() => {
    if (!shownNow || !issue) return { marks: [], faces: [], margin: null };
    const { pose, m } = marginAt(issue)!;
    const meshOf = (id: string) => geometry?.get(parts.find((p) => p.id === id)!.mesh);
    const faces = (m?.sides ?? []).flatMap((s) => (s.feature ? [{ instance: s.instance, feature: s.feature }] : []));
    const label = (s: Side) => {
      const q = pieceOf(table, s.instance);
      const f = q.features.features.find((x) => x.id === s.feature);
      return `${nameOf(s.instance)} 的${f ? namesOf(q, meshOf(s.instance)!, [f]).get(f.id)! : '一处'}`;
    };
    return {
      marks: (issue.raw.anchors ?? []).map((a) => ({ at: placed(pose, a.at), text: m ? `空 ${mmBelow(m.now, m.need)}，要 ${mm2(m.need)} mm` : a.text, slight: issue.category === 'low_margin' })),
      faces,
      margin: m && { ...m, names: m.sides.map(label) },
    };
  }, [table, shownNow, issue, geometry, parts]);
  // 查完了念一声：不管人在看哪一步
  const spoken = useRef('');
  const done = steps.map((s) => (checks.of(s.n)?.at === 'done' ? `第 ${s.n} 步查完了，${fullText(nowOf(s.n))}` : ''));
  useEffect(() => {
    const was = spoken.current.split('\n');
    const fresh = done.filter((d, i) => d && d !== was[i]);
    spoken.current = done.join('\n');
    if (fresh.length) setSay(fresh.join('；'));
  }, [done.join('\n')]);
  const all = steps.map((s) => nowOf(s.n));
  const counts = countNow(all);
  const doubts = [all.some((a) => a.waived.length) && '有不判的', all.some((a) => a.guessed) && '有猜的'].filter(Boolean).join('，');
  const waits = steps.some((s) => {
    const c = checks.of(s.n);
    return c?.at === 'done' && waitsForAll(outcomeOf(c.got).model);
  });
  return (
    // 用鼠标点过的按钮不留着焦点：接着按回车是「记下」，不是再点它一次
    <main style={headH ? { '--below': `${headH + 28}px` } as CSSProperties : undefined} className={shelf ? 'assemble shelved' : 'assemble'} onClick={(e) => e.detail > 0 && !(e.target as Element).closest('input') && (document.activeElement as HTMLElement | null)?.blur()}>
      {lost ? (
        <Notice title="零件模型取不到"><p>检查一下网络，再刷新这一页。</p></Notice>
      ) : (
        <Stage
          table={table} parts={scene} geometry={geometry} insets={tight ? TIGHT : shelf ? SHELVED : INSETS} section={cut}
          picked={aligning ? null : picked} onPick={pick} onLive={setLive} onDrop={drop} onUse={use} point={point ?? (shownNow ? asking : null)} marks={where.marks} faces={where.faces}
          reach={reach} room={room} calm={parts.flatMap((p) => (p.at ? [p.id] : []))}
          aim={align} onAim={aimAt} onSpot={choose}
          onBusy={() => { setBusy((n) => n + 1); setSay('先把这一步记下来，或者松开'); }}
          hint={held || picked || !geometry ? null : !up && guide ? { id: guide.id, text: '　这一步拼它' } : up && try1 && here.split(',').includes(try1.id) && !steps.length ? { id: try1.id, text: '　拖它去对孔' } : null}
        />
      )}
      {!geometry && !lost && <p className="as-wait muted" role="status">正在取模型…</p>}

      <header className="card as-head" ref={head}>
        <div>
          <button className="icon-btn" aria-label="回入口" onClick={() => go(homePath())}><Icon name="back" size={20} /></button>
          <p className="muted">{samples ? `样例零件${up ? '' : '，结果是事先查好的'}` : '自己的零件'}</p>
          {samples && !up && <button className="btn as-move" onClick={() => go(movePath())}>看手臂动起来</button>}
          {up && <PageSwitch on="assemble" />}
        </div>
        <h1 className="as-state">{steps.length ? <>{stateText(all)}{doubts && <span className="small muted"> · {doubts}</span>}</> : '还没拼。拖一个零件到台上，拼一步查一步'}</h1>
        {counts.length > 1 && (
          <p className="as-counts small">
            {counts.map(({ now, n, at }) => <button key={now.text} aria-label={`${now.text} ${n} 步，看第 ${at} 步`} disabled={!!held} onClick={() => { setOpen(at); closeList(); }}><Mark now={now} />{now.text} {n}</button>)}
          </p>
        )}
        {waits && <p className="as-waits small muted"><StatusMark mark="unchecked" size={14} />{guided ? '「固不固定得住」没做整套判断，仍算没查。' : '每一步「固不固定得住」要等整套拼完才能判，现在都算没查。'}</p>}
      </header>

      <aside className="card as-parts" aria-label="零件">
        {up && <WholeCheck />}
        <h2>零件</h2>
        <ul ref={list1}>
          {shownParts.map((p) => {
            const free = !stepOf(table, p.id) && groupOf(table, p.id).length === 1;
            return (
              <li key={p.id} className={picked === p.id || held?.id === p.id ? 'on' : undefined}>
                {thumbs?.[p.id] ? <img src={thumbs[p.id]} width="36" height="36" alt="" /> : <span className="no-pic" aria-hidden="true" />}
                <div>
                  <p title={p.name}>{up || p.library ? <button className="as-name" aria-pressed={picked === p.id} onClick={() => !held && !aligning && pick(picked === p.id ? null : p.id)}>{p.name}</button> : p.name}</p>
                  <p className="small"><SoftMark p={p} />{status(p.id)}</p>
                  {(up || p.library) && picked === p.id && !held && !aligning && (
                    <p className="as-acts small">
                      <button className="link" aria-label={`再来一个：${p.name}`} onClick={() => every.again(p.id)}>再来一个</button>
                      {up && !p.sample && !p.library && <button className="link" title="买来的不会建议改它的模型" onClick={() => up.setKind(p.id, p.kind === 'printed' ? 'bought' : 'printed')}>{p.kind === 'printed' ? '是买来的' : '是打印的'}</button>}
                      {canTake(table, p.id) && shownParts.length > 1 && <button className="link" aria-label={`拿走：${p.name}`} onClick={() => { put(takeAway(table, p.id), `拿走了 ${p.name}，能撤销`); pick(null); }}>拿走</button>}
                    </p>
                  )}
                  {up && !held && !aligning && <SoftAsk p={p} on={picked === p.id} up={up} />}
                </div>
                {free && !held && geometry && <button className="link small as-to-align" aria-label={`对位：${p.name}`} onClick={() => { closeList(); setAligning(p.id); pick(p.id); }}>对位…</button>}
              </li>
            );
          })}
        </ul>
        {up ? <AddMore up={up} onLibrary={() => setShelf(true)} /> : <OwnNeeds up={every} asked={wants} onLibrary={() => setShelf(true)} />}
      </aside>
      {shelf && <LibraryPanel has={(id) => shownParts.filter((p) => p.library === id).length} onPlace={(i, at) => every.addLibrary(i, at && reach.current?.(at.x, at.y))} onClose={() => setShelf(false)} />}

      <aside className="card as-side" aria-label={held ? '这一步' : aligning ? '对位' : shown ? `第 ${shown.n} 步` : '怎么拼'}>
        {aligning && align && (
          <AlignPanel a={align} id={aligning} more={held?.id === aligning} point={point} nameOf={nameOf} onPoint={aimAt} onPick={choose} onBack={() => setMine(null)} onWide={(id) => setWide((w) => [...w, id])} onClose={closeList} />
        )}
        {!aligning && held && <HeldCard table={table} nameOf={nameOf} onChange={(t) => !live && put(t)} onMore={() => setAligning(held.id)} now={!live && checks.link === 'on' && <HeldNow now={nowOf(steps.length + 1)} why={heldWhy(checks.of(steps.length + 1), nameOf)} />} />}
        {!aligning && !held && shown && <StepCard
          key={shown.n} table={table} step={shown} nameOf={nameOf} link={checks.link} state={checks.of(shown.n)} out={checks.stepOf(shown.n)} onAgain={checks.again}
          air={checks.airOf(shown.n)} onStopAir={() => checks.stopAir(shown.n)} onStop={() => checks.stop(shown.n)} onTryAir={() => checks.tryAir(shown.n)} onTable={(t) => put(t)} onSay={(said: Said) => put(sayIn(table, shown.n, said))} onOpenStep={setOpen} issue={issue?.id ?? null} margin={where.margin} leadMargin={leadMargin} onIssue={setIssue} onAsk={setAsking}
          onUndo={history.now === table && shown.n === steps.length && history.past.at(-1)?.steps.length === shown.n - 1 ? back : undefined}
        />}
        {!aligning && !held && !shown && (
          <div className="as-body">
            {!up && <p>点「帮我摆好」，一步一步拼起来，看每一步装不装得上。也可以自己拖。</p>}
            {up && <p>{shownParts.length < 2 ? '再放一个零件进来，就能拼了。' : try1 && [try1.id, try1.base].every((id) => shownParts.some((p) => p.id === id)) ? <>先试试：把 <b>{nameOf(try1.id)}</b> 拖到 <b>{nameOf(try1.base)}</b> 的孔上。</> : '拖一个件靠近另一个件。'}孔对孔、面贴面会自动吸上。</p>}
            {!up && <p className="small muted">结果是事先用同一个检查程序查好的，只对照着拼的摆法成立。自己另外摆的，写没查。</p>}
            <p className="small muted">{countText(shownParts.map((p) => p.features))}</p>
            <p className="small muted">按住空处是转，滚轮放大。不想拖，用左边每一行的「对位…」。</p>
          </div>
        )}
      </aside>
      {held && !live && <ConfirmBar key={busy} table={table} shake={busy > 0} onKeep={keep} onRelease={release} />}

      {geometry && !live && !aligning && !held && (guide ? (
        <div className="card as-guide" role="group" aria-label="照着拼">
          <p><span className="muted">照着拼，第 {GUIDE.indexOf(guide) + 1} 步，共 {GUIDE.length} 步</span><b>{guide.say}</b>{stuck?.on === table && <span className="small">{stuck.why}</span>}</p>
          <button className="btn solid" onClick={doNext}>帮我摆好</button>
        </div>
      ) : guided && (
        <div className="card as-guide" role="group" aria-label="照着拼">
          <p><span className="muted">{GUIDE.length} 步都拼完了</span><b>点下面的步骤，看每一步查出了什么</b>{waits && <span className="small">固不固定得住没查：装好后自己拽一拽、歪一歪。</span>}</p>
          {!up && <a className="btn" href={setupPath()} target="_blank" rel="noreferrer">拼自己的零件</a>}
        </div>
      ))}

      <footer className="card as-bar">
        <button className="btn" disabled={!!live || !history.past.length} onClick={back}><Icon name="undo" />撤销</button>
        <button className="btn" disabled={!!live || !history.next.length} onClick={again}><Icon name="redo" />重做</button>
        <ol className="as-rail" aria-label="拼了哪几步">
          {steps.map((s) => (
            <li key={s.n}>
              <button className={!held && shown === s ? 'on' : undefined} aria-current={!held && shown === s ? 'step' : undefined} onClick={() => { setOpen(s.n); closeList(); }}>
                <Mark now={nowOf(s.n)} />
                <span>{s.n}　{nameOf(s.id)}</span>
                {doubtsOf(nowOf(s.n)) && <span className="small muted" aria-hidden="true">{[nowOf(s.n).waived.length && '不判', nowOf(s.n).guessed && '猜'].filter(Boolean).join('、')}</span>}
                <span className="sr-only">，{fullText(nowOf(s.n))}</span>
              </button>
            </li>
          ))}
          <li className="next small">{held ? '这一步还没记' : '拖下一个件'}</li>
        </ol>
        <Switch on={cut} onChange={(v) => (inHole ? refuse(!v) : setSection(v))}>剖面</Switch>
      </footer>
      {over && <div className="as-over-all" aria-hidden="true"><p>松手就放进来</p></div>}
      <p className="sr-only" role="status" aria-live="polite">{say}</p>
    </main>
  );
}

const Mark = ({ now, size = 16 }: { now: Now; size?: number }) => (now.mark === 'busy' ? <Busy size={size} /> : <StatusMark mark={now.mark} size={size} />);

const heldWhy = (s: State | null, nameOf: (id: string) => string): string | null =>
  (s?.at === 'done' && s.got.missing.find((m) => m.step === s.got.step && m.need === 'depth')?.text) || whyNot('on', s, nameOf);

/** 还没记的这一步，照现在摆的样子查得怎么样 */
function HeldNow({ now, why }: { now: Now; why: string | null }) {
  return <p className="as-verdict small"><Mark now={now} /><span>照现在这样放：{fullText(now)}{why && `。${why}`}</span></p>;
}
