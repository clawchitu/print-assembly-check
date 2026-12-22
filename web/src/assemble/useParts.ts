// 台上有哪些零件：样例的，或者自己传给这台电脑上的检查程序的。
import { useKept } from '../ui/useKept';
import { type PartGeometry, loadPart } from '../three/loader';
import { loadParts, meshUrl } from '../pages/source';
import type { Features } from './features';
import type { Vec3 } from '../model/types';
import { type Item, LIBRARY } from './library';
import { ServiceError, keyNow, partMesh, readLibrary, sendPart } from './service';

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
  /** 人拖过来放在哪：件的正中间。没有就自己找空处 */
  at?: Vec3;
}
const OWN = 'own:';
export const loadMesh = (mesh: string): Promise<PartGeometry> => (mesh.startsWith(OWN) ? loadPart(mesh, () => partMesh(mesh.slice(OWN.length))) : loadPart(mesh.startsWith(LIBRARY) ? import.meta.env.BASE_URL + mesh : meshUrl(mesh)));

/** 正在传、正在读的，和用不了的。读好的不在这里，在台上 */
export interface Coming {
  key: number;
  name: string;
  at: 'sending' | 'queued' | 'running' | 'ready' | 'bad';
  why: string;
}
export interface Parts {
  list: BenchPart[];
  coming: Coming[];
  add: (files: File[]) => void;
  /** 拖进来的里面一个 STEP 都没有 */
  none: () => void;
  addSamples: () => void;
  /** 取不到样例 */
  failed: boolean;
  addLibrary: (item: Item, at?: Vec3) => void;
  /** 同一个文件再放一个 */
  again: (id: string) => void;
  setKind: (id: string, kind: string) => void;
  /** 用不了的那几行，看过了收起来 */
  dismiss: (key: number) => void;
}

/** 一次传几个 */
const LANES = 4;
const KINDS = /\.(step|stp)$/i;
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
  const add = async (files: File[]) => {
    const rows = files.map((file) => ({ file, key: ++count.current }));
    if (!rows.length) return;
    const mark = (key: number, now: Partial<Coming>) => setComing((c) => c.map((x) => (x.key === key ? { ...x, ...now } : x)));
    setComing((c) => [...c, ...rows.map(({ file, key }) => ({ key, name: file.name, ...(KINDS.test(file.name) ? { at: 'sending' as const, why: '' } : { at: 'bad' as const, why: '只收 STEP 文件（.step、.stp）' }) }))]);
    const good = rows.filter((r) => KINDS.test(r.file.name));
    const got = new Map<number, Omit<BenchPart, 'id'>>();
    const left = [...good];
    const stop = new AbortController().signal;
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
    // 一批读完一起摆，不然边读边挪
    setComing((c) => c.filter((x) => !got.has(x.key)));
    put(good.flatMap((r) => got.get(r.key) ?? []));
  };
  /** 自己电脑上的：先叫检查程序也把它读好，不然查的时候它不认得 */
  const addLibrary = async (item: Item, at?: Vec3) => {
    const key = ++count.current;
    try {
      if (keyNow() !== null) {
        setComing((c) => [...c, { key, name: item.label, at: 'running', why: '' }]);
        await readLibrary(item);
      }
      await loadMesh(LIBRARY + item.mesh);
      setComing((c) => c.filter((x) => x.key !== key));
      put([{ name: item.label, kind: item.kind, features: item.features, mesh: LIBRARY + item.mesh, library: item.id, at }]);
    } catch (e) {
      setComing((c) => [...c.filter((x) => x.key !== key), { key, name: item.label, at: 'bad', why: why(e) }]);
    }
  };
  return {
    list, coming, failed,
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
      return inside && !KINDS.test(f.name) ? [] : [f];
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
