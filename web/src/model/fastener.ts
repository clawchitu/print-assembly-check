// 引擎把插进去的件一律叫「销」。插的是螺丝、铜螺母时，页面上叫它本来的名字。
import { partLabel, tidy } from './model';
import type { Bundle, RawAssembly, RawStep } from './types';

type Kind = '螺丝' | '铜螺母';
/**
 * 名字里带「销」的都不能动。页面上写的名字有几种：说明里的原文、去掉备注的、去掉汉字中间空格的。
 * 有东西就叫「销」时，分不清一句话说的是它还是引擎的泛称，整份都不换：null
 */
const known = new WeakMap<RawAssembly, string[] | null>();
function namesOf(a: RawAssembly): string[] | null {
  if (!known.has(a)) known.set(a, readNames(a));
  return known.get(a)!;
}
function readNames(a: RawAssembly): string[] | null {
  const all = [
    ...Object.entries(a.parts).flatMap(([k, p]) => [k, p.label ?? '', partLabel({ assembly: a } as Bundle, k)]),
    ...(a.holes ?? []).flatMap((h) => [String(h.id), h.label ?? '']),
    ...[a.standard_parts, a.tools].flatMap((t) => Object.entries(t ?? {}).flatMap(([k, x]) => [k, (x as { label?: string }).label ?? ''])),
    ...a.steps.map((s) => s.title ?? ''),
  ].filter((x) => x.includes('销'));
  if (all.some((x) => x.trim() === '销')) return null;
  return [...new Set(all.flatMap((x) => [x, tidy(x), x.trim().split(/\s+/).join(' ')]))].sort((x, y) => y.length - x.length);
}

/** 这个动作插的是什么。看零件和标准件的标签；本来就是销、或者认不出来的，照引擎的叫法 */
export function fastenerOf(a: RawAssembly, s?: RawStep): Kind | null {
  // 放件、扶件的动作说的是靠它对位的那几颗：都是同一种才换
  if (s && s.action !== 'insert') {
    const kinds = new Set(a.steps.filter((x) => x.action === 'insert' && [x.aligned_by].flat().includes(s.id)).map((x) => fastenerOf(a, x)));
    return kinds.size === 1 ? [...kinds][0] : null;
  }
  const part = s?.part ? a.parts[s.part] : undefined;
  if (!s || !part) return null;
  const spec = (part as { spec?: string }).spec;
  const names = `${part.label} ${(spec && a.standard_parts?.[spec]?.label) ?? ''}`;
  if (names.includes('销')) return null;
  return names.includes('铜螺母') ? '铜螺母' : /螺丝|螺钉|自攻|圆柱头/.test(names) ? '螺丝' : null;
}

/** 一句话里的「销」换成它。零件、孔的名字里带「销」的不动 */
export function callIt(a: RawAssembly, kind: Kind | null, text: string): string {
  if (!kind || !text.includes('销')) return text;
  const own = namesOf(a);
  if (!own) return text;
  const kept: string[] = [];
  let t = text;
  // 「销或螺丝」说的是两样
  for (const x of ['销或螺丝', ...own]) t = t.replaceAll(x, () => `\u0000${kept.push(x) - 1}\u0000`);
  t = t
    // 铜螺母外面本来就有花纹，「削扁、开了槽」说的不是它
    .replace(/销不是整根圆的，外皮缺 ([\d.]+%、最差的 1 mm 缺 [\d.]+%)（削扁、开了槽），按圆销算不准/g, (all, off: string) => (kind === '铜螺母' ? `铜螺母外面有花纹，不是整圆（外皮缺 ${off}），按圆的算不准` : all))
    .replace(/按圆销/g, '按圆的')
    .replace(/销轴/g, '轴线')
    .replace(/几根销/g, kind === '螺丝' ? '几颗螺丝' : '几个铜螺母')
    .replace(/一根销/g, kind === '螺丝' ? '一颗螺丝' : '一个铜螺母')
    .replace(/销径/g, `${kind}直径`)
    .replace(/销/g, kind)
    // 名字本来就叫「某某螺丝」的，不说两遍
    .replaceAll(`${kind}${kind}`, kind)
    .replace(new RegExp(`(${kind} \\d+) ?${kind}的`, 'g'), '$1 的');
  return t.replace(/\u0000(\d+)\u0000/g, (_, i: string) => kept[Number(i)]);
}

/** 整个对象里的每一句都换 */
export function callAll<T>(a: RawAssembly, kind: Kind | null, x: T): T {
  if (!kind) return x;
  if (typeof x === 'string') return callIt(a, kind, x) as T;
  if (Array.isArray(x)) return x.map((v) => callAll(a, kind, v)) as T;
  if (x && typeof x === 'object') return Object.fromEntries(Object.entries(x).map(([k, v]) => [k, callAll(a, kind, v)])) as T;
  return x;
}
