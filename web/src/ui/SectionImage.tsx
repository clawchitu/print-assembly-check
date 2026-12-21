import { useEffect, useState } from 'react';

/**
 * 引擎画的剖面图。图顶的总标题、左边那张图的标题里写着内部动作号，裁掉再给人看。
 * 标题跟着图框上下移，所以每张图自己找图框；找不到就不放这张图。引擎不再写动作号以后，这个文件换回普通的 img。
 */
export function SectionImage({ src, alt, onHide }: { src: string; alt: string; onHide: () => void }) {
  const [clip, setClip] = useState<string | null>(null);
  useEffect(() => setClip(null), [src]);
  const measure = (img: HTMLImageElement) => {
    const [w, h] = [img.naturalWidth, img.naturalHeight];
    const c = document.createElement('canvas').getContext('2d', { willReadFrequently: true });
    if (!c || !w || !h) return onHide();
    c.canvas.width = w;
    c.canvas.height = h;
    c.drawImage(img, 0, 0);
    const shape = titleClip(c.getImageData(0, 0, w, h).data, w, h);
    if (shape) setClip(shape);
    else onHide();
  };
  return <img src={src} alt={alt} style={clip ? { clipPath: clip } : { visibility: 'hidden' }} onLoad={(e) => measure(e.currentTarget)} onError={onHide} />;
}

/** 总标题固定在图顶这一条里 */
const HEAD = 0.076;

/** 裁掉两行标题的形状。左图的上边框是左半边第一条长横线，它上面就是标题 */
export function titleClip(rgba: ArrayLike<number>, w: number, h: number): string | null {
  const dark = (x: number, y: number) => rgba[(y * w + x) * 4 + 3] > 128 && rgba[(y * w + x) * 4] + rgba[(y * w + x) * 4 + 1] + rgba[(y * w + x) * 4 + 2] < 384;
  const long = w * 0.08; // 比任何一个字的横都长
  for (let y = Math.floor(h * 0.03); y < h * 0.6; y++) {
    let from = 0;
    for (let x = 0; x <= w * 0.75; x++) {
      if (dark(x, y)) continue;
      if (x - from > long) {
        if (from > w * 0.3) break; // 先碰到的是右边的小图，左图的框没认出来
        const top = `${((100 * y) / h).toFixed(2)}%`;
        const head = `${(100 * HEAD).toFixed(2)}%`;
        // 标题在框的正中，框很窄时标题比框宽
        const right = `${(100 * Math.max(x / w, (from + x) / 2 / w + 0.09)).toFixed(2)}%`;
        return `polygon(0 ${top}, ${right} ${top}, ${right} ${head}, 100% ${head}, 100% 100%, 0 100%)`;
      }
      from = x + 1;
    }
  }
  return null;
}
