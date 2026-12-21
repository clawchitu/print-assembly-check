import { useEffect, useRef } from 'react';
import type { Label } from '../model/scene';
import type { Viewer } from '../three/viewer';
import { layoutLabels } from './labelLayout';

/**
 * 3D 上的引线和文字牌。用 HTML 画，每次 3D 重画后跟着挪位置；直接改样式，不走 React，转起来不卡。
 */
export function LabelLayer({ viewer, labels }: { viewer: Viewer; labels: Label[] }) {
  const root = useRef<HTMLDivElement>(null);
  const svg = useRef<SVGSVGElement>(null);

  useEffect(() => {
    const tags = [...root.current!.querySelectorAll<HTMLElement>('.label')];
    const groups = [...svg.current!.querySelectorAll('g')];
    let timer = 0;

    const place = () => {
      const seen = labels.map((l) => {
        const a = viewer.project(l.at);
        const b = l.to ? viewer.project(l.to) : null;
        return { a, b, on: a.visible && (!b || b.visible) };
      });
      const live = labels.map((_, i) => i).filter((i) => seen[i].on);
      const boxes = live.map((i) => {
        const { a, b } = seen[i];
        return { ax: b ? a.x - 20 : a.x, ay: b ? (a.y + b.y) / 2 : a.y, w: tags[i].offsetWidth, h: tags[i].offsetHeight };
      });
      const spots = layoutLabels(boxes, viewer.size, viewer.region, viewer.extent());
      tags.forEach((t, i) => (t.style.visibility = seen[i].on ? 'visible' : 'hidden'));
      groups.forEach((g, i) => (g.style.display = seen[i].on ? '' : 'none'));
      live.forEach((i, k) => {
        const { x, y, side } = spots[k];
        const { ax, ay, w, h } = boxes[k];
        tags[i].style.transform = `translate(${x.toFixed(1)}px, ${y.toFixed(1)}px)`;
        const flat = side === 'left' || side === 'right';
        const ex = side === 'left' ? x + w : flat ? x : Math.max(x + 10, Math.min(ax, x + w - 10));
        const ey = flat ? y + h / 2 : side === 'above' ? y + h : y;
        const bend = side === 'left' ? Math.max(ex, ax - 26) : flat ? Math.min(ex, ax + 26) : ex;
        const { a, b } = seen[i];
        const tick = (p: { x: number; y: number }) => `M${a.x - 28},${p.y}H${a.x}`;
        const d = b ? `${tick(a)}${tick(b)}M${ax},${a.y}V${b.y}M${ax},${ay}L${bend},${ey}L${ex},${ey}` : `M${ax},${ay}L${bend},${ey}L${ex},${ey}`;
        groups[i].querySelectorAll('path').forEach((p) => p.setAttribute('d', d));
        const [c1, c2] = groups[i].querySelectorAll('circle');
        c1.setAttribute('cx', String(a.x));
        c1.setAttribute('cy', String(a.y));
        if (c2 && b) {
          c2.setAttribute('cx', String(b.x));
          c2.setAttribute('cy', String(b.y));
        }
      });
    };
    // 挡没挡住要做一次拾取，转的时候不算，停下来再算
    const shade = () => {
      groups.forEach((g, i) => g.classList.toggle('behind', viewer.occluded(labels[i].at)));
    };
    const onRender = () => {
      place();
      window.clearTimeout(timer);
      timer = window.setTimeout(shade, 140);
    };
    const off = viewer.onRender(onRender);
    place();
    viewer.render();
    return () => {
      off();
      window.clearTimeout(timer);
    };
  }, [viewer, labels]);

  return (
    <div className="labels" ref={root}>
      <svg ref={svg} aria-hidden="true">
        {labels.map((l, i) => (
          <g key={i} className={l.tone}>
            <path className="halo" />
            <path className="lead" />
            <circle r="4" />
            {l.to && <circle r="4" />}
          </g>
        ))}
      </svg>
      {labels.map((l, i) => (
        <div key={i} className={`label ${l.tone}`}>
          {l.lines.map((t) => (
            <span key={t}>{t}</span>
          ))}
        </div>
      ))}
    </div>
  );
}
