// 刷新以后先把上次的台面取回来，再给这一页用。
import { type ReactNode, useEffect } from 'react';
import { Notice } from '../pages/Notice';
import { useKept } from '../ui/useKept';
import { LostParts, forgetSaved, hasSaved, openSaved } from './saved';
import { ServiceError } from './service';

type Opening = { at: 'busy' } | { at: 'bad'; why: string } | null;
const why = (e: unknown) => (e instanceof ServiceError ? '连不上这台电脑上的检查程序。看看终端里它还开着没有'
  : e instanceof LostParts ? `检查程序那边找不到 ${e.names.join('、')} 了，要重新放进来` : '存的台面读不出来');
let going: Promise<void> | null = null;

export function Reopen({ children }: { children: ReactNode }) {
  const [state, set] = useKept<Opening>('opening', () => (hasSaved() ? { at: 'busy' } : null));
  useEffect(() => {
    if (state?.at !== 'busy') return;
    // 取到一半换了页，接着用同一次的
    going ??= openSaved().finally(() => { going = null; });
    going.then(() => set(null), (e) => set({ at: 'bad', why: why(e) }));
  }, [state?.at]);
  if (state?.at === 'busy') return <p className="pad muted" role="status">正在取回上次的台面…</p>;
  if (state?.at === 'bad') {
    return (
      <Notice title="上次的台面取不回来">
        <p>{state.why}。</p>
        <p className="as-row"><button className="btn solid" onClick={() => set({ at: 'busy' })}>再试一次</button><button className="btn" onClick={() => { forgetSaved(); set(null); }}>重新开始</button></p>
      </Notice>
    );
  }
  return children;
}
