// 台面刷新不丢：零件、摆的位置、步骤、关节和动作记在这个浏览器里，零件文件还在检查程序那边。
// 只记自己的零件：网站上的样例随时能再取，不记。
import type { Own } from '../move/own';
import { type Kept, VIEW_KEY, keepAll, keptNow, onKept } from '../ui/useKept';
import type { Extra } from './ask';
import type { Features } from './features';
import { LIBRARY, loadLibrary } from './library';
import { DRAFT } from './notDrawn';
import type { Book } from './package';
import type { Pose } from './pose';
import { ServiceError, bundle, keyNow, readLibrary, readPart } from './service';
import { type History, type Step, start } from './table';
import type { Pack as Whole } from './whole';
import { matesThere, usable } from './valid';
import { type BenchPart, OWN, loadMesh, stopComing } from './useParts';

const KEY = 'pac.bench';
export interface Saved {
  schema: 'pac.bench/1';
  count: number;
  parts: { id: string; name: string; kind: string; sha256: string; library?: string; extra?: Extra; soft?: boolean }[];
  pieces: { id: string; pose: Pose }[];
  steps: Step[];
  book?: Book;
  own: Own | null;
  /** 从哪个装配包打开的 */
  whole?: Whole;
}
function pack(): Saved | null {
  const parts = keptNow<BenchPart[]>('parts') ?? [];
  if (!parts.length || parts.some((p) => p.sample)) return null;
  const table = keptNow<History>('table');
  const now = table?.now;
  const own = keptNow<History<Own>>('own')?.now;
  // 拿走了的不记，读好了还没轮到上台的要记；正在对的还没记成一步，回到拖它以前的地方
  const gone = (id: string) => !now?.pieces.some((q) => q.id === id) && !!table && [...table.past, ...table.next].some((t) => t.pieces.some((q) => q.id === id));
  return {
    schema: 'pac.bench/1', count: keptNow<{ current: number }>('count')?.current ?? 0,
    parts: parts.filter((p) => !gone(p.id)).map(({ id, name, kind, features, library, extra, soft }) => ({ id, name, kind, sha256: features.sha256, ...(library && { library }), ...(extra && { extra }), ...(soft !== undefined && { soft }) })),
    pieces: (now?.pieces ?? []).map((p) => ({ id: p.id, pose: now!.held?.id === p.id ? now!.held.before : p.pose })),
    steps: now?.steps ?? [], ...(now?.book && { book: now.book }), own: own ?? null, ...(keptNow<Whole | null>('whole') && { whole: keptNow<Whole>('whole') }),
  };
}

let last = '';
function write() {
  const now = pack();
  // 还没放零件：上次的留着，等取回来或者放了新的再换
  if (!now) return;
  const text = JSON.stringify(now);
  if (text === last) return;
  last = text;
  try {
    localStorage.setItem(KEY, text);
  } catch {
    // 不让存、存满了：这一页照用，刷新就没了
  }
}
/** 一改就记下来，连着改的只记最后一次。返回的一叫就不记了 */
export function startSaving(): () => void {
  let t: ReturnType<typeof setTimeout> | undefined;
  const off = onKept(() => { clearTimeout(t); t = setTimeout(write, 300); });
  addEventListener('pagehide', write);
  return () => { clearTimeout(t); off(); removeEventListener('pagehide', write); };
}

const stored = () => {
  try {
    return localStorage.getItem(KEY);
  } catch {
    return null;
  }
};
/** 存着、可是读不懂的，不能当没存过：那样再放一个零件就把它盖掉了 */
function read(): Saved {
  let got: unknown = null;
  try {
    got = JSON.parse(stored() ?? 'null');
  } catch {
    // 下面一起说
  }
  if (!usable(got)) throw new BadBench();
  return got;
}
/** 台上有自己的零件，存得成文件 */
export const savable = () => keyNow() !== null && pack() !== null;
export function benchFile(): Promise<Blob> {
  const now = pack()!;
  return bundle(now, now.parts.map((p) => p.sha256));
}
export const hasSaved = () => keyNow() !== null && !keptNow<BenchPart[]>('parts')?.length && stored() !== null;
export function forgetSaved() {
  last = '';
  try {
    localStorage.removeItem(KEY);
  } catch {
    // 同上
  }
}

