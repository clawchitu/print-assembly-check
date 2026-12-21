import { useState } from 'react';

interface Props {
  src: string;
  alt: string;
  onHide: () => void;
}

/**
 * 引擎画的剖面图。图顶的总标题、左图的标题里写着内部动作号，擦掉再给人看。
 * 标题跟着图框上下移，所以每张图自己找左图的框；找不到就不放这张图。引擎不再写动作号以后，这个文件换回普通的 img。
 */
export const SectionImage = (p: Props) => <Cleaned key={p.src} {...p} />;

function Cleaned({ src, alt, onHide }: Props) {
  const [clean, setClean] = useState<string | null>(null);
  const wipe = (img: HTMLImageElement) => {
    const [w, h] = [img.naturalWidth, img.naturalHeight];
    const c = document.createElement('canvas').getContext('2d', { willReadFrequently: true });
    if (!c || !w || !h) return onHide();
    c.canvas.width = w;
    c.canvas.height = h;
    c.drawImage(img, 0, 0);
    const frame = leftFrame(c.getImageData(0, 0, w, h).data, w, h);
    if (!frame) return onHide();
    c.clearRect(0, 0, w, Math.round(h * HEAD));
    c.clearRect(0, 0, frame.right, frame.top);
    setClean(c.canvas.toDataURL());
  };
  return <img src={clean ?? src} alt={alt} style={clean ? undefined : { visibility: 'hidden' }} onLoad={clean ? undefined : (e) => wipe(e.currentTarget)} onError={onHide} />;
}

/** 总标题固定在图顶这一条里 */
const HEAD = 0.076;

/**
 * 左图的上边框：从最左边起头的第一条长横线，标题就在它上面。
 * 右边的小图离左边远，框更高也不会认成它；左图又窄又靠中间时认不出来，返回 null。
 */
export function leftFrame(rgba: ArrayLike<number>, w: number, h: number): { top: number; right: number } | null {
  const dark = (x: number, y: number) => {
    const i = (y * w + x) * 4;
    return rgba[i + 3] > 128 && rgba[i] + rgba[i + 1] + rgba[i + 2] < 384;
  };
  const long = w * 0.08; // 比任何一个字的横都长
  for (let y = Math.floor(h * 0.03); y < h * 0.6; y++) {
    for (let from = 0; from < w * 0.12; from++) {
      if (!dark(from, y)) continue;
      let x = from;
      while (x < w && dark(x, y)) x++;
      // 标题在框的正中，框很窄时标题比框宽
      if (x - from > long) return { top: y, right: Math.ceil(Math.max(x, (from + x) / 2 + w * 0.09)) };
      from = x;
    }
  }
  return null;
}
