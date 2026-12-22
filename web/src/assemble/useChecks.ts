import { useEffect, useMemo, useReducer, useRef, useState } from 'react';
import { type Asked, type Fit, type Guessed, type Known, type OutStep, Sent, askFor, fitsKey, withHeld } from './ask';
import { Checker, type Link, type State, sigOf } from './checker';
import { type Look, check, keyNow, look, readSamples, wait } from './service';
import type { Table } from './table';

const FITS: string[] = ['tight', 'slip', 'loose', 'self_tap', 'heat_set'] satisfies Fit[];
/** 松手以后等这么久再交：连着按几下只查最后那个样子 */
const CALM = 250;

export interface Checks {
  link: Link;
  /** 第 n 步的；没连上时是 null */
  of: (n: number) => State | null;
  /** 第 n 步按什么交的 */
  stepOf: (n: number) => OutStep | null;
  again: () => void;
}

/** 台上每一步查得怎么样。table 是松了手的样子；first 是人正看着的那一步，先查它 */
export function useChecks(table: Table, parts: (Known & { sample?: boolean })[], first: number | null): Checks {
  const [, redraw] = useReducer((n: number) => n + 1, 0);
  const [guessed, setGuessed] = useState<Record<string, Guessed>>({});
  const [sent] = useState(() => new Sent());
  const checker = useRef<Checker | null>(null);
  // 自己传的件传的时候就读好了，样例的要叫它先读
  const sampled = useRef(false);
  sampled.current = parts.some((p) => p.sample);
  /** 引擎看过台面以后又猜出了新的就记下，返回 true：要换上再交 */
  const learn = useRef((_: Asked, __: Look): boolean => false);
  learn.current = (a, { holes }) => {
    const s = withHeld(table).find((x) => String(x.n) === a.step);
    if (!s || a.table.steps.at(-1)!.action !== 'insert') return false;
    // 看的时候又拨动过：说的是旧样子，不往新的上记
    if (sigOf(askFor(table, s.n, parts, sent, guessed)) !== sigOf(a)) return false;
    const key = fitsKey(table, s);
    const next: Guessed = {
      // 填上以后引擎就不再猜这个孔了：以前猜的留着，不然来回换
      fits: { ...guessed[key]?.fits, ...Object.fromEntries(holes.flatMap((h) => (h.suggest && FITS.includes(h.suggest.fit) ? [[`${h.instance}/${h.feature}`, h.suggest.fit as Fit]] : []))) },
      hold: [...new Set(holes.filter((h) => h.secured === false).map((h) => h.instance))],
    };
    const now = askFor(table, s.n, parts, sent, { ...guessed, [key]: next });
    if (sigOf(now) === sigOf(a)) return false;
    setGuessed((g) => ({ ...g, [key]: next }));
    return true;
  };
  if (!checker.current) {
    const lane = `drag-${Math.random().toString(36).slice(2, 10)}`;
    let ready: Promise<void> | null = null;
    checker.current = new Checker(keyNow() !== null, async (asked, signal, seen) => {
      // 样例的件只要读一次；没读成下次再读。读的时候换了样子也接着读，下一次就不用等
      if (sampled.current) ready ??= readSamples(new AbortController().signal).catch((e) => {
        ready = null;
        throw e;
      });
      await ready;
      signal.throwIfAborted();
      const got = await look(asked, signal);
      signal.throwIfAborted();
      seen(got);
      // 猜的换上以后样子就变了，这一次会被叫停；没换成也不干等
      if (learn.current(asked, got)) await wait(2 * CALM + 500, signal);
      return check(asked, lane, signal);
    }, () => redraw());
  }
  const c = checker.current;
  const asked = useMemo(() => (c.link === 'off' ? [] : withHeld(table).map((s) => askFor(table, s.n, parts, sent, guessed))), [c, table, parts, sent, guessed]);
  useEffect(() => {
    const at = asked.findIndex((a) => Number(a.step) === first);
    const list = at < 0 ? asked : [asked[at], ...asked.filter((_, i) => i !== at)];
    const t = setTimeout(() => c.want(list), CALM);
    return () => clearTimeout(t);
  }, [c, asked, first]);
  useEffect(() => () => c.stop(), [c]);

  const states = asked.map((a) => c.stateOf(a));
  return { link: c.link, of: (n) => (c.link === 'off' ? null : states[n - 1] ?? null), stepOf: (n) => asked[n - 1]?.table.steps.at(-1) ?? null, again: () => c.again() };
}
