// 「没画进来的东西」：线、扎带、软的件、胶、弹簧，真有、模型里没画的。人在页面上说，写进装配包的 not_drawn（docs/assembly-format.md）。
// 说的时候有哪些件由检查程序照包里的记（wholes.py 的 say）；件变了就不算说过，以前说的拿来当底稿，要人再点一下。
import { keep, keepAll, keptNow, useKept } from '../ui/useKept';
import type { About, Pack } from './whole';

export type Kind = 'wire' | 'tie' | 'soft' | 'glue' | 'spring' | 'other';
export const KIND: Record<Kind, { name: string; of: string; hint?: string }> = {
  wire: { name: '线', of: '的线', hint: '包里已经写了怎么走的线，不用再列' }, tie: { name: '扎带', of: '上的扎带' }, soft: { name: '软的', of: '上软的件', hint: '密封圈、泡棉、垫子' },
  glue: { name: '胶', of: '上的胶', hint: '拿来固定件的不算，那写在「靠什么固定」里' }, spring: { name: '弹簧', of: '上的弹簧' }, other: { name: '别的', of: '' },
};
export interface Item { kind: Kind; label: string; at: string[]; note?: string }
export interface Said { by: 'person' | 'ai'; name?: string; parts: Record<string, string>; items: Item[] }
type Parts = About['parts'];

/** 正在填的那一样。name 空着就用替人起的 */
export interface Now { kind: Kind | null; at: string[]; name: string; note: string }
export interface Draft { key: string; items: Item[]; now: Now | null }
export const NEW: Now = { kind: null, at: [], name: '', note: '' };
/** 换一页也接着填；两页的 3D 都从这里知道人正在点挨着的件 */
export const DRAFT = 'not-drawn';

/** 名字先替人起：种类加第一个挨着的件，重了往后数。名字只是叫法，种类和挨着谁是人点的 */
export function nameOf(now: Now, parts: Parts, items: Item[]): string {
  if (now.name.trim()) return now.name.trim();
  if (!now.kind || !now.at.length) return '';
  const name = now.kind === 'other' ? now.note.trim() : spaced(parts[now.at[0]].label, KIND[now.kind].of);
  const n = items.filter((i) => i.label === name || i.label.startsWith(`${name}（第 `)).length;
  return name && n ? `${name}（第 ${n + 1} 个）` : name;
}
/** 件名是数字、字母收尾的，后面空一格 */
const spaced = (a: string, b: string) => `${a}${/[\x21-\x7e]$/.test(a) ? ' ' : ''}${b}`;
/** 还差什么 */
export const lackOf = (now: Now) => (!now.kind ? '先选是什么' : now.kind === 'other' && !now.note.trim() ? '写一下是什么' : !now.at.length ? '点它挨着的件' : null);
export const itemOf = (now: Now, parts: Parts, items: Item[]): Item => ({ kind: now.kind!, label: nameOf(now, parts, items), at: now.at, ...(now.note.trim() && now.kind === 'other' && { note: now.note.trim() }) });
export const toggle = (now: Now, id: string): Now => ({ ...now, at: now.at.includes(id) ? now.at.filter((x) => x !== id) : [...now.at, id] });

export type State =
  /** 没说过 */
  | { at: 'none' }
  | { at: 'said'; items: Item[] }
  /** 以前说过，要再点一下才算。why：为什么 */
  | { at: 'again'; items: Item[]; why: string };

/** 少了的、多了的、换过文件的 */
export function changed(then: Record<string, string>, parts: Parts, labels: Record<string, string> = {}): string {
  const say = (word: string, ids: string[]) => (ids.length ? [`${word}${ids.slice(0, 3).map((id) => parts[id]?.label ?? labels[id] ?? id).join('、')}${ids.length > 3 ? ` 等 ${ids.length} 件` : ''}`] : []);
  const [was, now] = [Object.keys(then), Object.keys(parts)];
  return [...say('加了 ', now.filter((id) => !was.includes(id))), ...say('少了 ', was.filter((id) => !now.includes(id))), ...say('换了 ', now.filter((id) => was.includes(id) && then[id] !== parts[id].sha256))].join('，');
}
export function stateOf(about: Pick<About, 'parts' | 'not_drawn'>, before: Before | null): State {
  const said = about.not_drawn as Said;
  if (said.items) {
    const why = changed(said.parts, about.parts);
    if (why) return { at: 'again', items: said.items, why: `件变了（${why}）` };
    return said.by === 'person' ? { at: 'said', items: said.items } : { at: 'again', items: said.items, why: 'AI 填的，没人看过' };
  }
  // 上次在页面上说过，这次重新放进来的包里没有
  if (before && Object.keys(before.parts).some((id) => about.parts[id]?.sha256 === before.parts[id])) {
    const why = changed(before.parts, about.parts, before.labels);
    return { at: 'again', items: before.items, why: why ? `件变了（${why}）` : '上次说过' };
  }
  return { at: 'none' };
}
/** 挨着的件不在了 */
export const goneIn = (i: Item, parts: Parts) => i.at.filter((id) => !Object.hasOwn(parts, id));

/** 说过的记在这个浏览器里：装配包重新放进来时当底稿 */
interface Before { parts: Record<string, string>; labels: Record<string, string>; items: Item[] }
const KEY = 'pac.not-drawn';
const all = (): Record<string, Before> => { try { return JSON.parse(localStorage.getItem(KEY) ?? '{}') ?? {}; } catch { return {}; } };
export function beforeOf(pack: string): Before | null {
  const b = all()[pack];
  const ok = b && [b.parts, b.labels].every((x) => x && typeof x === 'object') && Array.isArray(b.items) && b.items.every((i) => Object.hasOwn(KIND, i?.kind) && typeof i.label === 'string' && Array.isArray(i.at) && i.at.length > 0);
  return ok ? b : null;
}
export function remember(pack: string, parts: Parts, items: Item[]) {
  const of = (k: 'sha256' | 'label') => Object.fromEntries(Object.entries(parts).map(([id, p]) => [id, p[k]]));
  const { [pack]: _, ...rest } = all();
  try {
    localStorage.setItem(KEY, JSON.stringify({ ...Object.fromEntries(Object.entries(rest).slice(-19)), [pack]: { parts: of('sha256'), labels: of('label'), items } }));
  } catch {
    // 不让存的浏览器：下次再说一遍
  }
}

/** 正在点「挨着的件」：3D 里点哪个件都是说这个，别的事先不做。不在装配包里的件点了不算。包清掉了、换了，就不是在点了 */
export function usePointing(): { at: string[]; onPick: (part: string | null) => void } | null {
  const [draft] = useKept<Draft | null>(DRAFT, null);
  const [pack] = useKept<Pack | null>('whole', null);
  const parts = keptNow<Parts>(`${DRAFT}-parts`);
  if (!draft?.now?.kind || !parts || draft.key !== pack?.key) return null;
  return {
    at: draft.now.at,
    onPick: (part) => {
      const d = keptNow<Draft>(DRAFT);
      if (part && d?.now && Object.hasOwn(parts, part)) keepAll({ [DRAFT]: { ...d, now: toggle(d.now, part) } });
    },
  };
}
export const letPoint = (parts: Parts) => keep(`${DRAFT}-parts`, parts);
