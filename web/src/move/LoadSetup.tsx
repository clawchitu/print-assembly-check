// 重量和电压：哪面朝下、舵机几伏、手上拿多重、每个件多重。没说的写「没说」，靠它的那几条就是未查。
import { type ReactNode, useState } from 'react';
import { Menu } from '../ui/Menu';
import { StatusMark } from '../ui/StatusMark';
import { type Made, type Row, STUFF, type Stuff } from './load';

const Line = ({ name, children }: { name: string; children: ReactNode }) => <div className="mv-line"><span className="muted">{name}</span><div>{children}</div></div>;
const Unsaid = ({ children }: { children: ReactNode }) => <p className="small mv-unsaid"><StatusMark mark="unchecked" size={14} /><span>{children}</span></p>;

/** 几克。空着就是没说；打错了回到原来的 */
function Grams({ value, label, onChange }: { value: number | null; label: string; onChange: (g: number | null) => void }) {
  const [draft, setDraft] = useState<string | null>(null);
  const save = () => {
    const v = draft?.trim() ? Number(draft) : null;
    if (draft !== null && v !== value && (v === null || (v > 0 && v <= 1e5))) onChange(v);
    setDraft(null);
  };
  return <span className="mv-num"><input inputMode="decimal" value={draft ?? value ?? ''} placeholder="没称" aria-label={label} onChange={(e) => setDraft(e.target.value)} onBlur={save} onKeyDown={(e) => e.key === 'Enter' && save()} />克</span>;
}

export interface LoadSetupProps {
  up: 'said' | 'stale' | null;
  volts: number | null;
  choices: { volts: number; lacks: string[] }[];
  /** null：没说；grams 0 是空手 */
  hand: { grams: number; on: string | null } | null;
  /** 有关节选了舵机 */
  motors: boolean;
  /** 正等着人在 3D 里点拿在哪 */
  pointing: boolean;
  onVolts: (v: number) => void;
  onHand: (grams: number | null) => void;
  onPoint: () => void;
  onDone: () => void;
}
export function LoadSetup({ up, volts, choices, hand, motors, pointing, onVolts, onHand, onPoint, onDone }: LoadSetupProps) {
  const odd = choices.filter((c) => c.lacks.length);
  return (
    <section className="card mv-setup" aria-label="重量和电压">
      <Line name="朝下">{up === 'said' ? <p>选好了。要换就点别的圈</p> : <Unsaid>{up ? '件转过方向，再点一次' : '在 3D 里点朝下那面的圈'}</Unsaid>}</Line>
      <Line name="电压">
        {choices.length ? <>
          <p className="small muted">电池快用完时几伏</p>
          <p className="mv-volts">{choices.map((c) => <button key={c.volts} className="btn" disabled={c.lacks.length > 0} aria-pressed={volts === c.volts} onClick={() => onVolts(c.volts)}>{c.volts} V</button>)}</p>
          {odd.map((c) => <p key={c.volts} className="small muted">{c.lacks.join('、')}没有 {c.volts} V 的数</p>)}
          {volts !== null && !choices.some((c) => c.volts === volts && !c.lacks.length) && <Unsaid>写的是 {volts} V，舵机没有这个数</Unsaid>}
        </> : <p className="small muted">{motors ? '装配包里这几款舵机没写堵转力矩，要写进去才能算' : '先给关节选舵机'}</p>}
      </Line>
      <Line name="手上拿">
        <p className="mv-volts"><button className="btn" aria-pressed={hand?.grams === 0} onClick={() => onHand(0)}>空手</button><Grams value={hand?.grams || null} label="手上拿几克" onChange={onHand} /></p>
        {!!hand?.grams && (pointing || !hand.on ? <Unsaid>在 3D 里点一下拿在哪，按重心在那一点算</Unsaid> : <p>拿在{hand.on} <button className="link" onClick={onPoint}>换个地方</button></p>)}
      </Line>
      <div className="mv-acts"><button className="btn solid" onClick={onDone}>好了</button></div>
    </section>
  );
}

/** 有舵机的关节带着的件，各多重 */
export function Weights({ rows, motors, onSay }: { rows: Row[]; /** 有关节选了舵机 */ motors: boolean; onSay: (shas: string[], m: Made | null) => void }) {
  const [open, setOpen] = useState(false);
  const blank = rows.filter((r) => !r.said && r.plain);
  // 铜螺母比钢重，不能跟着算成钢的
  const [prints, metal] = [blank.filter((r) => !r.standard), blank.filter((r) => r.standard && !/铜/.test(r.name))];
  const shas = (all: Row[]) => all.map((r) => r.sha);
  const kinds = (Object.keys(STUFF) as Stuff[]).map((id) => ({ id, name: STUFF[id].name }));
  const [big, small] = [rows.filter((r) => !r.standard), rows.filter((r) => r.standard)];
  const left = small.filter((r) => !r.said).length;
  const list = (all: Row[]) => (
    <ul className="mv-weigh">
      {all.map((r) => (
        <li key={r.sha}>
          <p className="mv-unsaid">{!r.said && <StatusMark mark="unchecked" size={14} />}<span>{r.name}{r.count > 1 && ` ×${r.count}`}</span></p>
          <div>
            {r.plain && <Menu label={r.said && 'of' in r.said ? STUFF[r.said.of].name : '什么料'} value={r.said && 'of' in r.said ? r.said.of : ''} items={kinds} onPick={(id) => onSay([r.sha], { of: id as Stuff })} />}
            <Grams value={r.said && 'grams' in r.said ? r.said.grams : null} label={`${r.name}一个几克`} onChange={(g) => onSay([r.sha], g === null ? null : { grams: g })} />
          </div>
        </li>
      ))}
    </ul>
  );
  return (
    <aside className="card as-parts mv-joints mv-pick" aria-label="件多重">
      <h2>件多重</h2>
      {!motors ? <p className="small muted mv-note">先给关节选舵机</p> : !rows.length ? <p className="small muted mv-note">都有重量了</p> : <>
        <p className="small muted mv-note">称过最准。只说是什么料的，按 0 到实心之间算，常常说不准</p>
        {prints.length > 1 && <div className="mv-note"><Menu label={`这 ${prints.length} 种都是打印的`} value="" items={kinds.filter((k) => k.id !== 'steel' && k.id !== 'brass')} onPick={(id) => onSay(shas(prints), { of: id as Stuff })} /></div>}
        {list(big)}
        {small.length > 0 && <div className="mv-note"><button className="link" aria-expanded={open} onClick={() => setOpen(!open)}>螺丝、销这类 {small.length} 种{left > 0 && `，${left} 种没说`} {open ? '︿' : '›'}</button>{metal.length > 1 && <button className="btn" onClick={() => onSay(shas(metal), { of: 'steel' })}>这 {metal.length} 种都是钢的</button>}</div>}
        {open && list(small)}
      </>}
    </aside>
  );
}
