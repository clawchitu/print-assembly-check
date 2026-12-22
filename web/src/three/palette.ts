import type { Finish } from '../model/interim';
import type { Role } from '../model/scene';

export const FINISH: Record<Finish, string> = {
  printed: '#9A948A',
  bought: '#45484E',
  steel: '#B7BCC2',
  light: '#D6D4CF',
};
export const EDGE = { color: '#1E2125', opacity: 0.62, width: 1.15 };

/** tint 按 amount 混进原色；挡路的件本色不变，只描红边 */
export const ROLE: Record<Role, { tint?: string; amount?: number; lighten?: number; edge?: string; edgeOpacity?: number; edgeWidth?: number; alpha?: number }> = {
  plain: {},
  new: { tint: '#2563EB', amount: 0.55, lighten: 0.3, edge: '#1E3A8A', edgeOpacity: 0.75 },
  fail: { tint: '#D92D20', amount: 0.78, edge: '#7A1A12', edgeOpacity: 0.8 },
  blocker: { edge: '#D92D20', edgeOpacity: 1, edgeWidth: 2.2 },
  along: { tint: '#2457D6', amount: 0.35, lighten: 0.15, edge: '#1E3A8A', edgeOpacity: 0.7 },
  dim: { tint: '#A9AEB4', amount: 0.9, edgeOpacity: 0.3, alpha: 0.25 },
  ok: { tint: '#1A7F4B', amount: 0.4, lighten: 0.12, edge: '#0E4D2C', edgeOpacity: 0.75 },
};
/** 没查、通过的那一条说的是哪几个件：虚线，和不通过的实线分开 */
export const ABOUT = { edge: '#2563EB', edgeOpacity: 1, edgeWidth: 2, dash: 5 };
export const SECTION = { darken: 0.2, hatchSpacing: 7, hatchStrength: 0.16, edgeWidth: 1.4, edgeColor: '#16181B', edgeOpacity: 0.85 };
/** 被切掉的那半：本色往页面底色里淡掉 fade 这么多，加一道细边。paper 要和 tokens.css 的 --bg 一样 */
export const GHOST = { paper: '#F1F2F3', fade: 0.8, edgeOpacity: 0.3, aboutOpacity: 0.7, edgeWidth: 0.9 };
