// 台上有哪些零件：样例的，或者自己传给这台电脑上的检查程序的。
import { type Kept, VIEW_KEY, keepAll, keptNow, useKept } from '../ui/useKept';
import { type PartGeometry, loadPart } from '../three/loader';
import { loadParts, meshUrl } from '../pages/source';
import type { Extra } from './ask';
import type { Features } from './features';
import { type Found, PackError, benchOf, filesFor, findPackage, leftOut, shaOf } from './package';
import type { Vec3 } from '../model/types';
import { type Item, LIBRARY } from './library';
import { BadBench, LostParts, type Saved, unpack } from './saved';
import { usable } from './valid';
import { OWN, ServiceError, addWhole, keyNow, partMesh, readLibrary, sendPart } from './service';
import type { Pack as Whole } from './whole';
import { placed, unzip } from './unzip';

export interface BenchPart {
  id: string;
  name: string;
  kind: string;
  features: Features;
  /** 样例的是文件名，自己传的是 own:指纹，标准件的在 library/ 里 */
  mesh: string;
  sample?: boolean;
  /** 标准件库里的编号：尺寸和准不准都由库说 */
  library?: string;
  /** 装配包里写的，照抄着交给引擎 */
  extra?: Extra;
  /** 软的、会弯的。人在页面上点的；没说过是空的 */
  soft?: boolean;
  /** 人拖过来放在哪：件的正中间。没有就自己找空处 */
  at?: Vec3;
}
export { OWN };
export const loadMesh = (mesh: string): Promise<PartGeometry> => (mesh.startsWith(OWN) ? loadPart(mesh, () => partMesh(mesh.slice(OWN.length))) : loadPart(mesh.startsWith(LIBRARY) ? import.meta.env.BASE_URL + mesh : meshUrl(mesh)));

/** 正在传、正在读的，和用不了的。读好的不在这里，在台上 */
export interface Coming {
  key: number;
  name: string;
  at: 'sending' | 'queued' | 'running' | 'ready' | 'bad';
  why: string;
  /** 好好的，只是没用上：不说成用不了 */
  left?: true;
}
export interface Parts {
  list: BenchPart[];
  coming: Coming[];
  add: (files: File[]) => void;
  /** 要打开一个装配包，可台上有东西：等人说换不换 */
  swap: { name: string; yes: () => void; no: () => void } | null;
  /** 拖进来的里面一个 STEP 都没有 */
  none: () => void;
  addSamples: () => void;
  /** 取不到样例 */
  failed: boolean;
  addLibrary: (item: Item, at?: Vec3) => void;
  /** 同一个文件再放一个 */
  again: (id: string) => void;
  setKind: (id: string, kind: string) => void;
  setSoft: (id: string, soft: boolean) => void;
  /** 用不了的那几行，看过了收起来 */
  dismiss: (key: number) => void;
}

/** 一次传几个 */
const LANES = 4;
const KINDS = /\.(step|stp)$/i;
const ZIP = /\.zip$/i;
/** 文件夹里只看这几种 */
const INSIDE = /\.(step|stp|json|zip)$/i;
/** 细长、没有孔、车出来的小件多半是销、螺丝，别的先当打印的（盖子也是圆的，可是不细长）。只影响建议里说不说改模型 */
export function guessKind({ features, lines, box: { min, max } }: Features): 'standard' | 'printed' {
  const [long, wide] = max.map((v, i) => v - min[i]).sort((a, b) => b - a);
  return lines.length > 0 && lines.every((l) => l.turned_part) && !features.some((f) => f.kind === 'hole') && long < 80 && long > 2 * wide ? 'standard' : 'printed';
}
const why = (e: unknown) =>
  e instanceof ServiceError ? { gone: '连不上这台电脑上的检查程序', key: '口令过期了，从终端里新的地址再打开一次', unkept: '', refused: e.message.replace(/。$/, '') || '检查程序读不了它' }[e.kind] : '画不出来';

/** 重名的往后数：「销（第 2 个）」 */
export function freshName(name: string, taken: string[]): string {
  if (!taken.includes(name)) return name;
  const root = name.replace(/（第 \d+ 个）$/, '');
  for (let n = 2; ; n++) if (!taken.includes(`${root}（第 ${n} 个）`)) return `${root}（第 ${n} 个）`;
}

