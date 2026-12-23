// 真浏览器里把每一页走一遍，找叠在一起的字、被裁掉的字、出了窗口的菜单。jsdom 不排版，单元测试看不见这些。
//   npm run build && npm run look            全走
//   npm run look -- --shots <文件夹> [--only 动起来] [--size 1350×700]    只走一部分，留图
//   npm run look -- --part 1/4    分成四份，只走第一份（CI 里并着走）
//   npm run look -- --url 'http://127.0.0.1:…/#key=…'    连着 pac serve 走，多看自己的零件那几页
// 用机器上的 Chrome（CHROME=… 可以指别的），不多装东西。--with <模块>：换别的浏览器，模块给出 { tab, errors, close }，等画完、不画 3D 像素这些要它自己做
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { parseArgs } from 'node:util';
import { preview } from 'vite';
import { deal } from './look-deal.mjs';
import { drawn } from './look-draw.mjs';
import { find } from './look-page.mjs';
import { PLACES } from './look-places.mjs';

/** 宽、高、字放大几倍、是不是手机。deep：点到第二层，别的大小只点第一层。1350×700 是普通笔记本上浏览器里剩下的大小 */
const SIZES = [
  { w: 1350, h: 700, deep: true },
  { w: 1350, h: 700, zoom: 1.25 },
  { w: 1440, h: 900 },
  { w: 1512, h: 982 },
  { w: 1024, h: 700 },
  { w: 800, h: 600 },
  { w: 390, h: 844, phone: true, deep: true },
  { w: 390, h: 844, phone: true, zoom: 1.25 },
  { w: 360, h: 640, phone: true },
];

const { values: opt } = parseArgs({ options: { shots: { type: 'string' }, only: { type: 'string' }, url: { type: 'string' }, size: { type: 'string' }, part: { type: 'string' }, with: { type: 'string' } } });
const CHROME = !opt.with && [...(process.env.CHROME ? [process.env.CHROME] : ['/usr/bin/google-chrome', '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'])].find((f) => f && fs.existsSync(f));
if (!CHROME && !opt.with) throw new Error('没找到 Chrome，用 CHROME=<路径> 指一个');
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function open() {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'look-'));
  const chrome = spawn(CHROME, ['--headless=new', '--remote-debugging-port=0', `--user-data-dir=${dir}`, '--no-first-run', '--no-default-browser-check', '--enable-unsafe-swiftshader', '--hide-scrollbars', ...(process.env.CI ? ['--no-sandbox'] : []), 'about:blank'], { stdio: 'ignore' });
  // 中途被停，浏览器也跟着停
  process.on('exit', () => { chrome.kill(); fs.rmSync(dir, { recursive: true, force: true, maxRetries: 5 }); });
  for (const sig of ['SIGINT', 'SIGTERM']) process.on(sig, () => process.exit(1));
  const port = path.join(dir, 'DevToolsActivePort');
  for (let i = 0; !fs.existsSync(port) || !fs.readFileSync(port, 'utf8').includes('\n'); i++) {
    if (i > 200) throw new Error('Chrome 没开起来');
    await sleep(100);
  }
  const [at, name] = fs.readFileSync(port, 'utf8').split('\n');
  const ws = new WebSocket(`ws://127.0.0.1:${at}${name}`);
  await new Promise((ok, no) => { ws.onopen = ok; ws.onerror = no; });
  let n = 0;
  const waits = new Map();
  const errors = [];
  ws.onmessage = ({ data }) => {
    const m = JSON.parse(data);
    if (m.method === 'Runtime.exceptionThrown') errors.push(m.params.exceptionDetails.exception?.description ?? m.params.exceptionDetails.text);
    const w = waits.get(m.id);
    if (!w) return;
    waits.delete(m.id);
    if (m.error) w.no(new Error(`${w.method}：${m.error.message}`));
    else w.ok(m.result);
  };
  // 浏览器没了就说没了，别一直等
  let gone = false;
  ws.onclose = () => { gone = true; for (const w of waits.values()) w.no(new Error(`${w.method}：Chrome 没了`)); waits.clear(); };
  const send = (method, params = {}, sessionId = undefined) => gone ? Promise.reject(new Error('Chrome 没了')) : new Promise((ok, no) => { waits.set(++n, { ok, no, method }); ws.send(JSON.stringify({ id: n, method, params, sessionId })); });
  const close = async () => { if (chrome.exitCode === null && chrome.signalCode === null) { chrome.kill(); await new Promise((r) => chrome.once('exit', r)); } fs.rmSync(dir, { recursive: true, force: true, maxRetries: 5 }); };
  return { send, errors, close };
}