/** 台上的都不要了，从头来 */
export function clearBench() {
  forgetSaved();
  stopComing();
  keepAll({ parts: [], coming: [], swap: null, table: undefined, own: undefined, whole: undefined, [DRAFT]: undefined, [VIEW_KEY]: undefined });
}

/** 检查程序那边没有了的零件，按人看见的名字 */
export class LostParts extends Error {
  constructor(readonly names: string[]) { super(); }
}
/** 零件都在，可是步骤对着的地方件上没有 */
export class BadBench extends Error {}
/** 早先存的：四连杆只留了点的那个，别的件跟谁走当时没问。没说过的都补问 */
function asked(own: Own, all: string[]): Own {
  // 跟着转多少没写是谁定的：不能当人看过
  own = { ...own, joints: own.joints.map((j) => (j.follows && !j.from.follows ? { ...j, from: { ...j.from, follows: 'guess' } } : j)) };
  if (!own.joints.some((j) => 'only' in j)) return own;
  const pivots = own.joints.map((j) => j.on.instance);
  const lost = all.filter((id) => !pivots.includes(id) && !own.told.includes(id) && !own.fixed.includes(id));
  return { ...own, joints: own.joints.map((j) => { const { only: _, ...rest } = j as typeof j & { only?: true }; return rest; }), lost: [...new Set([...own.lost, ...lost])] };
}
/** 取回上次的台面 */
export const openSaved = async () => keepAll(await unpack(read()));
/** 记下来的台面要的几样都备齐。少一个零件都不摆：缺件的台面查出来的不是原来那一套 */
export async function unpack(s: Saved): Promise<Kept> {
  const groups = s.parts.some((p) => p.library) ? await loadLibrary() : [];
  const files = new Map<string, Promise<{ features: Features; mesh: string }>>();
  const one = async ({ sha256, library }: Saved['parts'][number]) => {
    if (library) {
      const item = groups.flatMap((g) => g.items).find((i) => i.id === library && i.sha256 === sha256);
      if (!item) throw new Error();
      await readLibrary(item);
      await loadMesh(LIBRARY + item.mesh);
      return { features: item.features, mesh: LIBRARY + item.mesh };
    }
    const { features } = await readPart(sha256, new AbortController().signal);
    await loadMesh(OWN + sha256);
    return { features, mesh: OWN + sha256 };
  };
  const got = await Promise.allSettled(s.parts.map(async ({ sha256, ...p }): Promise<BenchPart> => {
    if (!files.has(sha256)) files.set(sha256, one({ sha256, ...p }));
    return { ...p, ...(await files.get(sha256)!) };
  }));
  const bad = got.flatMap((g, i) => (g.status === 'rejected' ? [{ e: g.reason, name: s.parts[i]!.name }] : []));
  const cut = bad.find(({ e }) => e instanceof ServiceError && e.kind !== 'refused');
  if (cut) throw cut.e;
  if (bad.length) throw new LostParts(bad.map((x) => x.name));
  const parts = got.map((g) => (g as PromiseFulfilledResult<BenchPart>).value);
  const found = (id: string) => parts.find((p) => p.id === id)!.features;
  if (!matesThere(s.steps, found)) throw new BadBench();
  const all: Kept = { count: { current: s.count }, parts, ...(s.whole && { whole: s.whole }) };
  if (s.pieces.length) all.table = start({ pieces: s.pieces.map((p) => ({ ...p, features: found(p.id) })), held: null, steps: s.steps, ...(s.book && { book: s.book }) });
  if (s.own) all.own = start(asked(s.own, s.pieces.map((p) => p.id)));
  return all;
}
