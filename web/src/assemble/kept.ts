// 网站上没有检查程序。样例照着拼的那几步，结果是事先用同一个检查程序查好、存成文件的，`npm run keep` 重出一份。
// 摆得和存的不一样就没有结果，照写未查，不拿相近的顶上。
import type { Asked } from './ask';
import { type Checked, type Look, ServiceError } from './service';

export interface Kept {
  schema: 'pac.kept/1';
  engine: string;
  all: KeptOne[];
}
export interface KeptOne {
  key: string;
  look: Look;
  got?: Checked;
  /** 交给引擎的原样：引擎改了以后拿它再查一遍，结论变了就报（tests/test_kept.py） */
  asked?: Asked['table'];
}

/** 差不到这么多毫米算一样 */
const GRID = 1e-3;
const round = (x: number) => Math.round(x / GRID) + 0;
/**
 * 台面 → 用来找的那串字。前面几步从哪边进、靠谁定位只管它们自己的结论，不影响这一步，不算进去（存的时候核过）。
 * 猜的还是人定的要算：猜的方向进不去是未查，人定的进不去是装不上
 */
export function keyOf({ table, step }: Asked): string {
  const at = table.steps.findIndex((s) => s.id === step);
  return JSON.stringify({
    pieces: table.instances.map((i) => [i.id, i.file.slice(0, 16), i.kind, i.pose.map(round)]).sort((a, b) => (a[0]! < b[0]! ? -1 : 1)),
    steps: table.steps.slice(0, at + 1).map(({ from, way, located_by, fits, ...s }, i) => ({
      ...s, from: Object.entries(from).filter(([k]) => i === at || (k !== 'way' && k !== 'located_by')).sort(([a], [b]) => (a < b ? -1 : 1)), fits: fits && Object.entries(fits).sort(([a], [b]) => (a < b ? -1 : 1)),
      ...(i === at && { way: way?.dir.map(round), located_by: [...(located_by ?? [])].sort() }),
    })),
  });
}
/** 猜了哪几处，写法和引擎的一样 */
export const guessedIn = ({ table }: Asked): string[] =>
  table.steps.flatMap((s) => Object.entries(s.from).flatMap(([k, from]) => (from === 'guess' && (k !== 'hold' || s.hold?.length) ? [`steps.${s.id}.${k === 'way' ? 'way.dir' : k}`] : [])));

let file: Promise<Map<string, KeptOne>> | null = null;
const load = () => {
  file ??= fetch(`${import.meta.env.BASE_URL}parts/walle_step14.checks.json`)
    .then((r) => (r.ok ? r.json() : Promise.reject(new Error())))
    .then((k: Kept) => new Map(k.all.map((x) => [x.key, x])))
    .catch(() => {
      file = null;
      throw new ServiceError('gone');
    });
  return file;
};
export async function keptLook(a: Asked): Promise<Look> {
  const x = (await load()).get(keyOf(a));
  if (!x) throw new ServiceError('unkept');
  return x.look;
}
export async function keptCheck(a: Asked): Promise<Checked> {
  const x = (await load()).get(keyOf(a));
  if (!x?.got) throw new ServiceError('unkept');
  return { ...x.got, step: a.step, guessed: guessedIn(a) };
}
