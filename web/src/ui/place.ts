export interface Box { left: number; top: number; right: number; bottom: number }

const EDGE = 8;
const GAP = 6;

/** 弹出的菜单放哪：左边和按钮对齐，右边放不下就右边对齐；下面放不下、上面更宽敞就往上开。整个都在窗口里，太高就在里面滚 */
export function place(btn: Box, menu: { width: number; height: number }, view: { width: number; height: number }) {
  const width = Math.min(menu.width, view.width - 2 * EDGE);
  const right = view.width - EDGE - width;
  const left = Math.max(EDGE, Math.min(right, btn.left > right ? btn.right - width : btn.left));
  const below = view.height - EDGE - (btn.bottom + GAP);
  const above = btn.top - GAP - EDGE;
  const up = menu.height > below && above > below;
  const height = Math.min(menu.height, Math.max(44, up ? above : below));
  const top = up ? btn.top - GAP - height : btn.bottom + GAP;
  return { left, top: Math.max(EDGE, Math.min(view.height - EDGE - height, top)), width, height };
}
