// 重量和电压：哪面朝下、舵机几伏、手上拿多重、每个件多重。没说的写「没说」，靠它的那几条就是未查。
import { type ReactNode, useEffect, useRef, useState } from 'react';
import { Menu } from '../ui/Menu';
import { StatusMark } from '../ui/StatusMark';
import { type Made, type Row, STUFF, type Stuff, type voltsOf } from './load';

const Line = ({ name, children }: { name: string; children: ReactNode }) => <div className="mv-line"><span className="muted">{name}</span><div>{children}</div></div>;
const Unsaid = ({ children }: { children: ReactNode }) => <p className="small mv-unsaid"><StatusMark mark="unchecked" size={14} /><span>{children}</span></p>;

/** 几克。空着就是没说；打错了回到原来的 */
function Grams({ value, label, each, unit = '克', none = '没称', onChange }: { value: number | null; label: string; /** 台上不止一个，填的是一个的 */ each?: boolean; unit?: string; none?: string; onChange: (g: number | null) => void }) {
  const [draft, setDraft] = useState<string | null>(null);
  const save = () => {
    const v = draft?.trim() ? Number(draft) : null;
    if (draft !== null && v !== value && (v === null || (v > 0 && v <= 1e5))) onChange(v);
    setDraft(null);
  };
  return <span className="mv-num"><input inputMode="decimal" value={draft ?? value ?? ''} placeholder={none} aria-label={label} onChange={(e) => setDraft(e.target.value)} onBlur={save} onKeyDown={(e) => e.key === 'Enter' && save()} />{each ? `${unit}/个` : unit}</span>;
}

export interface LoadSetupProps {
  up: 'said' | 'stale' | null;
  volts: number | null;
  choices: ReturnType<typeof voltsOf>;
  /** null：没说；grams 0 是空手 */
  hand: { grams: number; on: string | null } | null;
  /** 有关节选了舵机 */
  motors: boolean;
  /** 正等着人在 3D 里点拿在哪 */
  pointing: boolean;
  onVolts: (v: number) => void;
  onHand: (grams: number | null) => void;
  onPoint: (on: boolean) => void;
  /** 填过的线。short：还没填全的，差什么 */
  wires: { id: string; name: string; text: string; short: boolean }[];
  /** null：加一根 */
  onWire: (id: string | null) => void;
  onDone: () => void;
}
export function LoadSetup({ up, volts, choices, hand, motors, pointing, onVolts, onHand, onPoint, wires, onWire, onDone }: LoadSetupProps) {
  const now = choices.find((c) => c.volts === volts);
  // 用键盘选完或者点「换个地方」，手底下那个按钮就没了：接着停在换上来的这一个。用鼠标的不动
  const spot = useRef<HTMLButtonElement>(null);
  const was = useRef(pointing);
  const keys = useRef(false);
  useEffect(() => {
    const on = (e: Event) => { keys.current = e.type === 'keydown'; };
    for (const k of ['keydown', 'pointerdown']) addEventListener(k, on, true);
    return () => { for (const k of ['keydown', 'pointerdown']) removeEventListener(k, on, true); };
  }, []);
  useEffect(() => {
    if (was.current !== pointing && keys.current && document.activeElement === document.body) spot.current?.focus();
    was.current = pointing;
  }, [pointing]);
  return (
    <section className="card mv-setup" aria-label="重量和电压">
      <Line name="朝下">{up === 'said' ? <p>选好了，点别的圈能换</p> : <Unsaid>{up ? '件转过方向或者拿走了，再点一次' : '还没选'}</Unsaid>}</Line>
      <Line name="舵机接">
        {choices.length ? <>
          <p className="small muted">用电池的，选快用完时的</p>
          <p className="mv-volts">{choices.map((c) => <button key={c.volts} className="btn" aria-pressed={volts === c.volts} onClick={() => onVolts(c.volts)}>{c.volts} V</button>)}</p>
          {now ? now.lacks.length > 0 && now.lacks.map((x) => <Unsaid key={x.name}>{x.name} 没有 {volts} V 的数，{x.joints.join('、')}查不了</Unsaid>) : volts !== null && <Unsaid>写的是 {volts} V，舵机没有这个数</Unsaid>}
        </> : <p className="small muted">{motors ? '装配包里这几款舵机没写堵转力矩，要写进去才能算' : '先给关节选舵机'}</p>}
      </Line>
      <Line name="手上拿">
        <p className="mv-volts"><button className="btn" aria-pressed={hand?.grams === 0} onClick={() => onHand(0)}>空手</button><Grams value={hand?.grams || null} label="手上拿几克" onChange={onHand} /></p>
        {!!hand?.grams && (pointing || !hand.on ? <><Unsaid>点一下拿在哪，重量算在那一点</Unsaid>{hand.on && <button ref={spot} className="link" onClick={() => onPoint(false)}>不换了</button>}</> : <p>拿在{hand.on} <button ref={spot} className="link" onClick={() => onPoint(true)}>换个地方</button></p>)}
      </Line>
      <Line name="线">
        {wires.length ? <ul className="mv-wires">{wires.map((w) => <li key={w.id}><button className="link" onClick={() => onWire(w.id)}>{w.name}</button>{w.short ? <Unsaid>{w.text}</Unsaid> : <span>{w.text}</span>}</li>)}</ul> : <Unsaid>没填</Unsaid>}
        <button className="btn" onClick={() => onWire(null)}>加一根线</button>
        <p className="small muted">网页上只能查出线不够长。要证明够长，得在装配包里把走线写细。</p>
      </Line>
      <div className="mv-acts"><button className="btn solid" onClick={onDone}>好了</button></div>
    </section>
  );
}

