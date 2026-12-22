import { useEffect, useMemo, useReducer, useRef, useState } from 'react';
import { type Asked, type Fit, type Guessed, type Known, type OutStep, Sent, askFor, fitsKey, withHeld } from './ask';
import { type Found, type Trying, airGuesses, airSteps, clashOf, findAir } from './air';
import { Checker, type Link, type State, sigOf } from './checker';
import { type Checked, type Look, check, keyNow, look, readSamples, wait } from './service';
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
  /** 第 n 步贴死了会撞：留多少空就不撞；none 是都试过了还撞，stopped 是没试完：人叫停的，或者试到一半没查成 */
  airOf: (n: number) => Found | 'none' | 'stopped' | null;
  /** 第 n 步不查了 */
  stop: (n: number) => void;
  /** 不试了；再试 */
  stopAir: (n: number) => void;
  tryAir: (n: number) => void;
  again: () => void;
}

/** 台上每一步查得怎么样。table 是松了手的样子；first 是人正看着的那一步，先查它 */
export function useChecks(table: Table, parts: (Known & { sample?: boolean })[], first: number | null, onAir: (f: Found, n: number) => boolean = () => true): Checks {
  const [, redraw] = useReducer((n: number) => n + 1, 0);
  const [guessed, setGuessed] = useState<Record<string, Guessed>>({});
  const [sent] = useState(() => new Sent());
  const checker = useRef<Checker | null>(null);
  // 自己传的件传的时候就读好了，样例的要叫它先读
  const sampled = useRef(false);
  sampled.current = keyNow() !== null && parts.some((p) => p.sample);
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
    checker.current = new Checker(keyNow() !== null || parts.every((p) => p.sample), async (asked, signal, seen) => {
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
  // 叫停的步记的是人摆的样子：引擎后来又猜出松紧、填上再交，不算人改了，照旧停着
  const [halted] = useState(() => new Set<string>());
  const plain = (n: number) => sigOf(askFor(table, n, parts, sent));
  useEffect(() => {
    if (halted.size) for (const a of asked) if (halted.has(plain(Number(a.step)))) c.skip(a);
    const at = asked.findIndex((a) => Number(a.step) === first);
    const list = at < 0 ? asked : [asked[at], ...asked.filter((_, i) => i !== at)];
    const t = setTimeout(() => c.want(list), CALM);
    return () => clearTimeout(t);
  }, [c, asked, first]);
  useEffect(() => () => c.stop(), [c]);

  const raw = asked.map((a) => c.stateOf(a));
  // 到位就撞的：先试试留一点空还撞不撞，试完才下结论。同一个样子只试一次，人撤销回来就不再替他改。
  // 只看这一步和它以前的样子：试的时候接着往后拼、放新件进来，都不打断
  const [tried] = useState(() => new Map<string, Found | 'none' | 'stopped'>());
  const [told] = useState(() => new Set<string>());
  const [trying, setTrying] = useState<Trying | null>(null);
  const recorded = asked.slice(0, table.steps.length);
  const stuck = c.link !== 'on' ? [] : recorded.flatMap((a, i) => {
    const s = raw[i];
    const clash = s.at === 'done' ? clashOf(s.got) : [];
    return clash.length && !tried.has(sigOf(a)) && airSteps(table, i + 1, clash).length ? [{ n: i + 1, clash, sig: sigOf(a) }] : [];
  });
  const job = stuck[0];
  const [since] = useState(() => new Map<string, number>());
  useEffect(() => {
    if (!job) return;
    const stop = new AbortController();
    const lane = `air-${Math.random().toString(36).slice(2, 10)}`;
    const ask = (t: Table, n: number) => askFor(t, n, parts, sent, guessed);
    findAir(table, job.n, job.clash, ask, async (a) => {
      stop.signal.throwIfAborted();
      return check(a, lane, stop.signal);
    }, (x) => !stop.signal.aborted && setTrying(x)).then((f) => f ?? 'none' as const, () => 'stopped' as const).then((f) => {
      if (stop.signal.aborted) return;
      tried.set(job.sig, f);
      redraw();
    });
    return () => {
      stop.abort();
      setTrying(null);
    };
  }, [job?.sig]);
  // 试出来的换上去。人手里正拿着东西就等他放下；一次换一处，换完样子变了再看下一处
  useEffect(() => {
    for (const [i, a] of recorded.entries()) {
      const f = tried.get(sigOf(a));
      if (!f || typeof f === 'string' || told.has(sigOf(a))) continue;
      if (onAir(f, i + 1)) told.add(sigOf(a));
      return;
    }
  });
  for (const x of stuck) if (!since.has(x.sig)) since.set(x.sig, Date.now());
  const states = raw.map((s, i): State => (stuck.some((x) => x.n === i + 1) ? { at: 'busy', since: since.get(sigOf(asked[i]))!, trying: (job.n === i + 1 && trying) || 'queued' } : s.at === 'done' ? { at: 'done', got: guessedAir(s.got, airGuesses(table, i + 1)) } : s));
  return {
    link: c.link,
    of: (n) => (c.link === 'off' ? null : states[n - 1] ?? null),
    stepOf: (n) => asked[n - 1]?.table.steps.at(-1) ?? null,
    airOf: (n) => (asked[n - 1] ? tried.get(sigOf(asked[n - 1])) ?? null : null),
    again: () => { halted.clear(); c.again(); },
    stop: (n) => { halted.add(plain(n)); c.skip(asked[n - 1]); },
    stopAir: (n) => { tried.set(sigOf(asked[n - 1]), 'stopped'); redraw(); },
    tryAir: (n) => { tried.delete(sigOf(asked[n - 1])); since.delete(sigOf(asked[n - 1])); redraw(); },
  };
}

/** 留的空是猜的：引擎不知道，记到它列的那几处里。同一份结果同一个对象，画的时候不用重算 */
const added = new WeakMap<Checked, Map<string, Checked>>();
function guessedAir(got: Checked, more: string[]): Checked {
  if (!more.length) return got;
  const all = added.get(got) ?? added.set(got, new Map()).get(got)!;
  const key = more.join();
  if (!all.has(key)) all.set(key, { ...got, guessed: [...got.guessed, ...more] });
  return all.get(key)!;
}
