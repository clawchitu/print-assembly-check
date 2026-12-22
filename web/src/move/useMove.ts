// 一段动作交给这台电脑上的引擎查：松手就查，改了就停掉旧的，改回去结果马上就在。
import { useEffect, useReducer, useRef } from 'react';
import { Checker, type Link, type State, sigOf } from '../assemble/checker';
import { checkMove } from '../assemble/service';
import type { AskedMove } from './own';
import type { MotionReport, Now } from './result';

/** 松手以后等这么久再交：连着拖几下只查最后那个样子 */
const CALM = 400;

export interface Moving {
  link: Link;
  state: State<MotionReport> | null;
  stop: () => void;
  again: () => void;
}
export function useMove(asked: AskedMove | null): Moving {
  const [, redraw] = useReducer((n: number) => n + 1, 0);
  const checker = useRef<Checker<AskedMove, MotionReport> | null>(null);
  if (!checker.current) {
    const lane = `move-${Math.random().toString(36).slice(2, 10)}`;
    checker.current = new Checker(true, (a, signal) => checkMove(a, lane, signal), () => redraw());
  }
  const c = checker.current;
  const sig = asked && sigOf(asked);
  useEffect(() => {
    const t = setTimeout(() => c.want(asked ? [asked] : []), CALM);
    return () => clearTimeout(t);
  }, [c, sig]);
  useEffect(() => () => c.stop(), [c]);
  const state = asked && c.stateOf(asked);
  useEffect(() => {
    if (state?.at !== 'busy') return;
    const t = setInterval(redraw, 1000);
    return () => clearInterval(t);
  }, [state?.at]);
  return {
    link: c.link, state,
    stop: () => asked && c.skip(asked),
    again: () => asked && c.retry(asked),
  };
}

/** 还没有结果的时候说什么。null：有结果 */
export function sayNow({ link, state }: Pick<Moving, 'link' | 'state'>, joints: boolean, rows: boolean, lost: string[] = [], unset: string[] = []): Now | null {
  if (state?.at === 'done') return null;
  if (!joints) return { word: '还没告诉它哪里会转', why: '', how: '' };
  if (!rows) return { word: '还没排动作', why: '', how: '拖左边的滑块摆个样子，点「记下现在的样子」' };
  if (lost.length) return { word: '没查', why: `${lost.slice(0, 2).join('、')}${lost.length > 2 ? `等 ${lost.length} 个件` : ''}不知道跟谁走`, how: '说了才能查' };
  if (unset.length) return { word: '没查', why: `还没说${unset.slice(0, 2).join('、')}跟着转多少`, how: '说了才能查' };
  if (link === 'gone') return { word: '没查', why: '连不上这台电脑上的检查程序了。排好的都还在', how: '看看终端里它还开着没有，再试一次' };
  if (link === 'key') return { word: '没查', why: '检查程序重开过，这一页的口令过期了', how: '从终端里新的地址再打开一次' };
  if (state?.at === 'stopped') return { word: '没查', why: '你叫停了', how: '' };
  if (state?.at === 'failed') return { word: '没查成', why: state.why.replace(/。$/, '') || '检查程序没给出结果', how: '' };
  const secs = state?.at === 'busy' ? Math.floor((Date.now() - state.since) / 1000) : 0;
  return { word: secs ? `正在查… ${secs < 60 ? '' : `${Math.floor(secs / 60)} 分 `}${secs % 60} 秒` : '正在查…', why: '整段从头到尾算一遍，件多的要一两分钟', how: '' };
}
