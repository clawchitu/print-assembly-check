// 「对位…」能选哪些：清单和 3D 里点的是同一份。
import type { PartGeometry } from '../three/loader';
import { WIDER } from './ask';
import type { Feature } from './features';
import { isRound } from './features';
import { type Piece, find, fits, onTable } from './mate';
import { isOuter, namesOf } from './names';
import { depthNow, snapTo } from './near';
import { dot, unit } from './pose';
import { type Table, pieceOf, snapMore } from './table';

export interface Spot {
  instance: string;
  feature: string;
  /** 指着的是哪一头。清单里选的不分头 */
  side?: 0 | 1;
  /** 自己的那一处：哪一头先进到时候按转得最少的算，两头都圈上 */
  whole?: boolean;
}
export interface Row {
  f: Feature;
  name: string;
}
const FACES = 12;

/** 孔和轴在前，细的先；平面先只留最大的几个，贴着外边的先；认不准的排最后。wide：小一点的面也要。more：没列出来的有几个 */
function listOf(p: Piece, g: PartGeometry, wide: boolean): { rows: Row[]; more: number } {
  const all = p.features.features;
  const rounds = all.filter(isRound).sort((a, b) => a.drawn_diameter - b.drawn_diameter);
  const flats = all.filter((f) => f.kind === 'plane');
  // 不到 1 mm² 的是螺丝槽、小倒边，不列；要用在 3D 里点
  const seen = flats.filter((f) => f.certain && f.area >= 1).sort((a, b) => b.area - a.area);
  const faces = wide ? seen : seen.slice(0, FACES);
  const unsure = [...rounds, ...flats].filter((f) => !f.certain);
  const names = namesOf(p, g, [...rounds.filter((f) => f.certain), ...faces, ...unsure]);
  const rows = (fs: Feature[]) => fs.map((f) => ({ f, name: names.get(f.id)! }));
  return { more: seen.length - faces.length, rows: [...rows(rounds.filter((f) => f.certain)), ...rows(faces).sort((a, b) => Number(isOuter(b.name)) - Number(isOuter(a.name))), ...rows(unsure)] };
}

/** 对上以后轴整根离开了孔、或者扎过了底的，不算 */
function within(t: Table | null, id: string): Table | null {
  if (!t) return null;
  const d = depthNow(t);
  // 刚插到孔口的，后对的那根尖也正好在孔口，还能一起往里推
  if (d) return d.now < -1e-6 || d.now > d.max + 1e-6 ? null : t;
  // 先贴面、后对的孔：没有「插多深」，不能再往里推了，看轴和孔沿轴线碰不碰得上
  const { mine, to } = t.held!.mates.at(-1)!;
  const [a, b] = [find(t.pieces, { instance: id, feature: mine })!, find(t.pieces, to)!];
  if (!isRound(a) || !isRound(b) || a.kind === b.kind) return t;
  // 套在大很多的孔里不算插，只是对中：轴没伸进去也行
  if (Math.abs(a.drawn_diameter - b.drawn_diameter) / 2 > WIDER) return t;
  const [[p, q], [u, v]] = [a, b].map((f) => f.ends.map((e) => dot(e.mouth, unit(b.axis.dir))).sort((x, y) => x - y));
  return q < u + 1e-6 || v < p + 1e-6 ? null : t;
}

/** wide：哪几个件连小一点的面也列 */
export function alignOf(table: Table, id: string, mine: Feature | null, geometry: (id: string) => PartGeometry, wide: readonly string[] = []) {
  const more = table.held?.id === id;
  const me = pieceOf(table, id);
  const { rows: own, more: ownMore } = listOf(me, geometry(id), wide.includes(id));
  const others = table.pieces.filter((p) => p.id !== id).map((p) => {
    const { rows, more } = listOf(p, geometry(p.id), wide.includes(p.id));
    // 孔、轴对不上平面，不用提
    return { id: p.id, more: mine?.kind === 'plane' ? more : 0, rows: rows.map((r) => ({ ...r, f: onTable(p.pose, r.f) })) };
  });
  const result = (a: Feature, instance: string, f: Feature, side?: 0 | 1): Table | null => {
    const picked = !f.certain || !a.certain;
    if (more) return within(snapMore(table, a.id, { instance, feature: f.id }, picked), id);
    return fits(a, f) ? snapTo(table, id, a, { instance, feature: f, side: side ?? (f.kind === 'shaft' ? 1 : 0), exact: side !== undefined }, picked) : null;
  };
  // 对不上任何一处的不列
  const useful = (a: Feature) => others.some((o) => o.rows.some(({ f }) => (more ? result(a, o.id, f) : fits(a, f))));
  const kept = new Map<string, boolean>();
  return {
    mineName: mine && (own.find((r) => r.f.id === mine.id)?.name ?? namesOf(me, geometry(id), [...own.map((r) => r.f), mine]).get(mine.id)!),
    leftMore: ownMore,
    left: mine ? [] : own.filter((r) => useful(r.f)),
    right: mine ? others.map((o) => ({ ...o, rows: o.rows.filter(({ f }) => result(mine, o.id, f)) })).filter((o) => o.rows.length || o.more) : [],
    result,
    /** 3D 里指着的这一处现在能不能选。选了自己的一处以后，还可以换成自己的另一处 */
    can(s: Spot): boolean {
      const k = `${s.instance}|${s.feature}`;
      if (!kept.has(k)) {
        const f = find(table.pieces, s)!;
        kept.set(k, s.instance === id ? useful(me.features.features.find((x) => x.id === s.feature)!) : !!mine && !!result(mine, s.instance, f));
      }
      return kept.get(k)!;
    },
  };
}
export type Align = ReturnType<typeof alignOf>;
