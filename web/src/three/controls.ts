// 转、平移、缩放。单指（左键）转，双指或右键平移，双指捏合、滚轮缩放，方向键也能转。
// 自己写是因为画面中心要跟着「没被面板盖住的那块」走，OrbitControls 不支持偏心的正交相机。

export interface ControlTarget {
  rotate(dxPx: number, dyPx: number): void;
  pan(dxPx: number, dyPx: number): void;
  /** factor > 1 放大；x、y 是画布里的 CSS 像素，缩放时这个点不动 */
  zoom(factor: number, x: number, y: number): void;
  onStart(): void;
}

export function attachControls(el: HTMLElement, t: ControlTarget): () => void {
  const pts = new Map<number, { x: number; y: number }>();
  let panning = false;
  const local = (x: number, y: number) => {
    const r = el.getBoundingClientRect();
    return [x - r.left, y - r.top] as const;
  };

  const down = (e: PointerEvent) => {
    if (e.pointerType === 'mouse' && e.button > 2) return;
    pts.set(e.pointerId, { x: e.clientX, y: e.clientY });
    panning = e.pointerType === 'mouse' && (e.button !== 0 || e.shiftKey);
    el.setPointerCapture(e.pointerId);
    t.onStart();
  };
  const move = (e: PointerEvent) => {
    const p = pts.get(e.pointerId);
    if (!p) return;
    const dx = e.clientX - p.x;
    const dy = e.clientY - p.y;
    if (pts.size === 1) {
      if (panning) t.pan(dx, dy);
      else t.rotate(dx, dy);
    } else if (pts.size === 2) {
      const other = [...pts].find(([id]) => id !== e.pointerId)![1];
      const before = Math.hypot(p.x - other.x, p.y - other.y);
      const after = Math.hypot(e.clientX - other.x, e.clientY - other.y);
      t.pan(dx / 2, dy / 2);
      if (before > 8 && after > 8) t.zoom(after / before, ...local((e.clientX + other.x) / 2, (e.clientY + other.y) / 2));
    }
    pts.set(e.pointerId, { x: e.clientX, y: e.clientY });
  };
  const up = (e: PointerEvent) => pts.delete(e.pointerId);
  const wheel = (e: WheelEvent) => {
    e.preventDefault();
    t.onStart();
    const px = e.deltaMode === 1 ? e.deltaY * 16 : e.deltaY;
    t.zoom(Math.exp(-Math.max(-120, Math.min(120, px)) * (e.ctrlKey ? 0.01 : 0.0022)), ...local(e.clientX, e.clientY));
  };
  const key = (e: KeyboardEvent) => {
    const step = 24;
    const r = el.getBoundingClientRect();
    const act: Record<string, () => void> = {
      ArrowLeft: () => t.rotate(-step, 0),
      ArrowRight: () => t.rotate(step, 0),
      ArrowUp: () => t.rotate(0, -step),
      ArrowDown: () => t.rotate(0, step),
      '+': () => t.zoom(1.2, r.width / 2, r.height / 2),
      '=': () => t.zoom(1.2, r.width / 2, r.height / 2),
      '-': () => t.zoom(1 / 1.2, r.width / 2, r.height / 2),
    };
    if (!act[e.key] || e.metaKey || e.ctrlKey || e.altKey) return;
    e.preventDefault();
    t.onStart();
    act[e.key]();
  };
  const menu = (e: Event) => e.preventDefault();

  el.addEventListener('pointerdown', down);
  el.addEventListener('pointermove', move);
  el.addEventListener('pointerup', up);
  el.addEventListener('pointercancel', up);
  el.addEventListener('wheel', wheel, { passive: false });
  el.addEventListener('keydown', key);
  el.addEventListener('contextmenu', menu);
  return () => {
    el.removeEventListener('pointerdown', down);
    el.removeEventListener('pointermove', move);
    el.removeEventListener('pointerup', up);
    el.removeEventListener('pointercancel', up);
    el.removeEventListener('wheel', wheel);
    el.removeEventListener('keydown', key);
    el.removeEventListener('contextmenu', menu);
  };
}