/** 一张新的页，什么都没存过 */
async function tab(chrome, size) {
  const { browserContextId } = await chrome.send('Target.createBrowserContext');
  const { targetId } = await chrome.send('Target.createTarget', { url: 'about:blank', browserContextId });
  const { sessionId } = await chrome.send('Target.attachToTarget', { targetId, flatten: true });
  const send = (method, params) => chrome.send(method, params, sessionId);
  await send('Runtime.enable');
  await send('Page.enable');
  await send('Emulation.setDeviceMetricsOverride', { width: size.w, height: size.h, deviceScaleFactor: 1, mobile: !!size.phone });
  // 几张页一起开着，每张都当在最前面：不然浏览器会停掉后面那几张的画面
  await send('Emulation.setFocusEmulationEnabled', { enabled: true });
  // 镜头直接到位，不一帧帧飞过去
  await send('Emulation.setEmulatedMedia', { features: [{ name: 'prefers-reduced-motion', value: 'reduce' }] });
  // 只看字和菜单，不看 3D 里画了什么。CI 没有显卡，每个像素都是处理器画的，时间大半花在这上面：不留图就不上色，场景、标注、点选照算
  if (!opt.shots && !size.draw) await send('Page.addScriptToEvaluateOnNewDocument', { source: "for (const k of ['drawArrays', 'drawElements', 'drawArraysInstanced', 'drawElementsInstanced', 'drawRangeElements']) WebGL2RenderingContext.prototype[k] = () => {};" });
  if (size.phone) await send('Emulation.setTouchEmulationEnabled', { enabled: true });
  const run = async (f, ...args) => {
    const r = await send('Runtime.evaluate', { expression: `(${f})(...${JSON.stringify(args)})`, awaitPromise: true, returnByValue: true });
    if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description ?? r.exceptionDetails.text);
    return r.result.value;
  };
  const until = async (f, ...args) => {
    for (let i = 0; i < 1200; i++) {
      if (await run(f, ...args)) return;
      await sleep(50);
    }
    throw new Error(`等不到：${f} ${JSON.stringify(args)}`);
  };
  // 最后等两帧：标注跟着 3D 走，机器忙时晚一帧才到位，量早了会说它被裁掉
  const settle = () => run(async () => { await document.fonts.ready; for (let i = 0; i < 100; i++) { await new Promise((r) => setTimeout(r, 150)); if (!/正在取/.test(document.body.innerText)) break; if (i === 99) throw new Error('等了 15 秒，还在取'); } await new Promise((r, no) => { const late = setTimeout(() => no(new Error('等了 10 秒，这一页不出画面')), 10000); requestAnimationFrame(() => requestAnimationFrame(() => setTimeout(() => { clearTimeout(late); r(); }))); }); });
  const p = {
    send, run, until, settle, size,
    /** 点写着这几个字（或叫这个名字）的 */
    click: async (name) => { await until((n) => !!window.look.named(n), name); await run((n) => window.look.named(n).click(), name); await settle(); },
    slide: async (css, to) => { await run((c, v) => { const el = document.querySelector(c); Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(el, v); el.dispatchEvent(new Event('input', { bubbles: true })); }, css, to); await settle(); },
    files: async (css, files) => {
      const { root } = await send('DOM.getDocument');
      const { nodeId } = await send('DOM.querySelector', { nodeId: root.nodeId, selector: css });
      await send('DOM.setFileInputFiles', { nodeId, files });
    },
    go: async (url) => {
      await send('Page.addScriptToEvaluateOnNewDocument', { source: `window.look = (${find})(${size.zoom ?? 1});` });
      await send('Page.navigate', { url });
      await until(() => document.readyState === 'complete' && !!window.look && !!document.querySelector('main, h1') && !/正在(取|打开)/.test(document.body.innerText));
      await run(() => window.look.start());
      await settle();
    },
    shot: async (file) => { const { data } = await send('Page.captureScreenshot'); fs.writeFileSync(file, Buffer.from(data, 'base64')); },
    close: () => chrome.send('Target.disposeBrowserContext', { browserContextId }),
  };
  return p;
}

