// 这台电脑上的检查程序（pac serve）。口令在它给的地址里 `#key=` 后面，拿不到口令就一个请求也不发。
import type { RawAssembly, RawReport, Vec3 } from '../model/types';
import type { Asked } from './ask';

const KEY = 'pac.key';
/** 只有它自己端出来的页面才认口令：别的网站上的，拿了也不能往外发 */
const isLocal = () => ['127.0.0.1', 'localhost', '[::1]'].includes(location.hostname);
let kept: string | null = null;

const inAddress = () => (isLocal() ? /^#key=([\w-]+)$/.exec(location.hash) : null);
export const hasKey = () => inAddress() !== null;
/** 口令和报告页的问题号在同一个位置：认路之前先取走，从地址里去掉。拿到新的返回 true */
export function takeKey(): boolean {
  const m = inAddress();
  if (!m) return false;
  kept = m[1];
  try {
    sessionStorage.setItem(KEY, kept);
  } catch {
    // 不让存的浏览器：这一页还能用，刷新以后要从原来的地址再开
  }
  history.replaceState(null, '', location.pathname + location.search);
  return true;
}
export function keyNow(): string | null {
  if (!isLocal()) return null;
  try {
    return kept ?? sessionStorage.getItem(KEY);
  } catch {
    return kept;
  }
}

/** gone：连不上了；key：口令不对；refused：它说不行，text 是它的原话 */
export class ServiceError extends Error {
  constructor(readonly kind: 'gone' | 'key' | 'refused', message = '') {
    super(message);
  }
}
async function call<T>(path: string, init: RequestInit = {}): Promise<T> {
  const key = keyNow();
  if (key === null) throw new ServiceError('key');
  let r: Response;
  try {
    r = await fetch(path, { ...init, headers: { ...init.headers, 'X-Pac-Key': key } });
  } catch (e) {
    if ((e as Error).name === 'AbortError') throw e;
    throw new ServiceError('gone');
  }
  if (r.status === 401 || r.status === 403) throw new ServiceError('key');
  const body = await r.json().catch(() => null);
  if (!r.ok) throw new ServiceError('refused', typeof body?.error === 'string' ? body.error : '');
  if (body === null) throw new ServiceError('gone');
  return body;
}
const post = <T>(path: string, body?: unknown, signal?: AbortSignal) => call<T>(path, { method: 'POST', signal, ...(body !== undefined && { headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) }) });

interface Job {
  id: string;
  status: 'queued' | 'running' | 'done' | 'failed' | 'cancelled';
  key?: string;
  error?: string | null;
}
export interface Hole {
  instance: string;
  feature: string;
  certain: boolean;
  drawn_diameter: number;
  fit: unknown;
  /** 引擎按量出来的间隙猜的；看不出就没有 */
  suggest?: { fit: string; text?: string } | null;
  /** 到这一步时，这件固定住了没有 */
  secured?: boolean;
}
export interface Missing {
  step: string;
  need: string;
  instance?: string | null;
  feature?: string | null;
  text: string;
}
/** 只看台面、不查碰撞：这一步还缺什么、穿过哪些孔 */
export interface Look {
  missing: Missing[];
  holes: Hole[];
}
/** 一步的结果（pac.check/1） */
export interface Checked {
  schema: 'pac.check/1';
  key: string;
  step: string;
  report: RawReport | null;
  assembly?: RawAssembly | null;
  missing: Missing[];
  holes: Hole[];
  guessed: string[];
  /** 猜的方向走不通，引擎另外找到走得通的 */
  other_ways?: { dir: Vec3; text: string }[];
}

export const wait = (ms: number, signal: AbortSignal) =>
  new Promise<void>((done, stop) => {
    const no = () => {
      clearTimeout(t);
      stop(new DOMException('', 'AbortError'));
    };
    const t = setTimeout(() => {
      signal.removeEventListener('abort', no);
      done();
    }, ms);
    if (signal.aborted) no();
    else signal.addEventListener('abort', no, { once: true });
  });

/** 问到它结束为止。一次两次问不到不算，连着三次才算连不上 */
async function finish(job: Job, signal: AbortSignal): Promise<Job> {
  for (let n = 0, lost = 0; job.status === 'queued' || job.status === 'running'; n++) {
    await wait(n < 5 ? 250 : 1000, signal);
    try {
      job = await call<Job>(`/api/jobs/${job.id}`, { signal });
      lost = 0;
    } catch (e) {
      if (!(e instanceof ServiceError) || e.kind !== 'gone' || ++lost >= 3) throw e;
    }
  }
  if (job.status === 'failed') throw new ServiceError('refused', job.error ?? '');
  return job;
}

/** 样例的九个件，叫它先读好。它不是从仓库里跑的就没有 */
export async function readSamples(signal: AbortSignal): Promise<void> {
  const { jobs } = await post<{ jobs: Job[] }>('/api/samples/walle_step14');
  await Promise.all(jobs.map((j) => finish(j, signal)));
}

/** 马上就回，用来先知道该问什么 */
export async function look(asked: Asked, signal: AbortSignal): Promise<Look> {
  const early = lacking(asked);
  if (early) return early;
  const { steps } = await post<{ steps: Record<string, Look> }>('/api/tables', { table: asked.table }, signal);
  const got = steps?.[asked.step];
  if (!Array.isArray(got?.missing) || !Array.isArray(got.holes)) throw new ServiceError('refused');
  return got;
}

/** 不问引擎就知道这一步还缺东西：先问人，不交 */
function lacking({ step, lacks = [], table }: Asked): Checked | null {
  if (!lacks.some((m) => m.step === step)) return null;
  const guessed = table.steps.flatMap((s) => Object.entries(s.from).flatMap(([k, from]) => (from === 'guess' ? [`steps.${s.id}.${k}`] : [])));
  return { schema: 'pac.check/1', key: '', step, report: null, missing: lacks, holes: [], guessed };
}

/** 查一步。signal 断了就叫它也停下 */
export async function check(asked: Asked, lane: string, signal: AbortSignal): Promise<Checked> {
  const early = lacking(asked);
  if (early) return early;
  const { table, step, lacks = [] } = asked;
  let job = await post<Job>('/api/checks', { table, step, lane });
  try {
    let end = await finish(job, signal);
    // 被别的顶掉了，可这一步还要：再排一次
    for (let n = 0; end.status === 'cancelled' && n < 3; n++) {
      signal.throwIfAborted();
      job = await post<Job>('/api/checks', { table, step, lane });
      end = await finish(job, signal);
    }
    if (end.status !== 'done') throw new ServiceError('refused');
    const { key } = end;
    const got = await call<Checked>(`/api/checks/${key}`, { signal });
    // 不是这一步的、看不懂的，不拿来当结果
    if (got.schema !== 'pac.check/1' || got.step !== asked.step || got.key !== key || !Array.isArray(got.missing) || !Array.isArray(got.holes) || !Array.isArray(got.guessed)) throw new ServiceError('refused', '');
    return lacks.length ? { ...got, missing: [...got.missing, ...lacks] } : got;
  } catch (e) {
    if (signal.aborted) post(`/api/jobs/${job.id}/cancel`).catch(() => {});
    throw e;
  }
}
