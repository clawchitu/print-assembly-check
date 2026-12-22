// 动作存成文件、从文件读回来。读错了说是第几行，原来的动作不动。
import { useRef, useState } from 'react';
import { Menu } from '../ui/Menu';
import { type Angles, type Joint, type Motion, secondsOf, legsOf } from './motion';
import { ScriptError, read, toFile, toTimes } from './script';

/** 引擎一段最多查这么久 */
const LONGEST = 600;
const ITEMS = [{ id: 'in', name: '从文件读…', note: '动作文件，或者「时间, 各关节几度」的表' }, { id: 'file', name: '存成动作文件' }, { id: 'times', name: '存成「时间, 角度」的表' }];

export function MotionFiles({ motion, joints, poses, onLoad }: { motion: Motion; joints: Joint[]; poses: Record<string, Angles>; onLoad: (m: Motion) => void }) {
  const input = useRef<HTMLInputElement>(null);
  const [wrong, setWrong] = useState('');
  const known = { joints, poses };
  const take = async (f: File) => {
    try {
      const got = read(await f.text(), known);
      const m: Motion = { schema: 'pac.motion/1', ...got, name: got.name ?? (f.name.replace(/\.\w+$/, '').trim().slice(0, 60) || motion.name) };
      if (secondsOf(legsOf(joints, poses, m)) > LONGEST) throw new ScriptError(0, `一段最多 ${LONGEST} 秒`);
      setWrong('');
      onLoad(m);
    } catch (e) {
      setWrong(e instanceof ScriptError ? `${f.name} 读不了：${e.line ? `第 ${e.line} 行，` : ''}${e.message}` : `${f.name} 读不了`);
    }
  };
  const save = (text: string, end: string, type: string) => {
    const a = Object.assign(document.createElement('a'), { href: URL.createObjectURL(new Blob([text], { type })), download: `${motion.name.replace(/[\\/:*?"<>|]/g, ' ')}${end}` });
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  };
  return (
    <>
      <Menu label="文件" value="" items={motion.rows.length ? ITEMS : ITEMS.slice(0, 1)} onPick={(id) => {
        if (id === 'in') return input.current!.click();
        // 表格软件要靠开头这个记号才知道是中文
        if (id === 'times') return save(`\ufeff${toTimes(motion, known)}\n`, '.csv', 'text/csv');
        save(toFile(motion, known), '.json', 'application/json');
      }} />
      <input ref={input} type="file" accept=".json,.csv,.txt" hidden aria-label="选动作文件" onChange={(e) => { const [f] = e.target.files!; e.target.value = ''; if (f) void take(f); }} />
      {wrong && <p className="small bad-text" role="alert">{wrong} <button className="link" onClick={() => setWrong('')}>知道了</button></p>}
    </>
  );
}
