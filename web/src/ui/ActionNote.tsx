import { type Model, partLabel } from '../model/model';
import { sizeField } from '../model/words';
import { StatusMark } from './StatusMark';

/** 选中的动作自己没问题时说一声；这一步怎么样，下面的结论会说 */
export function ActionNote({ model, step, action }: { model: Model; step: number; action: number }) {
  const a = model.actions.find((x) => x.step === step && x.n === action);
  // 一步只有一个动作的，下面的结论说的就是它
  if (a?.status !== 'pass' || model.actions.filter((x) => x.step === step).length < 2) return null;
  return (
    <p className="action-note small">
      <StatusMark mark="pass" />
      <span>动作 {action} 没问题：{a.raw.title}</span>
    </p>
  );
}

/** 引擎只按画的样子查：旁边的件位置靠估的尺寸定，或者尺寸还没和模型核对过。结论打了折扣，要说出来 */
export function ActionCaveat({ model, step, action }: { model: Model; step: number; action: number }) {
  const id = model.actions.find((x) => x.step === step && x.n === action)?.raw.id;
  const a = id === undefined ? undefined : model.bundle.report.actions?.[id];
  const drawn = a?.as_drawn ?? [];
  // 字段一样的件写在一起
  const by = new Map<string, string[]>();
  for (const [p, keys] of Object.entries(a?.not_compared ?? {})) {
    const what = keys.map(sizeField).join('、');
    by.set(what, [...(by.get(what) ?? []), partLabel(model.bundle, p)]);
  }
  if (!drawn.length && !by.size) return null;
  return (
    <details className="caveat small muted">
      <summary>这个动作只按画的样子查，有 {drawn.length + by.size} 处还没定准</summary>
      {drawn.map((d) => (
        <p key={d.id}>{d.label}：画的是 {d.value} mm{d.range ? `，实际可能是 ${d.range[0]}～${d.range[1]} mm` : '，可能差多少没写'}。</p>
      ))}
      {[...by].map(([what, who]) => (
        <p key={what}>{who.join('、')}：{what}还没和模型核对。</p>
      ))}
    </details>
  );
}

/** 这一步有几处只按画的样子查。几个动作都说到的只算一处 */
export function looseCount(m: Model, step: number): number {
  const at = m.actions.filter((x) => x.step === step).map((x) => m.bundle.report.actions?.[x.raw.id]);
  return new Set(at.flatMap((a) => [...(a?.as_drawn ?? []).map((d) => d.id), ...Object.keys(a?.not_compared ?? {}).map((k) => `件 ${k}`)])).size;
}
