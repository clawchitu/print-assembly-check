// 自己的零件动起来：点孔设关节、拖着看跟着转的对不对，排一段动作，松手引擎就查。零件和摆的位置同拼装页是一份。
import { useEffect, useMemo, useState } from 'react';
import { spread } from '../assemble/layout';
import { type Group, loadLibrary, servosOf } from '../assemble/library';
import { AddMore, Start, useDrop } from '../assemble/PartsIn';
import { WholeCheck } from '../assemble/WholeCheck';
import { HERE, add, dot, home, placed, scale } from '../assemble/pose';
import { type History, arrive, commit, redo, type Table, start, tableOf, undo } from '../assemble/table';
import { type BenchPart, type Parts, useParts } from '../assemble/useParts';
import type { Role } from '../model/scene';
import type { Vec3 } from '../model/types';
import { Icon } from '../ui/icons';
import { PageSwitch } from '../ui/PageSwitch';
import { StatusMark } from '../ui/StatusMark';
import { useKept } from '../ui/useKept';
import { Dial, JointSetup } from './JointSetup';
import type { Pivot } from './MoveStage';
import { MoveTable, type Setting } from './MoveTable';
import { deg } from './result';
import { layoutOf } from './guess';
import { LoadSetup, Weights, WireSetup } from './LoadSetup';
import { dropWire, freshWire, gapsOf, isSame, lackOf, setWire, wireName, wireOf, wiresOf } from './wires';
import { SIDES, rowsOf, standOn, voltsOf } from './load';
import { EMPTY, type Own, addJoint, agree, alone, askMove, assign, dropJoint, editJoint, follow, followJoint, handTo, jointsOf, leadsOf, madeOf, pivotsOf, ratioTo, scattered, standing, turnGuessed, unset, unsure, upOf, withServo, writtenIn } from './own';
import { sayNow, useMove } from './useMove';

export function OwnMove({ onSample }: { onSample: () => void }) {
  const up = useParts();
  const over = useDrop(up);
  const [round] = useKept('round', 0);
  if (!up.list.length) return <Start up={up} over={over} say="把要动起来的零件放进来" note="照文件里画的位置摆。在画图软件里装好再导出的，放进来就是装好的样子。" other={<p className="muted">手边没有零件？<button className="link" onClick={onSample}>看样例手臂</button></p>} />;
  return <Mine key={round} up={up} list={up.list} over={over} />;
}

type Mode = null | { at: 'add'; part: string | null } | { at: 'set'; id: string; now: number; picking: boolean } | { at: 'load'; /** 正等着点手上的东西在哪 */ pointing: boolean } | { at: 'wire'; id: string };

