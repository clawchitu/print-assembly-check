// 动作写成几行字来改。边写边读，错了说第几行；点「换上」才算数，原来的能撤销。
import { useMemo, useState } from 'react';
import { type Angles, type Joint, type Motion, driven, legsOf, nameOf, secondsOf } from './motion';
import { ScriptError, fromText, toText } from './script';

/** 引擎一段最多查这么久 */
export const LONGEST = 600;

export function MotionText({ motion, joints, poses, onUse, onClose }: { motion: Motion; joints: Joint[]; poses: Record<string, Angles>; onUse: (m: Motion) => void; onClose: () => void }) {
  const [was] = useState(() => toText(motion, { joints }));
  const [text, setText] = useState(was);
  const got = useMemo((): { m: Motion } | { why: string } => {
    try {
      const m: Motion = { schema: 'pac.motion/1', name: motion.name, ...fromText(text, { joints, poses }), ...(motion.load && { load: motion.load }) }; // 手上拿多重写不成字，原样留着
      const s = secondsOf(legsOf(joints, poses, m));
      return s > LONGEST ? { why: `一共 ${Math.round(s)} 秒，一段最多 ${LONGEST} 秒` } : { m };
    } catch (e) {
      if (!(e instanceof ScriptError)) throw e;
      return { why: `${e.line ? `第 ${e.line} 行，` : ''}${e.message}` };
    }
  }, [text, motion, joints, poses]);
  const [a, b] = driven(joints).map(nameOf);
  const wrong = 'why' in got && text.trim() !== '' ? got.why : '';
  return (
    <div className="mv-text">
      <textarea value={text} rows={Math.max(6, Math.min(16, text.split('\n').length + 1))} spellCheck={false} aria-label="动作，一行一个" aria-invalid={!!wrong} onChange={(e) => setText(e.target.value)} />
      {wrong ? <p className="small bad-text" role="alert">{wrong}</p> : <p className="small muted">一行一个：「{a} 到 60」「{a} 再转 20{b && ` 同时 ${b} 到 30`} 用 3 秒」「等 1」「速度 30」「重复 3 次」，要重复的往里空一格</p>}
      <div className="mv-acts">
        <button className="btn solid" disabled={!('m' in got) || text === was} onClick={() => 'm' in got && onUse(got.m)}>换上</button>
        <button className="btn" onClick={onClose}>算了</button>
      </div>
    </div>
  );
}