/** 一根线：点了几处、多长 */
export function WireSetup({ name, points, length, grams, onLength, onGrams, onDrop, onDone }: { name: string; points: number; length: number | null; grams: number | null; onLength: (mm: number | null) => void; onGrams: (g: number | null) => void; onDrop: () => void; onDone: () => void }) {
  return (
    <section className="card mv-setup" aria-label={name}>
      <h2>{name}</h2>
      <Line name="线长"><Grams value={length} label="线长几毫米" unit="毫米" none="没量" onChange={onLength} /><p className="small muted">从第一个点到最后一个点，拉直了量</p></Line>
      <Line name="多重"><Grams value={grams} label="这根线几克" onChange={onGrams} /><p className="small muted">空着，托着它转的舵机就算没查</p></Line>
      <div className="mv-acts">{(points > 0 || length !== null || grams !== null) && <button className="btn" onClick={onDrop}>不要这根线</button>}<button className="btn solid" onClick={onDone}>好了</button></div>
    </section>
  );
}

/** 有舵机的关节带着的件，各多重 */
export function Weights({ rows, motors, unknown, onSay }: { rows: Row[]; /** 有关节选了舵机 */ motors: boolean; /** 标准件库没取到 */ unknown: boolean; onSay: (shas: string[], m: Made | null) => void }) {
  const [open, setOpen] = useState(false);
  const blank = rows.filter((r) => !r.said && r.plain);
  // 铜螺母比钢重，不能跟着算成钢的；硅胶垫不是打印的
  const [prints, metal] = [blank.filter((r) => !r.standard && !/硅胶|橡胶|海绵/.test(r.name)), blank.filter((r) => r.standard && !/铜/.test(r.name))];
  const shas = (all: Row[]) => all.flatMap((r) => r.shas);
  const kinds = (Object.keys(STUFF) as Stuff[]).map((id) => ({ id, name: STUFF[id].name, note: STUFF[id].note }));
  const [big, small] = [rows.filter((r) => !r.standard), rows.filter((r) => r.standard)];
  const left = small.filter((r) => !r.said).length;
  const list = (all: Row[]) => (
    <ul className="mv-weigh">
      {all.map((r) => (
        <li key={r.shas[0]} className={r.plain ? undefined : 'one'}>
          <p className="mv-unsaid">{!r.said && <StatusMark mark="unchecked" size={14} />}<span>{r.name}{r.count > 1 && ` ×${r.count}`}</span></p>
          <div>
            {r.plain && <Menu label={r.said && 'of' in r.said ? STUFF[r.said.of].name : '什么料'} value={r.said && 'of' in r.said ? r.said.of : ''} items={kinds} onPick={(id) => onSay(r.shas, { of: id as Stuff })} />}
            <Grams value={r.said && 'grams' in r.said ? r.said.grams : null} label={`${r.name}一个几克`} each={r.count > 1} onChange={(g) => onSay(r.shas, g === null ? null : { grams: g })} />
          </div>
        </li>
      ))}
    </ul>
  );
  return (
    <aside className="card as-parts mv-joints mv-pick" aria-label="件多重">
      <h2>件多重</h2>
      {!motors ? <p className="small muted mv-note">先给关节选舵机</p> : !rows.length ? <p className="small muted mv-note">{unknown ? '标准件库没取到，不知道哪些没有重量' : '都有重量了'}</p> : <>
        <p className="small muted mv-note">称过最准。只说料的，按空心到实心算，常说不准</p>
        {prints.length > 1 && <div className="mv-note"><Menu label={`这 ${prints.length} 种打印件一起选料`} value="" items={kinds.filter((k) => k.id !== 'steel' && k.id !== 'brass')} onPick={(id) => onSay(shas(prints), { of: id as Stuff })} /></div>}
        {unknown && <p className="small mv-note">标准件库没取到，库里的件没列出来</p>}
        {list(big)}
        {small.length > 0 && <div className="mv-note"><button className="link" aria-expanded={open} onClick={() => setOpen(!open)}>螺丝、销 {small.length} 种{left > 0 && `，${left} 种没说`} {open ? '︿' : '›'}</button>{metal.length > 1 && <button className="btn" onClick={() => { onSay(shas(metal), { of: 'steel' }); setOpen(true); }}>这 {metal.length} 种都是钢的</button>}</div>}
        {open && list(small)}
      </>}
    </aside>
  );
}
