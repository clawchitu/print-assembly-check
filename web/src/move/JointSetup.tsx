// 设一个关节：哪些件跟着转、能转到几度、用哪种舵机。没设的写「没设」，猜的写「猜」。
import { type ReactNode, useState } from 'react';
import { Menu } from '../ui/Menu';
import { StatusMark } from '../ui/StatusMark';
import type { OwnJoint } from './own';
import { deg } from './result';

type Limits = OwnJoint['limits'];
export interface JointSetupProps {
  joint: OwnJoint;
  /** 跟着转多少是猜的，或者看过以后件翻了面 */
  turnGuessed: boolean;
  /** 它自己现在几度；null：跟着转，还没说转多少 */
  now: number | null;
  /** 正在 3D 里点件 */
  picking: boolean;
  /** 说不准跟谁走的 */
  lost: { id: string; name: string }[];
  servos: { id: string; name: string }[];
  joints: { id: string; label: string }[];
  /** 能让它跟着转的 */
  leads: { id: string; label: string }[];
  /** 跟着它转的叫什么：有就只能自己转 */
  led: string[];
  /** 说不准的那个件自己有转轴：去给它设一个关节 */
  onAxis: (part: string) => void;
  /** null：自己转 */
  onFollow: (lead: string | null) => void;
  onRatio: (v: number) => void;
  onName: (label: string) => void;
  onLimits: (l: Limits) => void;
  onServo: (id: string | undefined) => void;
  onPicking: (on: boolean) => void;
  onAlone: () => void;
  /** 猜的就是对的 */
  onAgree: (what: 'moves' | 'axis') => void;
  /** null：不动 */
  onAssign: (part: string, to: string | null) => void;
  /** 正指着说不准的哪一个 */
  onPoint: (part: string | null) => void;
  onDone: () => void;
  onDrop: () => void;
}
export function JointSetup({ joint: j, turnGuessed, now, picking, lost, servos, joints, leads, led, onAxis, onFollow, onRatio, onName, onLimits, onServo, onPicking, onAlone, onAgree, onAssign, onPoint, onDone, onDrop }: JointSetupProps) {
  const [name, setName] = useState<string | null>(null);
  const [lo, hi] = j.limits;
  const stop = (k: 0 | 1, v: number | null) => onLimits(k ? [lo, v] : [v, hi]);
  const save = () => {
    if (name?.trim() && name.trim() !== j.label) onName(name.trim());
    setName(null);
  };
  const lead = j.follows && joints.find((x) => x.id === j.follows!.joint);
  const ratio = j.follows?.ratio ?? null;
  const wrong = lo !== null && hi !== null && lo >= hi;
  return (
    <section className="card mv-setup" aria-label="这个关节">
      <input className="mv-name" value={name ?? j.label} maxLength={40} aria-label="关节的名字" onChange={(e) => setName(e.target.value)} onBlur={save} onKeyDown={(e) => e.key === 'Enter' && save()} />
      {j.from.axis === 'guess' && <Line name="转轴"><p>在哪是猜的</p><button className="btn" onClick={() => onAgree('axis')}>对，就在这</button></Line>}
      <Line name="跟着转">
        <p>{j.moves.length} 个件{j.from.moves === 'guess' && <span className="small muted">　猜</span>}</p>
        {j.from.moves === 'guess' && <button className="btn" onClick={() => onAgree('moves')}>对，就这些</button>}
        <button className="link" aria-pressed={picking} onClick={() => onPicking(!picking)}>{picking ? '点好了' : '不对，我来点'}</button>
        {picking && j.moves.length > 1 && <button className="link" onClick={onAlone}>只留我点的那个</button>}
      </Line>
      {lost.length > 0 && (
        <div className="mv-lost"><p className="muted">这 {lost.length} 个不知道跟谁走</p><ul>
          {lost.map((p) => (
            <li key={p.id} onPointerEnter={() => onPoint(p.id)} onPointerLeave={() => onPoint(null)} onFocus={() => onPoint(p.id)} onBlur={() => onPoint(null)}>
              <span><StatusMark mark="unchecked" size={14} />{p.name}</span>
              {joints.length > 1 ? (
                <Menu label="跟谁走" value="" items={[...joints.map((x) => ({ id: `=${x.id}`, name: `跟着${x.label}` })), { id: '-', name: '不动' }, { id: '*', name: '它自己有转轴' }]} onPick={(id) => (id === '*' ? onAxis(p.id) : onAssign(p.id, id === '-' ? null : id.slice(1)))} />
              ) : <>
                <button className="btn" aria-label={`${p.name} 跟着转`} onClick={() => onAssign(p.id, j.id)}>跟着转</button>
                <button className="btn" aria-label={`${p.name} 不动`} onClick={() => onAssign(p.id, null)}>不动</button>
                <button className="btn" aria-label={`${p.name} 自己有转轴`} onClick={() => onAxis(p.id)}>有转轴</button>
              </>}
            </li>
          ))}
        </ul></div>
      )}
      <Line name="能转到">
        {([0, 1] as const).map((k) => (
          <p key={k} className="mv-stopline">
            <Degrees value={j.limits[k]} label={k ? '最大几度' : '最小几度'} onChange={(v) => stop(k, v)} />
            <button className="btn" disabled={now === null} aria-label={`${k ? '最大' : '最小'}到这为止：${now === null ? '没设' : deg(now)}`} onClick={() => stop(k, now)}>到这为止</button>
          </p>
        ))}
        {wrong && <p className="small bad-text" role="alert">上面的要比下面的小</p>}
        {j.from.limits === 'guess' && <p className="small muted">按舵机填的</p>}
      </Line>
      {(leads.length > 0 || lead) && (
        <Line name="怎么转">
          <Menu label={lead ? `跟着${lead.label}` : '自己转'} value={lead?.id ?? ''} items={[{ id: '', name: '自己转' }, ...leads.map((x) => ({ id: x.id, name: `跟着${x.label}` }))]} onPick={(id) => id !== (lead?.id ?? '') && onFollow(id || null)} />
        </Line>
      )}
      {led.length > 0 && <Line name="怎么转"><p className="small muted">{led.join('、')}跟着它，它只能自己转</p></Line>}
      {lead && (
        <Line name="转多少">
          <p className="mv-ratio">{lead.label}转 1°，它转 <Ratio value={ratio} onChange={onRatio} />{ratio !== null && <button className="btn" onClick={() => onRatio(-ratio)}>换方向</button>}{ratio !== null && turnGuessed && <span className="small muted">猜</span>}</p>
          {ratio !== null && turnGuessed && <button className="btn" onClick={() => onRatio(ratio)}>对，就这么转</button>}
        </Line>
      )}
      {servos.length > 0 && !lead && (
        <Line name="舵机">
          <Menu label={servos.find((s) => s.id === j.servo)?.name ?? '没有舵机'} value={j.servo ?? ''} items={[...servos, { id: '', name: '没有舵机' }]} onPick={(id) => onServo(id || undefined)} />
        </Line>
      )}
      <div className="mv-acts">
        <button className="btn solid" disabled={!!lead && ratio === null} onClick={onDone}>设好了</button>
        <button className="btn" onClick={onDrop}>不要这个关节</button>
      </div>
    </section>
  );
}
const Line = ({ name, children }: { name: string; children: ReactNode }) => <div className="mv-line"><span className="muted">{name}</span><div>{children}</div></div>;

