// 两份报告按检查项对齐。
import { type Issue, type Model, issuesOf } from './model';

export type Group = 'appeared' | 'remains' | 'solved' | 'unchecked' | 'always_pass';
export interface Pair {
  id: string;
  group: Group;
  left: Issue | null;
  right: Issue | null;
  /** 拿来显示标题的那一边 */
  show: Issue;
}

export const GROUP_LABEL: Record<Group, string> = {
  appeared: '新冒出来',
  remains: '还在',
  solved: '解决了',
  unchecked: '未查',
  always_pass: '一直通过',
};

export function comparePairs(left: Model, right: Model, step: number): Pair[] {
  const L = new Map(issuesOf(left, step).map((i) => [i.id, i]));
  const R = new Map(issuesOf(right, step).map((i) => [i.id, i]));
  const ids = [...new Set([...R.keys(), ...L.keys()])];
  return ids.map((id) => {
    const l = L.get(id) ?? null;
    const r = R.get(id) ?? null;
    return { id, group: groupOf(l, r), left: l, right: r, show: (r ?? l)! };
  });
}

function groupOf(l: Issue | null, r: Issue | null): Group {
  // 新版里没有这一项，或任一边没查：都不能算解决
  if (!r || r.status === 'unchecked') return 'unchecked';
  if (r.status === 'fail') return l?.status === 'fail' ? 'remains' : l?.status === 'unchecked' ? 'unchecked' : 'appeared';
  if (!l || l.status === 'unchecked') return 'unchecked';
  return l.status === 'fail' ? 'solved' : 'always_pass';
}

/** 不能放在一起比的原因；能比返回空串 */
export function incomparable(left: Model, right: Model): string {
  const [a, b] = [left.bundle.report, right.bundle.report];
  if (a.schema !== b.schema || a.engine !== b.engine) return '两份报告是不同版本的引擎查的，规则可能不一样，不能直接对比。用同一版重查一遍再比。';
  return '';
}
