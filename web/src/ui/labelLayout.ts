// 标注牌往哪放：排在零件外面的一侧，同一侧按高低排开，不许互相压。
import type { Insets } from '../three/viewer';

export interface Box {
  /** 标注点在画布里的位置 */
  ax: number;
  ay: number;
  w: number;
  h: number;
}
export interface Placed {
  /** 牌的左上角 */
  x: number;
  y: number;
  side: 'left' | 'right' | 'above' | 'below';
}

const GAP = 8;
const PAD = 8;
const CLEAR = 28;

export function layoutLabels(boxes: Box[], size: { w: number; h: number }, inset: Insets, extent: { left: number; right: number }): Placed[] {
  if (!boxes.length) return [];
  const lo = inset.left + PAD;
  const hi = size.w - inset.right - PAD;
  const wide = Math.max(...boxes.map((b) => b.w));
  const first = Math.min(...boxes.map((b) => b.ax));
  const last = Math.max(...boxes.map((b) => b.ax));
  // 标注点那一侧的留白够就放左边；左边放不下而右边宽就放右边。一组牌放同一侧，读起来是一列
  const side = first - lo < wide + 40 && hi - last > first - lo ? 'right' : 'left';
  const edge =
    side === 'left'
      ? Math.min(first - 36, Math.max(extent.left - 16, lo + wide))
      : Math.max(last + 36, Math.min(extent.right + 16, hi - wide));

  const order = boxes.map((_, i) => i).sort((a, b) => boxes[a].ay - boxes[b].ay || a - b);
  const top = inset.top + PAD;
  const bottom = size.h - inset.bottom - PAD;
  const y = new Map<number, number>();
  let cursor = -Infinity;
  for (const i of order) {
    const at = Math.max(cursor, boxes[i].ay - boxes[i].h / 2);
    y.set(i, at);
    cursor = at + boxes[i].h + GAP;
  }
  // 整列往上挪一半的溢出量，让牌围着标注点居中；再夹进画面
  const drift = order.reduce((s, i) => s + (y.get(i)! + boxes[i].h / 2 - boxes[i].ay), 0) / order.length;
  const startY = y.get(order[0])! - drift;
  const total = cursor - GAP - y.get(order[0])!;
  const shift = Math.max(top, Math.min(startY, bottom - total)) - y.get(order[0])!;

  const out = boxes.map((b, i): Placed => {
    const x = side === 'left' ? edge - b.w : edge;
    return { x: Math.max(lo, Math.min(x, hi - b.w)), y: y.get(i)! + shift, side };
  });
  // 两侧都放不下，牌会盖住它要指的地方：改放到标注点的上面或下面
  const covers = boxes.some((b) => out.some((o, k) => b.ax > o.x - 6 && b.ax < o.x + boxes[k].w + 6 && b.ay > o.y - 6 && b.ay < o.y + boxes[k].h + 6));
  if (!covers) return out;
  // 每块牌自己找地方：离自己的点近，不压别的牌，也不盖住任何一个点
  const placed: { y: number; h: number }[] = [];
  for (const i of order) {
    const { ax, ay, w, h } = boxes[i];
    const x = Math.max(lo, Math.min(ax - w / 2, hi - w));
    let best = { y: NaN, cost: Infinity };
    for (let at = top; at <= bottom - h; at += 2) {
      if (placed.some((p) => at < p.y + p.h + GAP && p.y < at + h + GAP)) continue;
      if (boxes.some((b) => b.ax > x - 6 && b.ax < x + w + 6 && b.ay > at - 6 && b.ay < at + h + 6)) continue;
      const cost = Math.abs((at > ay ? at - ay : ay - at - h) - CLEAR);
      if (cost < best.cost) best = { y: at, cost };
    }
    if (Number.isFinite(best.y)) {
      out[i] = { x, y: best.y, side: best.y > ay ? 'below' : 'above' };
      placed.push({ y: best.y, h });
    }
  }
  if (placed.length === order.length) return out;
  // 有牌找不到空当：整组拆成上下两摞，至少不互相压：上面几块往上放，其余往下放，挑离点最远的拆法
  const roomier = Math.min(...boxes.map((b) => b.ay)) - top > bottom - Math.max(...boxes.map((b) => b.ay));
  const ks = order.map((_, k) => k).slice(1);
  const heights = (ids: number[]) => ids.reduce((s, i) => s + boxes[i].h + GAP, -GAP);
  const high = boxes[order[0]].ay;
  const low = boxes[order[order.length - 1]].ay;
  const space = (k: number) =>
    Math.min(CLEAR, k ? high - top - heights(order.slice(0, k)) : CLEAR, k < order.length ? bottom - low - heights(order.slice(k)) : CLEAR);
  const cut = [...(roomier ? [order.length, 0] : [0, order.length]), ...ks].reduce((a, k) => (space(k) > space(a) ? k : a));
  const lay = (ids: number[], from: number, where: 'above' | 'below') => {
    let at = from;
    for (const i of ids) {
      out[i] = { x: Math.max(lo, Math.min(boxes[i].ax - boxes[i].w / 2, hi - boxes[i].w)), y: at, side: where };
      at += boxes[i].h + GAP;
    }
  };
  const [up, down] = [order.slice(0, cut), order.slice(cut)];
  lay(up, Math.max(top, high - CLEAR - heights(up)), 'above');
  lay(down, Math.max(top, Math.min(bottom - heights(down), low + CLEAR)), 'below');
  return out;
}
