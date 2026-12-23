// 这台电脑上的检查程序（pac serve）。口令在它给的地址里 `#key=` 后面，拿不到口令就一个请求也不发。
import type { RawAssembly, RawReport, Vec3 } from '../model/types';
import type { Asked } from './ask';
import type { Features } from './features';
import { keptCheck, keptLook } from './kept';
import type { AskedMove } from '../move/own';
import type { MotionReport } from '../move/result';
import type { Item } from './notDrawn';
import type { About, Told, WholeJob } from './whole';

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

/** gone：连不上了；key：口令不对；refused：它说不行，text 是它的原话；unkept：网站上没存这个摆法的结果 */
export class ServiceError extends Error {
  constructor(readonly kind: 'gone' | 'key' | 'refused' | 'unkept', message = '', readonly status = 0) {
    super(message);
  }
}
async function ask(path: string, init: RequestInit = {}): Promise<Response> {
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
  if (!r.ok) {
    const body = await r.json().catch(() => null);
    throw new ServiceError('refused', typeof body?.error === 'string' ? body.error : '', r.status);
  }
  return r;
}
async function call<T>(path: string, init: RequestInit = {}): Promise<T> {
  const body = await (await ask(path, init)).json().catch(() => null);
  if (body === null) throw new ServiceError('gone');
  return body;
}
const post = <T>(path: string, body?: unknown, signal?: AbortSignal) => call<T>(path, { method: 'POST', signal, ...(body !== undefined && { headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) }) });

interface Job {
  id: string;
  /** 读零件的任务：文件指纹 */
  sha256?: string;
  status: 'queued' | 'running' | 'done' | 'failed' | 'cancelled';
  key?: string;
  error?: string | null;
}
export interface Hole {
  instance: string;
  feature: string;
  certain: boolean;
  /** false：引擎认不准、等人点名的。旧的引擎不写 */
  named?: boolean;
  drawn_diameter: number;
  fit: unknown;
  /** 引擎按量出来的间隙猜的；看不出就没有 */
  suggest?: { fit: string; text?: string } | null;
  /** 到这一步时，这件固定住了没有 */
  secured?: boolean;
}
export interface Missing {
  step: string;
  /** fit 松紧；hole 认不准的孔，要人说是不是穿过它；way、shaft 页面都会给；depth 页面自己加的 */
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
  /** 没交给引擎的，各说一句。引擎不知道，算没查完 */
  skipped?: string[];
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
async function finish(job: Job, signal: AbortSignal, tell?: (s: Job['status']) => void): Promise<Job> {
  for (let n = 0, lost = 0; job.status === 'queued' || job.status === 'running'; n++) {
    tell?.(job.status);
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

/** 样例的九个件，叫它先读好。别的装法没有的，它回 404 */
export async function readSamples(signal: AbortSignal): Promise<void> {
  const { jobs } = await post<{ jobs: Job[] }>('/api/samples/walle_step14');
  await Promise.all(jobs.map((j) => finish(j, signal)));
}

/** 读好的一个零件文件（pac.part/1，docs/serve.md） */
export interface Read {
  sha256: string;
  features: Features;
}
let state: Promise<{ max_bytes?: number; moved?: boolean }> | null = null;
const stateNow = () => (state ??= call<{ max_bytes?: number; moved?: boolean }>('/api/state').catch((e) => {
  state = null;
  throw e;
}));
/** 换一个检查程序就重新问 */
export const forgetState = () => { state = null; };
/** 一个文件最大多少字节 */
export const maxBytes = () => stateNow().then((s) => s.max_bytes ?? Infinity);
/** 平常的端口被占了，这次换了一个：浏览器记的台面不在这里 */
export const portMoved = () => stateNow().then((s) => s.moved === true, () => false);
/** 台面连同零件文件，打成一个 zip */
export const bundle = async (bench: unknown, files: string[]) => (await ask('/api/benches', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ bench, files }) })).blob();
/** 传一个 STEP，读好了才回来。用不了的抛 refused，message 是原因 */
export async function sendPart(file: File, signal: AbortSignal, tell: (s: 'queued' | 'running') => void): Promise<Read> {
  const max = await maxBytes();
  if (file.size > max) throw new ServiceError('refused', `超过 ${Math.round(max / 1048576)} MB，太大了`);
  const job = await finish(await call<Job>(`/api/parts?name=${encodeURIComponent(file.name)}`, { method: 'POST', body: file, signal }), signal, (s) => (s === 'queued' || s === 'running') && tell(s));
  return readPart(job.sha256!, signal);
}
/** 以前传过、读好了的 */
export async function readPart(sha256: string, signal: AbortSignal): Promise<Read> {
  const part = await call<{ schema: string; sha256: string; usable: boolean; problem: string | null; features: Features | null }>(`/api/parts/${sha256}`, { signal });
  if (!part.usable) throw new ServiceError('refused', part.problem ?? '');
  if (part.schema !== 'pac.part/1' || part.sha256 !== sha256 || part.features?.schema !== 'pac.features/1' || !part.features.box) throw new ServiceError('refused', '检查程序回的东西看不懂，两边版本可能对不上');
  return { sha256: part.sha256, features: part.features };
}
/** 标准件：检查程序自己有，叫它读好就行，不用传。它的库和网页的不一样就不用 */
export async function readLibrary({ id, sha256 }: { id: string; sha256: string }): Promise<void> {
  const old = new ServiceError('refused', '这台电脑上的检查程序和网页的标准件库不一样，更新检查程序再试');
  const job = await finish(await post<Job>(`/api/library/${id}`).catch((e) => {
    // 没有这一件才是库不一样；排队满了之类的用它的原话
    throw e instanceof ServiceError && e.status === 404 ? old : e;
  }), new AbortController().signal);
  if (job.sha256 !== sha256) throw old;
}
/** 自己传的零件，模型的名字前面带这个，后面是指纹 */
export const OWN = 'own:';
export const partMesh = async (sha256: string) => (await ask(`/api/parts/${sha256}/mesh.glb`)).arrayBuffer();