/** 还在传、还在读的都不要了，传完也不上台 */
let era = new AbortController();
export const stopComing = () => { era.abort(); era = new AbortController(); };

export function useParts(): Parts {
  const [list, setList] = useKept<BenchPart[]>('parts', []);
  const [coming, setComing] = useKept<Coming[]>('coming', []);
  const [failed, setFailed] = useKept('failed', false);
  const [count] = useKept('count', { current: 0 });
  /** 放上台，名字不重样 */
  const put = (some: Omit<BenchPart, 'id'>[]) => {
    const ids = some.map(() => `own-${++count.current}`);
    setList((l) => some.reduce((all, p, i) => [...all, { ...p, id: ids[i], name: freshName(p.name, all.map((x) => x.name)) }], l));
  };
  const [swap, setSwap] = useKept<Parts['swap']>('swap', null);
  /** 读一批 STEP，几个一起读。有一个用不了就停 */
  const readAll = async (files: File[], cut: AbortSignal, tell: (done: number) => void) => {
    const [left, got, stop] = [[...files], new Map<File, { features: Features; mesh: string }>(), new AbortController()];
    cut.addEventListener('abort', () => stop.abort());
    await Promise.all(Array.from({ length: LANES }, async () => {
      for (let f = left.shift(); f; f = left.shift()) {
        try {
          const { sha256, features } = await sendPart(f, stop.signal, () => {});
          await loadMesh(OWN + sha256);
          got.set(f, { features, mesh: OWN + sha256 });
        } catch (e) {
          stop.abort();
          throw new PackError(`${f.name} ${why(e)}`);
        }
        tell(got.size);
      }
    }));
    return got;
  };
  /** 打开装配包、存过的台面：都读好了才换，读坏一个台上还是原来的。odd：没用上的文件，各说一句 */
  const swapFor = async (name: string, make: (say: (now: Partial<Coming>) => void, cut: AbortSignal, odd: Found['odd']) => Promise<Kept>, given: Found['odd'] = []) => {
    const odd = [...given];
    const key = ++count.current;
    const cut = era.signal;
    const was = keptNow<BenchPart[]>('parts');
    const say = (now: Partial<Coming>) => setComing((c) => c.map((x) => (x.key === key ? { ...x, ...now } : x)));
    setComing((c) => [...c, { key, name, at: 'running', why: '' }]);
    try {
      const all = await make(say, cut, odd);
      if (cut.aborted) return;
      const go = () => {
        setSwap(null);
        const rest = odd.map((o) => ({ key: ++count.current, at: 'bad' as const, ...o }));
        // 编号接着两边大的往后数，不会重
        const { current } = all.count as { current: number };
        keepAll({ table: undefined, own: undefined, whole: undefined, ...all, count: { current: Math.max(current, count.current) }, coming: [...(keptNow<Coming[]>('coming') ?? []).filter((c) => c.key !== key && c.at !== 'bad'), ...rest], [VIEW_KEY]: undefined, round: key });
      };
      // 读的时候人又放了别的：先问，不悄悄换掉
      const now = keptNow<BenchPart[]>('parts');
      if (now === was || !now?.length) return go();
      setComing((c) => c.filter((x) => x.key !== key));
      setSwap({ name, yes: go, no: () => setSwap(null) });
    } catch (e) {
      if (cut.aborted) return;
      say({ name, at: 'bad', why: e instanceof PackError ? e.message : why(e) });
    }
  };
  const openPack = ({ pack, motion, odd, text }: Found, files: File[]) => swapFor(pack.name || '装配包', async (say, cut, rest) => {
    const all = await filesFor(pack, files);
    const uniq = [...new Set(all.map((x) => x.file))];
    rest.push(...await leftOut(files, uniq, Object.values(pack.parts)));
    const got = await readAll(uniq, cut, (n) => say({ name: `${pack.name || '装配包'}（${n} / ${uniq.length}）` }));
    // 步骤里没用到的零件不上台，可是整套查的时候引擎也要
    const used = await Promise.all(uniq.map(shaOf));
    const shas = Object.values(pack.parts).map((p) => p.sha256);
    await Promise.all(files.filter((f) => KINDS.test(f.name) && !uniq.includes(f)).map(async (f) => {
      const sha = await shaOf(f);
      if (shas.includes(sha) && !used.includes(sha)) await sendPart(f, cut, () => {}).catch(() => {});
    }));
    const name = pack.name || '装配包';
    const whole = await addWhole(text.assembly, text.agreed).then((a): Whole => ({ key: a.key, name }), (e): Whole => ({ key: '', name, why: e instanceof ServiceError && e.kind === 'refused' ? why(e) : `${why(e)}。把装配包重新放进来再试` }));
    return { ...benchOf(pack, motion, all.map(({ id, file }) => ({ id, ...got.get(file)! })), count.current), whole };
  }, odd);
  /** beside：和它一起放进来的别的文件 */
  const openBench = (bench: Saved, name: string, files: File[], beside: File[]) => swapFor(name, async (say, cut, rest) => {
    const got = await readAll(files, cut, (n) => say({ name: `${name}（${n} / ${files.length}）` }));
    // 文件里带来的才算。这台电脑上正好有的也不拿来补：到别处就打不开了。标准件网站上有
    const came = new Set([...got.values()].map((g) => g.mesh));
    const short = bench.parts.filter((p) => !p.library && !came.has(OWN + p.sha256)).map((p) => p.name);
    if (short.length) throw new PackError(`里面这几个零件没有，或者改过了：${short.slice(0, 3).join('、')}`);
    const used = files.filter((f) => bench.parts.some((p) => OWN + p.sha256 === got.get(f)?.mesh));
    rest.push(...await leftOut([...files, ...beside], used, [], '台面文件'));
    return unpack(bench).catch((e) => { throw e instanceof ServiceError && e.kind !== 'refused' ? e : new PackError(e instanceof BadBench ? '里面的台面读不懂' : e instanceof LostParts ? `里面这几个零件没有，或者用不了：${e.names.slice(0, 3).join('、')}` : '里面的台面读不懂'); });
  });
  /** 台上有东西就先问 */
  const swapTo = (name: string, open: () => Promise<void>) => {
    const go = () => { setSwap(null); void open(); };
    if (keptNow<BenchPart[]>('parts')?.length) setSwap({ name, yes: go, no: () => setSwap(null) });
    else go();
  };
  const add = async (files: File[]) => {
    let found: Found | null;
    const given = files;
    try {
      const zips = files.filter((f) => ZIP.test(f.name));
      for (const z of zips) {
        const inside = await unzip(z).catch((e) => { throw new PackError((e as Error).message); });
        const bench = inside.find((f) => f.name === 'bench.json');
        if (bench) {
          const got: unknown = await bench.text().then(JSON.parse).catch(() => null);
          if (!usable(got)) throw new PackError('里面的台面读不懂');
          return swapTo(z.name.replace(ZIP, ''), () => openBench(got, z.name.replace(ZIP, ''), inside.filter((f) => KINDS.test(f.name)), given.filter((f) => f !== z)));
        }
        files = [...files.filter((f) => f !== z), ...inside.filter((f) => KINDS.test(f.name) || /\.json$/i.test(f.name))];
      }
      if (zips.length && !files.length) throw new PackError('里面没找到 STEP 文件');
      // 平常的 STEP 不用等，马上就列出来
      found = files.some((f) => /\.json$/i.test(f.name)) ? await findPackage(files) : null;
    } catch (e) {
      return setComing((c) => [...c, { key: ++count.current, name: given.find((f) => ZIP.test(f.name))?.name ?? '装配包', at: 'bad', why: (e as Error).message }]);
    }
    if (found) return swapTo(found.pack.name || '装配包', () => openPack(found, files));
    files = files.filter((f) => !/\.json$/i.test(f.name) || files.length === 1);
    const rows = files.map((file) => ({ file, key: ++count.current }));
    if (!rows.length) return;
    const mark = (key: number, now: Partial<Coming>) => setComing((c) => c.map((x) => (x.key === key ? { ...x, ...now } : x)));
    setComing((c) => [...c, ...rows.map(({ file, key }) => ({ key, name: file.name, ...(KINDS.test(file.name) ? { at: 'sending' as const, why: '' } : { at: 'bad' as const, why: '只收 STEP 文件（.step、.stp）' }) }))]);
    const good = rows.filter((r) => KINDS.test(r.file.name));
    const got = new Map<number, Omit<BenchPart, 'id'>>();
    const left = [...good];
    const stop = era.signal;
    await Promise.all(Array.from({ length: LANES }, async () => {
      for (let r = left.shift(); r; r = left.shift()) {
        const { key, file } = r;
        try {
          const { sha256, features } = await sendPart(file, stop, (at) => mark(key, { at }));
          const mesh = OWN + sha256;
          // 画得出来才放上台：台上的件一定有模型
          await loadMesh(mesh);
          got.set(key, { name: file.name.replace(KINDS, ''), kind: guessKind(features), features, mesh });
          mark(key, { at: 'ready' });
        } catch (e) {
          mark(key, { at: 'bad', why: why(e) });
        }
      }
    }));
    if (stop.aborted) return;
    // 一批读完一起摆，不然边读边挪
    setComing((c) => c.filter((x) => !got.has(x.key)));
    put(good.flatMap((r) => got.get(r.key) ?? []));
  };
  /** 自己电脑上的：先叫检查程序也把它读好，不然查的时候它不认得 */
  const addLibrary = async (item: Item, at?: Vec3) => {
    const key = ++count.current;
    const cut = era.signal;
    try {
      if (keyNow() !== null) {
        setComing((c) => [...c, { key, name: item.label, at: 'running', why: '' }]);
        await readLibrary(item);
      }
      await loadMesh(LIBRARY + item.mesh);
      if (cut.aborted) return;
      setComing((c) => c.filter((x) => x.key !== key));
      put([{ name: item.label, kind: item.kind, features: item.features, mesh: LIBRARY + item.mesh, library: item.id, at }]);
    } catch (e) {
      if (cut.aborted) return;
      setComing((c) => [...c.filter((x) => x.key !== key), { key, name: item.label, at: 'bad', why: why(e) }]);
    }
  };
  return {
    list, coming, failed, swap,
    add: (files) => void add(files),
    addLibrary: (item, at) => void addLibrary(item, at),
    none: () => setComing((c) => [...c, { key: ++count.current, name: '拖进来的文件夹', at: 'bad', why: '里面没找到 STEP 文件' }]),
    addSamples: () => {
      setFailed(false);
      loadParts().then((all) => setList((l) => (l.length ? l : all.map((p, i) => ({ ...p, id: `i${i + 1}`, sample: true })))), () => setFailed(true));
    },
    again: (id) => {
      const p = list.find((x) => x.id === id);
      if (p) put([{ ...p, at: undefined }]);
    },
    setKind: (id, kind) => setList((l) => l.map((p) => (p.id === id ? { ...p, kind } : p))),
    setSoft: (id, soft) => setList((l) => l.map((p) => (p.id === id ? { ...p, soft } : p))),
    dismiss: (key) => setComing((c) => c.filter((x) => x.key !== key)),
  };
}

/** 拖进来的里面有文件夹就打开，取里面的 STEP */
export async function filesOf(data: DataTransfer): Promise<File[]> {
  const entries = [...data.items].flatMap((i) => i.webkitGetAsEntry?.() ?? []);
  if (!entries.some((e) => e.isDirectory)) return [...data.files];
  const open = async (e: FileSystemEntry, inside: boolean): Promise<File[]> => {
    if (e.isFile) {
      const f = await new Promise<File>((ok, no) => (e as FileSystemFileEntry).file(ok, no));
      return inside && !INSIDE.test(f.name) ? [] : [placed(f, e.fullPath)];
    }
    const reader = (e as FileSystemDirectoryEntry).createReader();
    const all: FileSystemEntry[] = [];
    // 一次最多给 100 个，要读到空为止
    for (;;) {
      const some = await new Promise<FileSystemEntry[]>((ok, no) => reader.readEntries(ok, no));
      if (!some.length) break;
      all.push(...some);
    }
    return (await Promise.all(all.map((x) => open(x, true)))).flat();
  };
  return (await Promise.all(entries.map((e) => open(e, false)))).flat();
}