function Mine({ up, list, over }: { up: Parts; list: BenchPart[]; over: boolean }) {
  const [history, setHistory] = useKept<History>('table', () => start(tableOf(list.map((p) => ({ id: p.id, features: p.features, pose: HERE })))));
  const [work, setWork] = useKept<History<Own>>('own', () => start(EMPTY));
  const [mode, setMode] = useState<Mode>(null);
  const [said, setSaid] = useState('');
  /** 清单里正指着的：哪一处孔、哪个说不准的件 */
  const [spot, setSpot] = useState<string | null>(null);
  const [asked1, point] = useState<string | null>(null);
  const own = work.now;
  const put = (next: Own) => setWork((h) => commit(h, next));

  // 新放进来的：都照文件摆着就也照文件摆，不然找个空处
  useEffect(() => {
    const fresh = list.filter((p) => !everOn(history).includes(p.id));
    if (!fresh.length) return;
    const drawn = !history.now.steps.length && !scattered(history.now);
    setHistory((h) => arrive(h, drawn ? fresh.map((p) => ({ id: p.id, features: p.features, pose: HERE })) : spread(fresh, undefined, h.now.pieces)));
  }, [list, history]);

  const table = history.now;
  const here = useMemo(() => standing(table).filter((id) => list.some((p) => p.id === id)), [table, list]);
  const nameOf = (id: string) => list.find((p) => p.id === id)?.name ?? '';
  const parts = useMemo(() => Object.fromEntries(here.map((id) => {
    const p = list.find((x) => x.id === id)!;
    return [id, { label: p.name, kind: p.kind, mesh: p.mesh, pose: table.pieces.find((x) => x.id === id)!.pose }];
  })), [here, list, table.pieces]);
  const joints = useMemo(() => jointsOf(table, own), [table, own.joints]);
  const layout = useMemo(() => layoutOf(table.pieces.filter((p) => here.includes(p.id))), [table.pieces, here]);
  const pivots = useMemo((): Pivot[] => pivotsOf(table, here).map(({ instance, feature: f }) => ({ instance, feature: f.id, at: scale(add(f.ends[0].at, f.ends[1].at), 0.5), name: `${f.kind === 'hole' ? '孔' : '轴'} Ø${f.drawn_diameter.toFixed(1)}` })), [table, here]);

  const [groups, setGroups] = useState<Group[]>([]);
  useEffect(() => void loadLibrary().then(setGroups, () => {}), []);
  const servos = useMemo(() => servosOf(groups), [groups]);
  const items = useMemo(() => groups.flatMap((g) => g.items), [groups]);
  const numbers = useMemo(() => Object.fromEntries(servos.map((s) => [s.id, s.servo])), [servos]);

  const choices = useMemo(() => voltsOf(joints, { ...numbers, ...table.book?.standard_parts } as typeof numbers, Object.fromEntries(servos.map((s) => [s.id, s.name]))), [joints, numbers, table.book, servos]);
  /** 选了舵机，可是哪款都没有堵转力矩：别的补齐了也查不出托不托得住 */
  const noStall = joints.some((j) => j.servo) && !choices.length;
  const asked = useMemo(() => askMove(table, own, list, numbers, items), [table, own, list, numbers, items]);
  const moving = useMove(mode ? null : asked);
  const lost = unsure(table, own).filter((id) => here.includes(id)).map((id) => ({ id, name: nameOf(id) }));
  const blank = unset(table, own);
  const now = sayNow(moving, joints.length > 0, own.motion.rows.length > 0, lost.map((p) => p.name), blank.map((j) => j.label));
  const busy = moving.state?.at === 'busy' || moving.state?.at === 'waiting';
  const report = moving.state?.at === 'done' ? moving.state.got : null;

  const toLoad = () => { setSaid(''); setMode({ at: 'load', pointing: false }); };
  const adding = mode?.at === 'add' || (!mode && !joints.length);
  const setting = mode?.at === 'set' ? own.joints.find((j) => j.id === mode.id) : undefined;
  const open = (id: string) => { setSaid(''); setMode({ at: 'set', id, now: leadOf(work.now, id)?.drawn ?? 0, picking: false }); };
  const choose = (p: Pivot) => {
    const made = addJoint(table, own, layout, { instance: p.instance, feature: p.feature });
    if (!made) return setSaid('这里看不出是哪个件转。换会转的那个件上的孔或轴');
    put(made.own);
    open(made.id);
  };
  const back = <>
    <button className="btn" disabled={!work.past.length} onClick={() => { setWork(undo); setMode(stay); }}><Icon name="undo" />撤销</button>
    <button className="btn" disabled={!work.next.length} onClick={() => { setWork(redo); setMode(stay); }}><Icon name="redo" />重做</button>
  </>;
  // 撤销、重做也能用键盘；正在填字的那一格自己管
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (!(e.metaKey || e.ctrlKey) || e.key.toLowerCase() !== 'z' || (e.target as Element).closest?.('input:not([type=range]), textarea')) return;
      e.preventDefault();
      setWork(e.shiftKey ? redo : undo);
      setMode(stay);
    };
    addEventListener('keydown', key);
    return () => removeEventListener('keydown', key);
  }, []);

  const works = own.joints.filter((j) => joints.some((x) => x.id === j.id));
  /** 自己带动力的。跟着转的看领头的，不单独设 */
  const jointRows = works.filter((j) => !j.follows);
  const title = table.book?.name ?? '自己的零件';
  const small = (n: number) => `${title} · 第 ${n} 个关节`;
  let set: Setting | null = null;
  if (setting && mode?.at === 'set') {
    const turn = (v: number) => setMode({ ...mode, now: v });
    // 跟着转的自己不动：拖的是领头的，看两边一起对不对得上
    const lead = leadOf(own, setting.id) ?? setting;
    const j = joints.find((x) => x.id === lead.id);
    const { ratio } = setting.follows ?? { ratio: 1 };
    /** 它自己这时几度；没说转多少就不知道 */
    const ownNow = !setting.follows ? mode.now : ratio === null ? null : (setting.drawn ?? 0) + ratio * (mode.now - (lead.drawn ?? 0));
    const toggle = (part: string) => {
      const next = follow(own, setting.id, part, !setting.moves.includes(part));
      setSaid(next === own ? (part === setting.on.instance ? '转轴就在这个件上，它一定跟着转' : own.joints.some((x) => x.on.instance === part) ? `${nameOf(part)} 上有别的关节的转轴，要跟着那个关节` : `${nameOf(part)} 是它装在上面的那个件，不能跟着转`) : '');
      if (next !== own) put(next);
    };
    const inside = (id: string): boolean => {
      const holds = own.joints.find((x) => x.moves.includes(id));
      return !!holds && (holds.id === setting.id || inside(holds.base));
    };
    set = {
      small: small(own.joints.indexOf(setting) + 1), big: said || (mode.picking ? '点一个件，加进来或者拿出去' : '拖一下，看跟着转的件对不对'),
      joint: j ? { j, now: mode.now, limits: lead.limits, onTurn: turn } : null,
      role: (part): Role => (part === asked1 ? 'new' : inside(part) ? 'along' : 'plain'), asking: lost.map((p) => p.id),
      onPick: (part) => mode.picking && part && toggle(part),
      left: mode.picking ? (
        <aside className="card as-parts mv-joints mv-pick" aria-label="零件">
          <h2>跟着{setting.label}转的</h2>
          <ul>
            {here.map((id) => <li key={id}><button className="mv-check" role="checkbox" aria-checked={setting.moves.includes(id)} onClick={() => toggle(id)}><i>{setting.moves.includes(id) && <Icon name="check" size={14} />}</i>{nameOf(id)}</button></li>)}
          </ul>
        </aside>
      ) : (
        <aside className="card as-parts mv-joints" aria-label="关节">
          <h2>关节</h2>
          <ul>
            {jointRows.flatMap((x) => [x, ...own.joints.filter((y) => y.follows?.joint === x.id)]).map((x) => <li key={x.id} className={x === setting ? 'on' : undefined}><button className="as-name" aria-pressed={x === setting} onClick={() => open(x.id)}>{x.label}</button><span className="small muted">{x === setting ? '正在设' : x.follows ? `跟着${leadOf(own, x.id)!.label}` : limitText(x.limits)}</span></li>)}
          </ul>
        </aside>
      ),
      side: (
        <JointSetup
          key={setting.id} joint={setting} turnGuessed={turnGuessed(table, own, setting)} now={ownNow} picking={mode.picking} servos={servos} lost={lost} joints={works}
          leads={leadsOf(own, setting.id)} led={own.joints.filter((x) => x.follows?.joint === setting.id).map((x) => x.label)}
          onAxis={(part) => { setSaid(''); setMode({ at: 'add', part }); }}
          onFollow={(to) => { const next = followJoint(table, own, setting.id, to, (part) => /齿轮|gear/i.test(nameOf(part))); put(next); const at = to ? writtenIn(own, setting.id) : []; setSaid(at.length ? `${at.map((n) => (n ? `第 ${n} 行` : '开始的姿势')).join('、')}里${setting.label}的角度去掉了，要拿回来就撤销` : ''); setMode({ ...mode, now: next.joints.find((x) => x.id === (to ?? setting.id))?.drawn ?? 0 }); }}
          onRatio={(v) => put(ratioTo(table, own, setting.id, v))}
          onName={(label) => put(editJoint(own, setting.id, { label }))}
          onLimits={(limits) => put(editJoint(own, setting.id, { limits, from: { ...setting.from, limits: 'person' } }))}
          onServo={(id) => put(withServo(own, setting.id, id, numbers))}
          onPicking={(picking) => { if (!picking && setting.from.moves === 'guess') put(agree(own, setting.id)); setSaid(''); setMode({ ...mode, picking }); }}
          onAgree={(what) => put(agree(own, setting.id, what))}
          onAlone={() => put(alone(own, setting.id))}
          onAssign={(part, to) => put(assign(own, part, to))}
          onPoint={point}
          onDone={() => setMode(null)}
          onDrop={() => { put(dropJoint(own, setting.id)); setMode(null); }}
        />
      ),
      bar: <>{back}<Dial v={mode.now} limits={lead.limits} name={lead.label} onTurn={turn} note={lead !== setting ? `拖${lead.label}：${lead.label} ${deg(mode.now)}　${setting.label} ${ownNow === null ? '还没说转多少' : deg(ownNow)}` : ''} /></>,
    };
  } else if (mode?.at === 'load') {
    const { burden = {}, motion: { load } } = own;
    const pack = table.book;
    const up = upOf(table, own);
    const grams = typeof load?.grams === 'object' && load.grams ? (load.grams as { value?: unknown }).value : load?.grams;
    const hand = typeof grams === 'number' ? { grams, on: load!.on && load!.at && here.includes(load!.on) ? nameOf(load!.on) : null } : null;
    const pointing = !!hand?.grams && (mode.pointing || !hand.on);
    const hold = (part: string, spot: Vec3) => { put({ ...own, motion: { ...own.motion, load: { ...load!, on: part, at: spot } } }); setMode({ at: 'load', pointing: false }); };
    const middle = (id: string) => { const { min, max } = table.pieces.find((p) => p.id === id)!.features.box; return scale(add(min, max), 0.5); };
    set = {
      small: title, big: pointing ? '点一下手上的东西在哪' : up ? '舵机托不托得住，按这些算' : '哪一面朝下？点那面的圈',
      joint: null, role: () => 'plain', asking: [],
      onPick: (part, at) => {
        if (!pointing || !part || !at) return;
        hold(part, home(table.pieces.find((p) => p.id === part)!.pose, at));
      },
      ...(!pointing && { ground: { box: boxOf(table, here), now: up && sideOf(up), onChoose: (n: number) => put({ ...own, burden: { ...burden, up: standOn(table, here, SIDES[n]) } }) } }),
      labels: hand?.grams && hand.on ? [{ at: placed(table.pieces.find((p) => p.id === load!.on)!.pose, load!.at!), lines: [`手上拿 ${hand.grams} 克`], tone: 'ink' }] : [],
      left: pointing ? (
        <aside className="card as-parts mv-joints mv-pick" aria-label="拿在哪">
          <h2>或者选一个件</h2>
          <p className="small muted mv-note">算在它正中间</p>
          <ul>{here.map((id) => <li key={id}><button className="as-name" onClick={() => hold(id, middle(id))}>{nameOf(id)}</button></li>)}</ul>
        </aside>
      ) : <Weights rows={rowsOf(table, joints, here, list, items, burden)} unknown={!items.length && list.some((p) => p.library)} motors={joints.some((j) => j.servo)} onSay={(shas, m) => put(madeOf(own, table, list, shas, m))} />,
      side: (
        <LoadSetup
          up={up ? 'said' : burden.up || pack?.up ? 'stale' : null} volts={burden.volts ?? pack?.volts ?? null} hand={hand} pointing={pointing} motors={joints.some((j) => j.servo)}
          choices={choices}
          onVolts={(volts) => put({ ...own, burden: { ...burden, volts } })}
          onHand={(g) => { put(handTo(own, g)); setMode({ at: 'load', pointing: false }); }}
          onPoint={(on) => setMode({ at: 'load', pointing: on })}
          wires={wiresOf(own).map((w) => ({ id: w.id, name: wireName(own, w.id, nameOf), short: lackOf(w, here) !== null, text: lackOf(w, here) ?? `${w.length} 毫米` }))}
          onWire={(id) => setMode({ at: 'wire', id: id ?? freshWire(own, pack?.wires) })}
          onDone={() => setMode(null)}
        />
      ),
      bar: back,
    };
  } else if (mode?.at === 'wire') {
    const wire = wireOf(own, mode.id);
    const { points } = wire;
    const pose = (id: string) => table.pieces.find((p) => p.id === id)?.pose;
    set = {
      small: title, big: points.length < 2 ? '顺着走线，一个一个点线被固定住的地方' : '点完了就填线长', joint: null, role: () => 'plain', asking: [],
      onPick: (part, at) => {
        const last = points.at(-1);
        const q = last && pose(last.on);
        if (part && at && !(q && isSame(placed(q, last.at), at))) put(setWire(own, { ...wire, points: [...points, { on: part, at: home(pose(part)!, at) }] }));
      },
      path: points.flatMap((p) => { const q = pose(p.on); return q && here.includes(p.on) ? [placed(q, p.at)] : []; }),
      left: (
        <aside className="card as-parts mv-joints mv-pick" aria-label="走线点">
          <h2>线经过哪里</h2>
          <p className="small muted mv-note">插头、过线孔、扎带。至少点两头。</p>
          <ol className="mv-points">{points.map((p, i) => <li key={i}><span className="muted">{i + 1}</span>{here.includes(p.on) ? nameOf(p.on) : <span className="mv-unsaid"><StatusMark mark="unchecked" size={14} /><span>这个件拿走了</span></span>}</li>)}</ol>
          {points.length > 0 && <div className="as-more"><button className="btn" onClick={() => put(setWire(own, { ...wire, points: points.slice(0, -1) }))}>去掉最后一个</button></div>}
        </aside>
      ),
      side: <WireSetup
        key={mode.id} name={wireName(own, mode.id, nameOf)} points={points.length} length={wire.length} grams={wire.grams}
        onLength={(length) => put(setWire(own, { ...wire, length }))} onGrams={(grams) => put(setWire(own, { ...wire, grams }))}
        onDrop={() => { put(dropWire(own, mode.id)); toLoad(); }} onDone={toLoad}
      />,
      bar: back,
    };
  } else if (adding) {
    const part = mode?.at === 'add' ? mode.part : null;
    const mine = pivots.filter((p) => p.instance === part);
    set = {
      small: joints.length ? small(own.joints.length + 1) : title,
      big: said || (scattered(table) ? '件还散着，先拼起来，或者照文件摆' : joints.length ? '点会转的那个件上的孔或轴' : '还没告诉它哪里会转。点会转的那个件上的孔或轴'),
      joint: null, role: () => 'plain', asking: [],
      onPick: (id) => id && setMode({ at: 'add', part: id }),
      pivots: { list: mine, onHover: (id) => id !== part && setMode({ at: 'add', part: id }), onChoose: choose, lit: spot },
      left: (
        <aside className="card as-parts mv-joints mv-pick" aria-label="零件">
          {!joints.length && <WholeCheck />}
          <h2>会转的是哪个件</h2>
          <ul>
            {here.map((id) => (
              <li key={id} className={id === part ? 'on' : undefined}>
                <button className="as-name" aria-expanded={id === part} onClick={() => setMode({ at: 'add', part: id })}>{nameOf(id)}</button>
                {id === part && <p className="mv-spots">{mine.length ? mine.map((p) => <button key={p.feature} className="btn" onPointerEnter={() => setSpot(p.feature)} onPointerLeave={() => setSpot(null)} onFocus={() => setSpot(p.feature)} onBlur={() => setSpot(null)} onClick={() => choose(p)}>{p.name}</button>) : <span className="small muted">没有孔也没有轴</span>}</p>}
              </li>
            ))}
          </ul>
          {!scattered(table) && history.past.length > 0 && scattered(history.past.at(-1)!) && <div className="as-more"><button className="btn" onClick={() => setHistory(undo)}><Icon name="undo" />放回我摆的</button></div>}
          {scattered(table) && <div className="as-more"><button className="btn solid" onClick={() => setHistory((h) => commit(h, { ...h.now, pieces: h.now.pieces.map((p) => ({ ...p, pose: HERE })) }))}>照文件里的位置摆</button></div>}
          {joints.length ? <div className="as-more"><button className="btn" onClick={() => setMode(null)}>不加了</button></div> : <AddMore up={up} />}
        </aside>
      ),
      side: null, bar: null,
    };
  }

  const unsaid = works.filter((j) => j.from.axis === 'guess');
  const guessed = works.filter((j) => j.from.moves === 'guess');
  /** 跟着转多少是猜的，人没看过 */
  const guessedTurn = works.filter((j) => turnGuessed(table, own, j));
  /** 查完了、可是要人看一眼的，先去哪个 */
  const see = guessed[0] ?? unsaid[0] ?? guessedTurn[0];
  const left = here.length < table.pieces.length ? table.pieces.length - here.length : 0;
  return (
    <>
      <MoveTable
        data={{ name: title, parts, joints, poses: own.poses, motions: [], fill: true, noStall, gaps: gapsOf(own, here, nameOf) }} motion={own.motion} checked={report}
        onChange={(motion, poses) => put({ ...own, motion, poses: poses ?? own.poses })}
        own={{
          now, partial: [...unsaid.map((j) => `${j.label}的转轴在哪是猜的，没人看过`), ...guessedTurn.map((j) => `${j.label}跟着转多少是猜的，请看一眼对不对`), ...(left > 0 ? [`还有 ${left} 个件没拼上，没算进去`] : [])], guess: guessed.map((j) => j.label), setting: set, pages: <PageSwitch on="move" />, undo: back, onJoint: open, onLoad: toLoad, onAsk: (ids) => { put({ ...own, lost: [...new Set([...own.lost, ...ids])], fixed: own.fixed.filter((id) => !ids.includes(id)) }); open(jointRows.at(-1)!.id); },
          act: lost.length > 0 && own.motion.rows.length > 0 ? <button className="btn" onClick={() => open(jointRows.at(-1)!.id)}>去说</button> : blank.length > 0 && own.motion.rows.length > 0 ? <button className="btn" onClick={() => open(blank[0].id)}>去说</button> : busy && asked ? <button className="link" onClick={moving.stop}>不查了</button> : now && asked ? <button className="btn" onClick={moving.again}>再查一次</button> : report && !report.complete ? <button className="btn" onClick={moving.again}>再查一次</button> : report && see ? <button className="btn" onClick={() => open(see.id)}>去看</button> : null,
          top: <WholeCheck />, foot: <><div className="as-more"><button className="btn" onClick={() => { setSaid(''); setMode({ at: 'add', part: null }); }}>加一个关节</button><button className="link" onClick={toLoad}>重量、电压、线 ›</button>{left > 0 && <p className="small muted">还有 {left} 个没拼上的，没画出来</p>}</div><AddMore up={up} /></>,
        }}
      />
      {over && <div className="as-over-all" aria-hidden="true"><p>松手就放进来</p></div>}
    </>
  );
}