const server = opt.url ? null : await preview({ root: path.join(import.meta.dirname, '..'), preview: { host: '127.0.0.1', port: 0 }, logLevel: 'error' });
const [root, key] = (opt.url ?? `http://127.0.0.1:${server.httpServer.address().port}/`).split(/\/#|\/$/);
if (opt.shots) fs.mkdirSync(opt.shots, { recursive: true });
const chrome = opt.with ? await (await import(path.resolve(opt.with))).default() : await open();
const wrong = new Map();
let looked = 0;
const skipped = new Set();
const took = [];
try {
  const part = opt.part && (([n, of]) => ({ n, of }))(opt.part.split('/').map(Number));
  const work = SIZES.flatMap((size) => PLACES.map((place) => ({ size, place, big: `${size.w}×${size.h}${size.zoom ? ` 字放大 ${size.zoom} 倍` : ''}` })))
    .filter(({ size, place, big }) => !(place.wide && size.w <= 760) && !(place.own && !key) && !(place.site && key) && (!opt.only || place.name.includes(opt.only)) && (!opt.size || big.startsWith(opt.size)));
  const mine = deal(work, part);
  const one = async ({ size, place, big }) => {
    const began = Date.now();
    const p = await (chrome.tab ?? tab.bind(null, chrome))(size, find);
    const mark = (what, where) => wrong.set(what, [...(wrong.get(what) ?? []), where]);
    const see = async (what) => {
      looked += 1;
      for (const f of await p.run(() => window.look.find())) mark(`${place.name}｜${f}`, `${big} ${what}`);
      if (opt.shots) await p.shot(path.join(opt.shots, `${place.name}-${what}-${size.w}${size.zoom ? 'x' : ''}.png`.replaceAll(/[\s/「」…]/g, '')));
    };
    try {
      await p.go(root + place.path + (key ? `#${key}` : ''));
      await place.act?.(p);
      // 数据没取到，页面上只剩一句「取不到」，也没有字叠着：得先看见这一页该有的
      await p.until((css) => !!document.querySelector(css), place.has);
      await see('平常');
      // 鼠标移上去才显出来的，一次都显出来
      await p.run(() => window.look.hover(true));
      await see('悬停');
      await p.run(() => window.look.hover(false));
      // 能点开的挨个点开：菜单、折起来的一段、能选的一行
      let n = await p.run((most) => window.look.folds(most), size.deep ? 10 : 4);
      for (let i = 0; i < n; i++) {
        const name = await p.run((k) => window.look.unfold(k), i);
        if (name === null) continue;
        await p.settle();
        await see(`点开「${name}」`);
        if (size.deep) n = await p.run(() => window.look.more());
        await p.run(() => window.look.fold());
      }
      for (const m of await p.run(() => window.look.missed())) skipped.add(`${place.name}「${m}」`);
    } catch (e) {
      mark(`${place.name}｜走不下去：${e.message}`, big);
      if (opt.shots) await p.shot(path.join(opt.shots, `走不下去-${place.name}-${size.w}.png`.replaceAll(' ', '')));
    }
    await p.close().catch(() => {});
    took.push({ what: `${place.name} ${big}`, s: Math.round((Date.now() - began) / 1000) });
  };
  // 真画一遍，分份时只有第一份做
  if (!opt.with && !key && !opt.only && !opt.size && (part?.n ?? 1) === 1) {
    const p = await tab(chrome, { ...SIZES[0], draw: true });
    try { for (const what of await drawn(p, root)) wrong.set(what, []); } catch (e) { wrong.set(`真画 3D 走不下去：${e.message}`, []); }
    await p.close().catch(() => {});
  }
  await Promise.all(Array.from({ length: 4 }, async () => { for (let job = mine.shift(); job; job = mine.shift()) await one(job); }));
} finally {
  await chrome.close();
  await server?.close();
}
for (const e of new Set(chrome.errors)) wrong.set(`页面报错：${e}`, []);
console.log(`看了 ${looked} 个样子，${wrong.size} 处不对`);
console.log(`最慢的：${took.sort((a, b) => b.s - a.s).slice(0, 8).map((t) => `${t.what} ${t.s} 秒`).join('；')}`);
if (skipped.size) console.log(`点过别的就没了，没点到：${[...skipped].join('、')}`);
for (const [what, where] of wrong) console.log(`✗ ${what}\n    ${[...new Set(where)].slice(0, 4).join('；')}${where.length > 4 ? `；一共 ${where.length} 次` : ''}`);
process.exit(wrong.size || !looked ? 1 : 0);
