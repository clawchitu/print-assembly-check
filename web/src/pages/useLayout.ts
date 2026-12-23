import { type RefObject, useEffect, useState, useSyncExternalStore } from 'react';

const media = (query: string) => {
  const listen = (fn: () => void) => {
    const m = matchMedia(query);
    m.addEventListener('change', fn);
    return () => m.removeEventListener('change', fn);
  };
  return () => useSyncExternalStore(listen, () => matchMedia(query).matches);
};
export const useNarrow = media('(max-width: 760px)');
/** 三栏摆不开的小窗口：右边那张卡收窄，挪到标题下面（assemble.css 里同一个数） */
export const useTight = media('(max-width: 1000px)');
export const useWide = media('(min-width: 1100px)');

/** 元素的外框，大小变了会更新 */
export function useRect(ref: RefObject<HTMLElement | null>): { width: number; height: number; top: number; bottom: number } {
  const [r, set] = useState({ width: 0, height: 0, top: 0, bottom: 0 });
  // 元素可能后来才出现（手机横过来变成桌面排法），所以每次画完看一眼换没换
  const [el, setEl] = useState<HTMLElement | null>(null);
  useEffect(() => {
    if (ref.current !== el) setEl(ref.current);
  });
  useEffect(() => {
    if (!el) return;
    const read = () => {
      const b = el.getBoundingClientRect();
      set((o) => (o.width === b.width && o.height === b.height && o.top === b.top ? o : { width: b.width, height: b.height, top: b.top, bottom: b.bottom }));
    };
    read();
    const ro = new ResizeObserver(read);
    ro.observe(el);
    return () => ro.disconnect();
  }, [el]);
  return r;
}

/** 只提示一次的话：用过就记在本机。存不了（隐私模式）就当没用过 */
export function useOnce(key: string): { used: boolean; done: () => void } {
  const name = `pac:${key}`;
  const [used, set] = useState(() => {
    try {
      return !!localStorage.getItem(name);
    } catch {
      return false;
    }
  });
  return {
    used,
    done: () => {
      set(true);
      try {
        localStorage.setItem(name, '1');
      } catch {}
    },
  };
}
