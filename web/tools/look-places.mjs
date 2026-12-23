// 每一页从哪进、先点哪几下。菜单、折起来的一段不用写，look.mjs 会挨个点开。
// has：这一页该有的，没有就算没走到。wide：手机上没有的。own：要连着检查程序、台上有自己的零件才有的；site：只有网站上那个样子才有的。cost：比一般的页慢几倍，分份时用
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';

const samples = JSON.parse(fs.readFileSync(new URL('../public/reports/samples.json', import.meta.url), 'utf8'));
const bench = async (p) => {
  await p.click('用样例零件试试');
  await p.until(() => document.querySelectorAll('.as-parts li').length > 5 && !document.querySelector('.viewer-note'));
};
const ARM = ['shoulder_module', 'servo_sh', 'horn_sh', 'upper_arm', 'servo_el', 'horn_el', 'forearm', 'servo_wr', 'palm'].map((f) => new URL(`../../fixtures/walle_arm_v11/${f}.step`, import.meta.url).pathname);
const pick = async (p, part) => {
  await p.click(part);
  await p.until(() => !!document.querySelector('.mv-spots button'));
  // 不是每个孔都有件跟着转，挨个试到认得出的
  for (let i = 0; !(await p.run(() => !!document.querySelector('.mv-setup'))); i++) {
    await p.run((k) => document.querySelectorAll('.mv-spots button')[k].click(), i);
    await p.settle();
  }
};
const joint = async (p) => {
  await p.files('input[type=file]', ARM);
  await p.until(() => !!document.querySelector('.mv-pick li button.as-name') && !document.querySelector('.viewer-note'));
  await pick(p, 'forearm');
};
const done = async (p) => { await joint(p); await p.click('设好了'); await p.click('加一个关节'); await pick(p, 'upper_arm'); await p.click('设好了'); };
// 一个写了怎么装的装配包，零件都在
const DIR = new URL('../../fixtures/walle_step14/', import.meta.url);
const PACK = fs.readdirSync(DIR).filter((f) => f.endsWith('.step') || f === 'assembly.json').map((f) => new URL(f, DIR).pathname);
const whole = async (p) => { await p.files('input[type=file]', PACK); await p.until(() => !!document.querySelector('.nd') && !document.querySelector('.viewer-note')); };
const unseen = async (p) => { await whole(p); await p.click('有，列出来'); await p.click('线'); await p.run(() => document.querySelector('.nd-parts button').click()); await p.settle(); };

/** 一个名字像软的，一个点了是软的 */
const softer = async (p) => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'look-'));
  process.on('exit', () => fs.rmSync(dir, { recursive: true, force: true }));
  const pad = path.join(dir, '左指尖硅胶垫.step');
  fs.copyFileSync(ARM[2], pad);
  await p.files('input[type=file]', [ARM[8], ARM[7], pad]);
  await p.until(() => document.querySelectorAll('.as-parts li').length === 3 && !document.querySelector('.viewer-note'));
  await p.click('palm');
  await p.click('这件是软的');
};

/** 对好两处，还没记成一步 */
const holding = async (p) => {
  await p.click('对位：左 A 销 Φ2×12');
  for (const spot of ['i9|s1', 'i1|h2']) {
    await p.until((s) => !!document.querySelector(`[data-spot="${s}"]`), spot);
    await p.run((s) => document.querySelector(`[data-spot="${s}"]`).click(), spot);
    await p.settle();
  }
};

export const PLACES = [
  { name: '首页', path: '/', has: 'a[href^="/r/"]' },
  { name: '怎么装', cost: 0.3, path: '/setup', has: 'pre, code' },
  { name: '给我的 AI 用', cost: 0.3, path: '/ai', has: 'pre, code' },
  { name: '没有这一页', cost: 0.3, path: '/nothing', has: 'button, a' },
  ...samples.map((s) => ({ name: `报告 ${s.name}`, path: `/r/${s.id}`, has: '.gist, .whole-title' })),
  { name: '对比 试改', path: `/r/${samples[2].id}..${samples[3].id}`, has: '.pane-card, .sheet' },
  { name: '对比 整臂', cost: 3, path: `/r/${samples[1].id}..${samples[0].id}`, has: '.pane-card, .sheet' },
  { name: '拼装 手机上', path: '/assemble', has: '.link, .as-parts' },
  { name: '拼装 样例', path: '/assemble', wide: true, site: true, has: '.as-parts li' },
  { name: '拼装 一步的细节', path: '/assemble', wide: true, site: true, has: '.as-held', act: async (p) => { await p.click('帮我摆好'); await p.click('点开看细节'); } },
  { name: '拼装 拿着件', path: '/assemble', wide: true, site: true, has: '.as-confirm', act: holding },
  { name: '拼装 标准件', cost: 3, path: '/assemble', has: '.as-library .chip', wide: true, site: true, act: (p) => p.click('标准件…') },
  { name: '动起来', path: '/move', site: true, has: '.mv-play' },
  { name: '动起来 收起关节', path: '/move', site: true, wide: true, has: '.mv-play', act: async (p) => { await p.run(() => document.querySelector('[aria-label="收起关节"]')?.click()); await p.settle(); } },
  { name: '动起来 还没放零件', path: '/move', wide: true, own: true, has: 'input[type=file]' },
  // 要连着 pac serve（--url 后面带钥匙）
  { name: '自己的 拼装', has: '.as-parts li', path: '/assemble', wide: true, own: true, act: bench },
  { name: '自己的 拿起一个', has: '.as-parts li.on', path: '/assemble', wide: true, own: true, act: async (p) => { await bench(p); await p.click('左内连杆'); } },
  { name: '自己的 对位', has: '.as-align', path: '/assemble', wide: true, own: true, act: async (p) => { await bench(p); await p.click('对位：左内连杆'); } },
  { name: '自己的 软的', has: '.as-soft', path: '/assemble', wide: true, own: true, act: softer },
  { name: '自己的 设关节', has: '.mv-setup', path: '/move', wide: true, own: true, act: joint },
  { name: '自己的 动作', has: '.mv-table tbody tr + tr', path: '/move', wide: true, own: true, act: async (p) => { await done(p); await p.slide('.slide input', -40); await p.click('＋ 记下现在的样子'); } },
  { name: '自己的 重量和线', has: '.mv-setup', path: '/move', wide: true, own: true, act: async (p) => { await done(p); await p.click('重量、电压、线'); } },
  { name: '自己的 没画进来的东西', has: '.nd', path: '/assemble', wide: true, own: true, act: whole },
  { name: '自己的 列没画进来的', has: '.nd-parts', path: '/assemble', wide: true, own: true, act: unseen },
  { name: '自己的 列好了', has: '.nd ul li', path: '/assemble', wide: true, own: true, act: async (p) => { await unseen(p); await p.click('好了'); await p.click('就这些'); await p.until(() => !document.querySelector('.nd-parts') && !!document.querySelector('.nd details')); } },
];