/** 记下一个装配包的原文，零件要先传过。只记，不查 */
export const addWhole = (assembly: string, agreed?: string) => post<About>('/api/assemblies', { assembly, ...(agreed !== undefined && { agreed }) });
/** 人在页面上说的「没画进来的东西」，写进这个包；回的是新的一份 */
export const sayNotDrawn = (key: string, items: Item[]) => post<About>(`/api/assemblies/${key}/not_drawn`, { items });
export const wholeOf = (key: string, signal: AbortSignal) => call<About>(`/api/assemblies/${key}`, { signal });
export const startWhole = (key: string) => post<WholeJob>(`/api/assemblies/${key}/check`);
export const wholeJob = (id: string, signal: AbortSignal) => call<WholeJob>(`/api/jobs/${id}`, { signal });
export const stopWhole = (id: string) => post<WholeJob>(`/api/jobs/${id}/cancel`);
export const wholeReport = (id: string, signal: AbortSignal) => call<Told>(`/api/reports/${id}`, { signal });

/** 马上就回，用来先知道该问什么 */
export async function look(asked: Asked, signal: AbortSignal): Promise<Look> {
  const early = lacking(asked);
  if (early) return early;
  if (keyNow() === null) return keptLook(asked);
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
  if (keyNow() === null) return keptCheck(asked);
  const { table, step, lacks = [], skipped } = asked;
  return run('/api/checks', { table, step, lane }, signal, (got: Checked, key) => {
    // 不是这一步的、看不懂的，不拿来当结果
    if (got.schema !== 'pac.check/1' || got.step !== asked.step || got.key !== key || !Array.isArray(got.missing) || !Array.isArray(got.holes) || !Array.isArray(got.guessed)) return null;
    return { ...got, ...(lacks.length && { missing: [...got.missing, ...lacks] }), ...(skipped && { skipped }) };
  });
}
/** 查一段动作，回来的是整份报告（pac.motion-report/1） */
export const checkMove = (asked: AskedMove, lane: string, signal: AbortSignal): Promise<MotionReport> =>
  run('/api/motions', { ...asked, lane }, signal, (got: { schema: string; key: string; report: MotionReport }, key) => (got.schema === 'pac.move/1' && got.key === key && got.report?.schema === 'pac.motion-report/1' && Array.isArray(got.report.items) ? got.report : null));

/** 交一件要查的，等它查完取回来。read 看不懂的是 null。signal 断了就叫它也停下 */
async function run<T, G>(path: string, body: unknown, signal: AbortSignal, read: (got: T, key: string | undefined) => G | null): Promise<G> {
  let job = await post<Job>(path, body);
  try {
    let end = await finish(job, signal);
    // 被别的顶掉了，可这一件还要：再排一次
    for (let n = 0; end.status === 'cancelled' && n < 3; n++) {
      signal.throwIfAborted();
      job = await post<Job>(path, body);
      end = await finish(job, signal);
    }
    if (end.status !== 'done') throw new ServiceError('refused');
    const got = read(await call<T>(`${path}/${end.key}`, { signal }), end.key);
    if (got === null) throw new ServiceError('refused', '');
    return got;
  } catch (e) {
    if (signal.aborted) post(`/api/jobs/${job.id}/cancel`).catch(() => {});
    throw e;
  }
}
