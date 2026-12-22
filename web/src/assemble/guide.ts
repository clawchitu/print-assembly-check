// 样例照着拼：第 14 步那几个主要的件，一步一步怎么摆。摆的位置和文件里的设计一样，结果才对得上事先查好的那几份（kept.ts）。
import { type Air, withAir } from './air';
import { type Round, featureOf } from './features';
import { depthOf, find } from './mate';
import { setDepth, snapTo } from './near';
import { HERE } from './pose';
import { type Table, groupOf, letGo, record, snapMore } from './table';

type At = [mine: string, to: string, feature: string];
export interface GuideStep {
  /** 样例里第几个件，和 useParts 给的号一样 */
  id: string;
  say: string;
  first: At;
  /** 再对上的几处 */
  more?: At[];
  /** 两个面之间设计上留的空 */
  air?: Air['mm'];
}
export const GUIDE: GuideStep[] = [
  { id: 'i2', say: '夹爪舵机从下面放进手掌', first: ['p6', 'i1', 'p16'], more: [['s1', 'i1', 'h7']], air: 0.15 },
  { id: 'i3', say: '舵盘套到舵机轴上', first: ['h6', 'i2', 's1'] },
  { id: 'i6', say: '右内连杆罩在舵盘上', first: ['p5', 'i3', 'p1'], more: [['h5', 'i2', 's1'], ['h2', 'i3', 'h2']] },
  { id: 'i8', say: '左内连杆放到手掌的两层板中间', first: ['p1', 'i1', 'p9'], more: [['h1', 'i1', 'h5']], air: 0.2 },
  { id: 'i9', say: '销从上面压进去，穿过手掌和左内连杆', first: ['s1', 'i1', 'h2'] },
];

/** 下一步该拼谁；都拼了就是 null。中间插了别的件也照样往下说 */
export const nextOf = (t: Table): GuideStep | null => GUIDE.find((g) => !t.steps.some((s) => s.id === g.id)) ?? null;

/** 它身上已经装了别的：单独搬会把那些扯下来 */
export const carries = (t: Table, g: GuideStep) => groupOf(t, g.id).length > 1;

/** 照设计摆好、记成一步。前面的件被人挪走了、对不上，它身上已经装了别的，就是 null */
export function placeNext(t: Table, g: GuideStep): Table | null {
  if (t.steps.some((s) => s.id === g.id)) return null;
  const from = t.held ? letGo(t) : t;
  // 装在一起的那一摊要是挪过，照着它现在的位置摆
  const base = from.pieces.find((p) => p.id === g.first[1]);
  const me = from.pieces.find((p) => p.id === g.id);
  if (!base || !me || carries(from, g)) return null;
  const [mine, to, feature] = g.first;
  const own = featureOf(me.features, mine)!;
  const other = find(from.pieces, { instance: to, feature });
  if (!other) return null;
  let next: Table | null = snapTo(from, g.id, own, { instance: to, feature: other, side: 0 }, !(own.certain && other.certain));
  if (own.kind !== 'plane') {
    // 插多深照文件里的位置：两个件的坐标本来就是装好的样子
    const at = featureOf(base.features, feature) as Round;
    next = setDepth(next, depthOf(HERE, own as Round, at, next.held!.mates[0].flip, next.held!.far));
  }
  for (const [m, i, f] of g.more ?? []) next = next && snapMore(next, m, { instance: i, feature: f }, !(featureOf(me.features, m)!.certain && find(from.pieces, { instance: i, feature: f })?.certain));
  if (!next) return null;
  const done = record(next);
  return g.air === undefined ? done : withAir(done, done.steps.length, { mm: g.air, by: 'person' });
}