/** 撤销以后，正在填重量、点线的还留在那一页；正在设的关节可能没了，回去 */
const stay = (m: Mode): Mode => (m?.at === 'load' || m?.at === 'wire' ? m : null);
/** 这几个件一共占的方框 */
function boxOf(t: Table, ids: string[]): [Vec3, Vec3] {
  const all = t.pieces.filter((p) => ids.includes(p.id)).flatMap(({ pose, features: { box: { min, max } } }) => [0, 1, 2, 3, 4, 5, 6, 7].map((i) => placed(pose, [i & 1 ? max[0] : min[0], i & 2 ? max[1] : min[1], i & 4 ? max[2] : min[2]])));
  return [Math.min, Math.max].map((f) => [0, 1, 2].map((k) => f(...all.map((p) => p[k])))) as [Vec3, Vec3];
}
/** 朝下的是六个面里的哪个；斜着的都不是 */
const sideOf = (up: Vec3) => { const n = SIDES.findIndex((s) => dot(s, up) < -0.9999 * Math.hypot(...up)); return n < 0 ? null : n; };

/** 拖的时候转的是哪个：跟着转的看领头的 */
const leadOf = (own: Own, id: string) => {
  const j = own.joints.find((x) => x.id === id);
  return j?.follows ? own.joints.find((x) => x.id === j.follows!.joint) : j;
};
const everOn = (h: History) => [...h.past, h.now, ...h.next].flatMap((t) => t.pieces.map((p) => p.id));
const limitText = ([lo, hi]: [number | null, number | null]) => (lo === null || hi === null ? '没设到几度' : `${Math.round(lo)} 到 ${Math.round(hi)}°`);
