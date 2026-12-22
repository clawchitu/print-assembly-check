// 零件面板里的小图：用同一个 3D 画，离屏画一次存下来。画不出来的返回空，面板上放占位。
import { AZ, EL } from '../model/cut';
import type { ScenePart } from '../model/scene';
import type { PartGeometry } from '../three/loader';
import { Viewer } from '../three/viewer';

export async function drawThumbs(list: { part: ScenePart; g: PartGeometry }[]): Promise<Record<string, string>> {
  const host = document.createElement('div');
  host.style.cssText = 'position:fixed;left:-999px;top:0;width:72px;height:72px';
  document.body.append(host);
  const out: Record<string, string> = {};
  let v: Viewer | null = null;
  try {
    v = new Viewer(host);
    for (const x of list) {
      v.setParts([{ ...x, part: { ...x.part, pose: undefined, role: 'plain' } }]);
      v.follow(v.fitView(AZ, EL, { padding: 0.08 }));
      await new Promise<void>((ok) => {
        const off = v!.onRender(() => {
          out[x.part.name] = v!.canvas.toDataURL();
          off();
          ok();
        });
      });
    }
  } catch {
    // 画到哪算哪
  } finally {
    v?.dispose();
    host.remove();
  }
  return out;
}
