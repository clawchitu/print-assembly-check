// 选中哪一步、哪个动作、展开哪条问题，和播放。桌面、手机共用。
import { useEffect, useMemo, useState } from 'react';
import { type Issue, type Model, firstIssue, issuesOf } from '../model/model';
import { hasOverview } from '../model/overview';
import { buildScene, wholeScene } from '../model/scene';
import { reasonsOf } from '../model/unchecked';

export interface Player {
  step: number;
  action: number;
  issue: Issue | null;
  /** 正看着全部步骤的总览，没进到哪一步 */
  all: boolean;
  /** 选中的一组没查的，原因一样 */
  group: Issue[] | null;
  playback: 'play' | 'pause' | null;
  scene: ReturnType<typeof buildScene>;
  viewKey: string;
  atStart: boolean;
  atEnd: boolean;
  open: (i: Issue | null) => void;
  openGroup: (list: Issue[] | null) => void;
  overview: () => void;
  pickAction: (n: number) => void;
  goStep: (n: number) => void;
  move: (d: 1 | -1) => void;
  toggle: () => void;
  stop: () => void;
  played: () => void;
}

const actionsOf = (m: Model, step: number) => m.actions.filter((a) => a.step === step);
/** 一个动作里最重的不通过；没有就不展开 */
const leadIssue = (m: Model, step: number, action: number) => issuesOf(m, step).find((i) => i.action === action && i.status === 'fail') ?? null;

export function usePlayer(model: Model, wanted: string | null): Player {
  const [s, set] = useState(() => {
    const i = model.issues.find((x) => x.id === wanted) ?? firstIssue(model);
    // 链接指着某一条的，直接到那一条
    const all = !wanted && hasOverview(model);
    return {
      step: i?.step ?? model.steps[0]?.n ?? 0,
      action: i?.action || 1,
      issueId: !all && i && (i.status === 'fail' || i.id === wanted) ? i.id : null,
      groupIds: null as string[] | null,
      all,
      playback: null as Player['playback'],
      nudge: 0,
    };
  });

  // 地址里换了问题号（后退、点别处的链接）
  useEffect(() => {
    const i = wanted && model.issues.find((x) => x.id === wanted);
    if (i) set((o) => (o.issueId === i.id ? o : { ...o, all: false, step: i.step, action: i.action || 1, issueId: i.id, groupIds: null, playback: null }));
  }, [wanted, model]);

  const issue = model.issues.find((i) => i.id === s.issueId) ?? null;
  const group = useMemo(() => s.groupIds && model.issues.filter((i) => s.groupIds!.includes(i.id)), [model, s.groupIds]);
  const scene = useMemo(() => (s.all ? wholeScene(model) : buildScene(model, s.step, s.action, issue ?? group)), [model, s.all, s.step, s.action, issue, group]);
  const acts = actionsOf(model, s.step);
  const at = acts.findIndex((a) => a.n === s.action);
  const stepAt = model.steps.findIndex((x) => x.n === s.step);

  const to = (step: number, action: number, playback: Player['playback'] = null, open = leadIssue(model, step, action)) =>
    set((o) => ({ ...o, all: false, step, action, playback, groupIds: null, issueId: playback ? null : (open?.id ?? null) }));
  const openGroup = (list: Issue[] | null, step = s.step) =>
    set((o) => ({ ...o, all: false, step, issueId: null, groupIds: list?.map((i) => i.id) ?? null, action: Math.max(0, ...(list ?? []).map((i) => i.action)) || (step === o.step ? o.action : 1), playback: null, nudge: o.nudge + 1 }));

  return {
    ...s,
    issue,
    group,
    scene,
    viewKey: `${s.all}/${s.step}/${s.issueId}/${s.nudge}`,
    atStart: at <= 0 && stepAt <= 0,
    atEnd: at >= acts.length - 1 && stepAt >= model.steps.length - 1,
    open: (i) => set((o) => ({ ...o, issueId: i?.id ?? null, groupIds: null, action: i?.action || o.action, playback: null, nudge: o.nudge + 1 })),
    pickAction: (n) => to(s.step, n),
    goStep: (n) => {
      // 有问题的步骤直接停在最重的那条上
      const lead = issuesOf(model, n).find((i) => i.status === 'fail');
      if (lead) return to(n, lead.action || 1, null, lead);
      // 没有不通过的，停在占得最多的那个没查的原因上，和总览里写的是同一句
      const why = reasonsOf(model, n)[0];
      // 只有一条的就是展开那一条，地址里也带着它
      if (why && !why.never && why.issues.length === 1) to(n, why.issues[0].action || 1, null, why.issues[0]);
      else if (why && !why.never) openGroup(why.issues, n);
      else to(n, 1);
    },
    openGroup: (list) => openGroup(list),
    overview: () => set((o) => ({ ...o, all: true, issueId: null, groupIds: null, playback: null, nudge: o.nudge + 1 })),
    move: (d) => {
      const a = acts[at + d];
      if (a) return to(s.step, a.n);
      const next = model.steps[stepAt + d];
      if (next) to(next.n, d > 0 ? 1 : (actionsOf(model, next.n).at(-1)?.n ?? 1));
    },
    // 从头播这一步的全部动作；停在半路时接着播
    toggle: () => {
      if (!acts.length) return;
      if (s.playback === 'play') set((o) => ({ ...o, playback: 'pause' }));
      else if (s.playback === 'pause') set((o) => ({ ...o, playback: 'play' }));
      else to(s.step, acts[0].n, 'play');
    },
    stop: () => set((o) => (o.playback === 'play' ? { ...o, playback: 'pause' } : o)),
    played: () => {
      const next = acts[at + 1];
      if (next) to(s.step, next.n, 'play');
      else to(s.step, s.action);
    },
  };
}
