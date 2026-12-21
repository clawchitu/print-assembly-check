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
export const useWide = media('(min-width: 1100px)');

/** 元素的外框，大小变了会更新 */
export function useRect(ref: RefObject<HTMLElement | null>): { width: number; height: number; top: number; bottom: number } {
  const [r, set] = useState({ width: 0, height: 0, top: 0, bottom: 0 });
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const read = () => {
      const b = el.getBoundingClientRect();
      set((o) => (o.width === b.width && o.height === b.height && o.top === b.top ? o : { width: b.width, height: b.height, top: b.top, bottom: b.bottom }));
    };
    read();
    const ro = new ResizeObserver(read);
    ro.observe(el);
    return () => ro.disconnect();
  }, [ref]);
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
