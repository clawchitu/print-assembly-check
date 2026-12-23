// 每一页从哪进、先点哪几下。菜单、折起来的一段不用写，look.mjs 会挨个点开。
// wide：手机上没有的。own：要连着检查程序、台上有自己的零件才有的；site：只有网站上那个样子才有的
import fs from 'node:fs';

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

export const PLACES = [
  { name: '首页', path: '/' },
  { name: '怎么装', path: '/setup' },
  { name: '没有这一页', path: '/nothing' },
  ...samples.map((s) => ({ name: `报告 ${s.name}`, path: `/r/${s.id}` })),
  { name: '对比 试改', path: `/r/${samples[2].id}..${samples[3].id}` },
  { name: '对比 整臂', path: `/r/${samples[1].id}..${samples[0].id}` },
  { name: '拼装 空的', path: '/assemble' },
  { name: '拼装 样例', path: '/assemble', wide: true },
  { name: '拼装 标准件', path: '/assemble', wide: true, site: true, act: (p) => p.click('标准件…') },
  { name: '动起来', path: '/move' },
  // 要连着 pac serve（--url 后面带钥匙）
  { name: '自己的 拼装', path: '/assemble', wide: true, own: true, act: bench },
  { name: '自己的 拿起一个', path: '/assemble', wide: true, own: true, act: async (p) => { await bench(p); await p.click('左内连杆'); } },
  { name: '自己的 对位', path: '/assemble', wide: true, own: true, act: async (p) => { await bench(p); await p.click('对位：左内连杆'); } },
  { name: '自己的 设关节', path: '/move', wide: true, own: true, act: joint },
  { name: '自己的 动作', path: '/move', wide: true, own: true, act: async (p) => { await done(p); await p.slide('.slide input', -40); await p.click('＋ 记下现在的样子'); } },
  { name: '自己的 重量和线', path: '/move', wide: true, own: true, act: async (p) => { await done(p); await p.click('重量、电压、线'); } },
];
