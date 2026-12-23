// 走查不画 3D 的像素，3D 整个不出来它也看不见。这里真画一页：每个件都画了，画面不是空的。
import fs from 'node:fs';

const PARTS = JSON.parse(fs.readFileSync(new URL('../public/parts/walle_step14.json', import.meta.url), 'utf8')).parts.length;

/** 在页面里跑：每块画布最近一帧画了几笔（左栏的小图是另一块画布画的，不能混着数）。零件的面不分份，一个件一笔 drawArrays 画面、一笔 drawElementsInstanced 画线；清一次屏是新的一帧 */
const count = () => {
  const gl = WebGL2RenderingContext.prototype;
  const by = new WeakMap();
  const watch = (name, seen) => { const real = gl[name]; gl[name] = function (...a) { if (!by.has(this.canvas)) by.set(this.canvas, { faces: 0, lines: 0 }); seen(by.get(this.canvas), a); return real.apply(this, a); }; };
  watch('clear', (n, [bits]) => { if (bits & gl.COLOR_BUFFER_BIT) Object.assign(n, { faces: 0, lines: 0 }); });
  watch('drawArrays', (n) => { n.faces += 1; });
  watch('drawElementsInstanced', (n) => { n.lines += 1; });
  window.lookDrawn = () => by.get(document.querySelector('.as-stage canvas')) ?? { faces: 0, lines: 0 };
};

/** 只留画布截一张，看和角上那点颜色不一样的占几成 */
const inked = async (png) => {
  const img = new Image();
  img.src = `data:image/png;base64,${png}`;
  await img.decode();
  const c = Object.assign(document.createElement('canvas'), { width: img.width, height: img.height }).getContext('2d');
  c.drawImage(img, 0, 0);
  const { data } = c.getImageData(0, 0, img.width, img.height);
  let n = 0;
  for (let i = 0; i < data.length; i += 4) if (Math.abs(data[i] - data[0]) + Math.abs(data[i + 1] - data[1]) + Math.abs(data[i + 2] - data[2]) > 30) n += 1;
  return n / (data.length / 4);
};

/** 哪里不对，对就是空的 */
export async function drawn(p, root) {
  await p.send('Page.addScriptToEvaluateOnNewDocument', { source: `(${count})();` });
  await p.go(`${root}/assemble`);
  await p.until(() => !!document.querySelector('.as-parts li') && !!document.querySelector('canvas'));
  await p.settle();
  const { faces, lines } = await p.run(() => window.lookDrawn());
  await p.run(() => { const s = document.createElement('style'); s.textContent = 'body * { visibility: hidden !important; } canvas { visibility: visible !important; }'; document.head.append(s); });
  await p.settle();
  const part = await p.run(inked, (await p.send('Page.captureScreenshot')).data);
  console.log(`真画 3D：台上 ${PARTS} 个件，画了 ${faces} 个的面、${lines} 个的线，占画面 ${(part * 100).toFixed(1)}%`);
  return [
    ...(faces === PARTS && lines === PARTS ? [] : [`3D 少画了：台上 ${PARTS} 个件，画了 ${faces} 个的面、${lines} 个的线`]),
    ...(part > 0.01 ? [] : ['3D 是空的：画布上什么都没有']),
  ];
}
