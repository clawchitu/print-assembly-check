// 换一页不丢的状态：拼装页和动起来说的是同一张台面。只在这个标签页里，刷新就没了。
import { type SetStateAction, useCallback, useSyncExternalStore } from 'react';

const kept = new Map<string, unknown>();
const subs = new Set<() => void>();
const listen = (fn: () => void) => {
  subs.add(fn);
  return () => void subs.delete(fn);
};

/** 镜头，两页共用 */
export const VIEW_KEY = 'view';
export const keptNow = <T>(key: string) => kept.get(key) as T | undefined;
export const keep = (key: string, value: unknown) => void kept.set(key, value);
/** 全忘掉。只有测试要用 */
export const forget = () => kept.clear();

/** 和 useState 一样用。页面关了还能接着写：正在传的零件，换了页也会到 */
export function useKept<T>(key: string, first: T | (() => T)): [T, (next: SetStateAction<T>) => void] {
  if (!kept.has(key)) kept.set(key, typeof first === 'function' ? (first as () => T)() : first);
  const value = useSyncExternalStore(listen, () => kept.get(key) as T);
  const set = useCallback((next: SetStateAction<T>) => {
    const was = kept.get(key) as T;
    const now = typeof next === 'function' ? (next as (was: T) => T)(was) : next;
    if (Object.is(was, now)) return;
    kept.set(key, now);
    for (const fn of [...subs]) fn();
  }, [key]);
  return [value, set];
}