/** 几比几；打错了回到原来的 */
function Ratio({ value, onChange }: { value: number | null; onChange: (v: number) => void }) {
  const [draft, setDraft] = useState<string | null>(null);
  const save = () => {
    const v = Number((draft ?? '').replace('−', '-'));
    if (draft?.trim() && v && v !== value) onChange(v);
    setDraft(null);
  };
  return <span className="mv-num">{value === null && draft === null && <StatusMark mark="unchecked" size={14} />}<input inputMode="decimal" placeholder="没设" value={draft ?? (value === null ? '' : String(Math.round(value * 1e4) / 1e4).replace('-', '−'))} aria-label="它转几度" onChange={(e) => setDraft(e.target.value)} onBlur={save} onKeyDown={(e) => e.key === 'Enter' && save()} />°</span>;
}

/** 没填的写「没设」。打到一半的（「-」）先留着，离开时还不成数就回到原来的 */
function Degrees({ value, label, onChange }: { value: number | null; label: string; onChange: (v: number | null) => void }) {
  const [draft, setDraft] = useState<string | null>(null);
  const save = () => {
    const v = draft?.trim() ? Number(draft.replace('−', '-')) : null;
    if (draft !== null && (v === null || (Number.isFinite(v) && Math.abs(v) <= 3600)) && v !== value) onChange(v);
    setDraft(null);
  };
  return (
    <span className="mv-num">
      {value === null && draft === null && <StatusMark mark="unchecked" size={14} />}
      <input inputMode="decimal" value={draft ?? (value === null ? '' : String(Math.round(value * 10) / 10))} placeholder="没设" aria-label={label} onChange={(e) => setDraft(e.target.value)} onBlur={save} onKeyDown={(e) => e.key === 'Enter' && save()} />°
    </span>
  );
}

/** 一整圈的大滑块：限位外面是虚线 */
export function Dial({ v, limits, name, onTurn, note }: { v: number; limits: Limits; name: string; onTurn: (v: number) => void; /** 拖的不是正在设的这个，说清楚 */ note?: string }) {
  const at = (x: number) => Math.max(0, Math.min(100, ((x + 180) / 360) * 100));
  const [lo, hi] = [limits[0] ?? -180, limits[1] ?? 180];
  return (
    <div className="mv-dial">
      {note && <p className="small mv-both">{note}</p>}
      <span className="small muted">−180°</span>
      <div>
        <i className="open" style={{ left: 0, width: `${at(lo)}%` }} /><i style={{ left: `${at(lo)}%`, width: `${Math.max(0, at(hi) - at(lo))}%` }} /><i className="open" style={{ left: `${at(hi)}%`, width: `${100 - at(hi)}%` }} />
        <input type="range" min={-180} max={180} value={v} aria-label={`${name}转到几度`} aria-valuetext={deg(v)} onChange={(e) => onTurn(Number(e.target.value))} />
      </div>
      <span className="small muted">180°</span>
    </div>
  );
}
