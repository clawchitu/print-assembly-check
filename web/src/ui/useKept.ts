// 换一页不丢的状态：拼装页和动起来说的是同一张台面。在这个标签页里；自己的零件另外记一份，刷新不丢（assemble/saved.ts）。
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
export type Kept = Record<string, unknown>;
const tell = () => { for (const fn of [...subs]) fn(); };
/** 一次换几样；undefined 是忘掉 */
export const keepAll = (all: Kept) => { for (const [k, v] of Object.entries(all)) { if (v === undefined) kept.delete(k); else kept.set(k, v); } tell(); };
/** 有一样变了就叫一声 */
export const onKept = listen;
/** 全忘掉，从头来 */
export const forget = () => { kept.clear(); tell(); };

/** 和 useState 一样用。页面关了还能接着写：正在传的零件，换了页也会到 */
export function useKept<T>(key: string, first: T | (() => T)): [T, (next: SetStateAction<T>) => void] {
  if (!kept.has(key)) kept.set(key, typeof first === 'function' ? (first as () => T)() : first);
  const value = useSyncExternalStore(listen, () => kept.get(key) as T);
  const set = useCallback((next: SetStateAction<T>) => {
    const was = kept.get(key) as T;
    const now = typeof next === 'function' ? (next as (was: T) => T)(was) : next;
    if (Object.is(was, now)) return;
    kept.set(key, now);
    tell();
  }, [key]);
  return [value, set];
}
