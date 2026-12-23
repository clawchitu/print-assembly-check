// 装配包里写的步骤整套查一遍（docs/serve-check.md「整个装配包」）：和 pac check 同一段代码、同一种报告。台上摆的、改的不算在里面。
import { useEffect, useState } from 'react';
import { buildModel } from '../model/model';
import { KIND_LABEL, countKinds, overviewOf } from '../model/overview';
import type { RawAssembly, RawReport } from '../model/types';
import type { Said } from './notDrawn';
import { ServiceError, keyNow, wait, wholeOf, wholeJob, wholeReport, startWhole, stopWhole } from './service';

/** 台上是从哪个装配包打开的。why：它的步骤查不了，为什么 */
export interface Pack { key: string; name: string; why?: string }
/** 检查程序说的 */
export interface About {
  key: string;
  /** 计划里写了几步；没写计划是 null */
  steps: number | null;
  /** 写了做法的有几个。一个都没有就没什么可查 */
  actions: number;
  parts: Record<string, { label: string; sha256: string }>;
  /** 没画进来的东西，包里怎么说的。没说过是空的；旧格式没有这一栏，是 null */
  not_drawn: Said | Record<string, never> | null;
  /** 旧格式的话，怎么转成写得了的：检查程序的原话 */
  not_drawn_why?: string | null;
  job: string | null;
  result: { report_id: string; checked_at: string } | null;
}
export interface WholeJob { id: string; status: 'queued' | 'running' | 'done' | 'failed' | 'cancelled'; error?: string | null; at?: number; of?: number }
export interface Told { report: RawReport; assembly: RawAssembly; checked_at: string; boxes: Record<string, [[number, number, number], [number, number, number]]> }

export type Whole =
  | { at: 'wait' }
  | { at: 'lost' }
  /** 连不上，或者它说不行 */
  | { at: 'gone'; why: string }
  | { at: 'ready'; about: About; note: string }
  | { at: 'busy'; about: About; job: WholeJob }
  | { at: 'done'; about: About; id: string; when: string; says: string; fresh: boolean; /** 引擎点名的：插头、舵机的线没说在哪 */ cables: string[] };

/** 「12 月 22 日 14:05」，照这台电脑的时间 */
export function whenText(iso: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? '' : `${d.getMonth() + 1} 月 ${d.getDate()} 日 ${d.getHours()}:${String(d.getMinutes()).padStart(2, '0')}`;
}
/** 数的是步，和报告页顶上一样 */
export function saysOf({ report, assembly }: Pick<Told, 'report' | 'assembly'>): string {
  const model = buildModel({ id: report.report_id ?? '', report, assembly, meshes: {} });
  return [...countKinds(overviewOf(model)).map(({ kind, n }) => `${KIND_LABEL[kind]} ${n}`), ...(model.planKnown ? [] : ['一共几步没写'])].join('，');
}

/** 查到哪了、上次查的怎么样。换一页、刷新都接得上：都问检查程序，不自己记 */
export function useWhole(key: string, ask = false): { now: Whole; start: () => void; stop: () => void; retry: () => void } {
  const [now, set] = useState<Whole>({ at: 'wait' });
  const [turn, again] = useState({ n: 0, ask });
  useEffect(() => {
    const cut = new AbortController();
    const say = (w: Whole) => { if (!cut.signal.aborted) set(w); };
    const go = async () => {
      let about = await wholeOf(key, cut.signal);
      let note = '';
      let fresh = false;
      if (turn.ask || about.job) {
        let job = turn.ask ? await startWhole(key) : await wholeJob(about.job!, cut.signal);
        for (let lost = 0; job.status === 'queued' || job.status === 'running';) {
          say({ at: 'busy', about, job });
          await wait(700, cut.signal);
          try {
            job = await wholeJob(job.id, cut.signal);
            lost = 0;
          } catch (e) {
            if (!(e instanceof ServiceError) || e.kind !== 'gone' || ++lost >= 3) throw e;
          }
        }
        note = job.status === 'failed' ? job.error || '没查成，没有报告' : job.status === 'cancelled' ? '停了，没有报告' : '';
        fresh = job.status === 'done';
        about = await wholeOf(key, cut.signal);
      }
      if (!about.result) return say({ at: 'ready', about, note });
      const { report_id: id, checked_at } = about.result;
      const got = await wholeReport(id, cut.signal);
      const lost = (got.report.items.find((i) => i.id === 'package.not_drawn')?.details as { no_cable?: unknown } | undefined)?.no_cable;
      say({ at: 'done', about, id, when: whenText(checked_at), says: saysOf(got), fresh, cables: Array.isArray(lost) ? lost.map(String) : [] });
    };
    go().catch((e) => say(e instanceof ServiceError && e.status === 404 ? { at: 'lost' } : { at: 'gone', why: e instanceof ServiceError && e.kind === 'refused' ? `没查成：${e.message || '检查程序回的东西看不懂'}` : '连不上这台电脑上的检查程序' }));
    return () => cut.abort();
  }, [key, turn]);
  return {
    now,
    start: () => again((t) => ({ n: t.n + 1, ask: true })),
    /** 只是再问一次，不是再查一遍 */
    retry: () => { set({ at: 'wait' }); again((t) => ({ n: t.n + 1, ask: false })); },
    stop: () => { if (now.at === 'busy') void stopWhole(now.job.id).catch(() => {}); },
  };
}

/** 自己查过的那份报告；这台电脑上没有、连不上都是 null，照旧去站里找 */
export async function ownReport(id: string): Promise<Told | null> {
  if (keyNow() === null) return null;
  const got = await wholeReport(id, new AbortController().signal).catch(() => null);
  return got?.report?.report_id === id ? got : null;
}
