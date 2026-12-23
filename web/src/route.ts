// 地址：/ 入口，/r/<编号>[#问题号] 一份报告，/r/<编号>..<编号>[#问题号] 对比两版。
// /assemble 拼装页，/move 动起来，/setup 怎么在自己电脑上装检查程序，/ai 怎么接到 AI 工具上。
// 地址里只有编号，没有路径和零件名。
import { useSyncExternalStore } from 'react';

export type Route =
  | { page: 'home' }
  | { page: 'report'; id: string; issue: string | null }
  | { page: 'compare'; left: string; right: string; issue: string | null }
  | { page: 'assemble' }
  | { page: 'move' }
  | { page: 'setup' }
  | { page: 'ai' }
  | { page: 'unknown' };

const BASE = import.meta.env.BASE_URL;

export function parseRoute(pathname: string, hash = ''): Route {
  const path = pathname.startsWith(BASE) ? pathname.slice(BASE.length) : pathname;
  if (path === '' || path === 'index.html') return { page: 'home' };
  if (/^assemble\/?$/.test(path)) return { page: 'assemble' };
  if (/^move\/?$/.test(path)) return { page: 'move' };
  if (/^setup\/?$/.test(path)) return { page: 'setup' };
  if (/^ai\/?$/.test(path)) return { page: 'ai' };
  const m = /^r\/([^/]+)\/?$/.exec(path);
  if (!m) return { page: 'unknown' };
  const issue = decode(hash.replace(/^#/, '')) || null;
  const [left, right, more] = decode(m[1]).split('..');
  if (more !== undefined || !left || right === '') return { page: 'unknown' };
  return right ? { page: 'compare', left, right, issue } : { page: 'report', id: left, issue };
}
function decode(s: string) {
  try {
    return decodeURIComponent(s);
  } catch {
    return '';
  }
}

export const reportPath = (id: string, issue?: string | null) => `${BASE}r/${id}${issue ? `#${encodeURIComponent(issue)}` : ''}`;
export const comparePath = (left: string, right: string, issue?: string | null) => reportPath(`${left}..${right}`, issue);
export const homePath = () => BASE;
export const assemblePath = () => `${BASE}assemble`;
export const movePath = () => `${BASE}move`;
export const setupPath = () => `${BASE}setup`;
export const aiPath = () => `${BASE}ai`;

export function go(path: string, replace = false) {
  if (path === location.pathname + location.hash) return;
  history[replace ? 'replaceState' : 'pushState'](replace ? history.state : INSIDE, '', path);
  dispatchEvent(new PopStateEvent('popstate', { state: OURS }));
}
const OURS = 'go';
/** 这一层是从站里别的页点过来的 */
const INSIDE = { inside: true };
/** 从哪来回哪；直接打开地址来的，回入口 */
export const back = () => (history.state?.inside ? history.back() : go(homePath()));
/** 是人按了后退、前进，不是页面自己换的地址 */
export const isBack = (e: PopStateEvent) => e.state !== OURS;
/** 地址一样也多压一层：从总览点进一步，后退要能回到总览 */
export function push(path: string) {
  if (path === location.pathname + location.hash) history.pushState(INSIDE, '', path);
  else go(path);
}

const subscribe = (fn: () => void) => {
  addEventListener('popstate', fn);
  addEventListener('hashchange', fn);
  return () => {
    removeEventListener('popstate', fn);
    removeEventListener('hashchange', fn);
  };
};
let last: { key: string; route: Route } | null = null;
export function useRoute(): Route {
  return useSyncExternalStore(subscribe, () => {
    const key = location.pathname + location.hash;
    if (last?.key !== key) last = { key, route: parseRoute(location.pathname, location.hash) };
    return last.route;
  });
}
