// 动起来：自己的零件要从 pac serve 给的地址打开，松手就查；别处打开的是样例手臂，结果是事先查好的。
import { useEffect, useState } from 'react';
import { Reopen } from '../assemble/Reopen';
import { keyNow } from '../assemble/service';
import { MoveTable } from '../move/MoveTable';
import { OwnMove } from '../move/OwnMove';
import type { Motion } from '../move/motion';
import { type Bundle, checkedFor } from '../move/result';
import { Notice } from './Notice';
import { getJson } from './source';
import { useNarrow } from './useLayout';
import './assemble.css';
import './move.css';

export function Move() {
  const narrow = useNarrow();
  const [own] = useState(() => keyNow() !== null);
  const [sample, setSample] = useState(false);
  useEffect(() => {
    document.title = '动起来｜装配台';
    return () => {
      document.title = '装配台';
    };
  }, []);
  return own && !narrow && !sample ? <Reopen><OwnMove onSample={() => setSample(true)} /></Reopen> : <SampleMove onOwn={own && !narrow ? () => setSample(false) : undefined} />;
}

function SampleMove({ onOwn }: { onOwn?: () => void }) {
  const [data, setData] = useState<Bundle | null>(null);
  const [lost, setLost] = useState(false);
  useEffect(() => {
    getJson<Bundle>('moves/walle_arm.json').then(setData, () => setLost(true));
  }, []);
  if (lost) return <Notice title="零件取不到"><p>检查一下网络，再刷新这一页。</p></Notice>;
  if (!data) return <p className="pad muted" role="status">正在打开…</p>;
  return <Sample given={data} onOwn={onOwn} />;
}
function Sample({ given, onOwn }: { given: Bundle; onOwn?: () => void }) {
  const [{ motion, poses }, set] = useState<{ motion: Motion; poses: Bundle['poses'] }>({ motion: given.motions[0].motion, poses: given.poses });
  return <MoveTable data={{ ...given, poses }} motion={motion} onChange={(m, p) => set((was) => ({ motion: m, poses: p ?? was.poses }))} checked={checkedFor(motion, poses, given)} onOwn={onOwn} />;
}
