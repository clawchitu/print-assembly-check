// 引擎允许、样例里没有的编号写法和找孔的第一层（第 1 轮评审给的用例）。
import { expect, it } from 'vitest';
import { detailOf } from '../src/model/detail';
import { buildModel } from '../src/model/model';
import { labelsOf } from '../src/model/scene';
import { headline } from '../src/model/verdict';
import { designBundle, sampleBundle } from './fixtures';

const edit = (fn: (b: any) => void, from = designBundle('legacy_v1')) => { const b: any = structuredClone(from); fn(b); return buildModel(b); };

it('1a 动作号叫 A，零件名「左 A 销」不能被改掉', () => {
  const to: any = { '14a': 'A', '14b': 'B', '14c': 'C' };
  const m = edit((b) => {
    delete b.assembly.plan;
    for (const s of b.assembly.steps) s.id = to[s.id] ?? s.id;
    for (const i of b.report.items) { i.step = to[i.step]; i.plan_step = i.step; }
    b.report.plan.steps = [{ id: 'A', name: '放', actions: ['A'] }, { id: 'B', name: '扶', actions: ['B'] },
      { id: 'C', name: '压', actions: ['C'], conclusion: '左 A 销 Φ2×12 被线夹挡住，装不上；另有 2 项没查' }];
  });
  expect(headline(m, 3)).toBe('左 A 销 Φ2×12 被线夹挡住，装不上；另有 2 项没查');
});
it.each([['从 0 编', ''], ['带前缀', 'step-']])('1b 查过的多于 8 步（%s）', (_n, p) => {
  const ids = Array.from({ length: 10 }, (_, i) => `${p}${i}`);
  const m = edit((b) => {
    b.assembly.steps = ids.map((id) => ({ id, action: 'place', part: 'palm', title: '放' }));
    b.report.items = ids.map((id) => ({ id: `${id}.final_clear`, step: id, plan_step: id, title: 't', status: 'pass', summary: '' }));
    b.report.plan.steps = ids.map((id) => ({ id, name: '放', actions: [id], conclusion: '这一步检查全部通过' }));
    b.report.verdict.first_line = `总步数未知（装配包里没有完整计划），查了 10 步：第 ${ids.slice(0, 8).join('、')} …… 步｜不通过 0`;
  });
  expect(m.firstLine).toContain('第 1、2、3、4、5、6、7、8 …… 步');
});
it('1c 没写标题也没写计划，步骤名不露动作号', () => {
  const m = edit((b) => { for (const s of b.assembly.steps) delete s.title; b.report.plan.steps.find((s: any) => s.id === '14').name = '14a'; });
  expect(m.steps.find((s) => s.n === 14)!.name).not.toContain('14a');
});
it('1d 用 --step 14 查，计划里分成 14a、14b、14c', () => {
  const m = edit((b) => {
    b.report.plan.steps = [{ id: '13b', name: '螺丝', actions: ['13b'], conclusion: '未查', reason: '这次只查了第 14 步，没选这一步' },
      ...['14a', '14b', '14c'].map((id) => ({ id, name: id, actions: [id], conclusion: 'x' }))];
    for (const i of b.report.items) i.plan_step = i.step;
  });
  expect(headline(m, 1)).not.toContain('第 14 步');
});

const first = (l: any, status: string) => edit((b) => {
  const e = b.report.items.find((i: any) => i.id === '14c.entry');
  Object.assign(e, { status, category: status === 'fail' ? 'cannot_assemble' : null, anchors: [] });
  e.details.layers[0] = l;
}, sampleBundle('原样'));
it.each([
  ['没找到孔', { hole: 'palm.A_l.guard', kind: 'hand', status: 'fail', why: '没找到孔' }, 'fail'],
  ['孔里有料', { hole: 'palm.A_l.guard', kind: 'hand', allowed_mm: 0, guide_chamfer_mm: 0, source: '孔里有料，找孔没有意义', expected_offset_mm: null, status: 'unchecked' }, 'unchecked'],
])('2 第一层%s，不能写「看得见」', (why, l, status) => {
  const m = first(l, status);
  const i = m.issues.find((x) => x.id === '14c.entry')!;
  const row = detailOf(m, i).evidence!.rows[0].map((c) => c.text).join('|');
  expect.soft(row).not.toContain('看得见');
  expect.soft(row).toContain(why);
  expect.soft(labelsOf(m, i)[0].lines.join()).not.toContain('看得见');
});

it('零件、孔的内部名正好是别人名字里的字，不改名字', () => {
  const m = edit((b) => {
    const s = JSON.stringify(b).replaceAll('"palm"', '"A"').replaceAll('"palm.A_l.guard"', '"SC09"');
    Object.assign(b, JSON.parse(s));
    b.report.items[0].summary = '左 A 销 Φ2×12 碰到手掌 v3，夹爪舵机 SC09 挡住，销在护板（SC09）里';
  });
  expect(m.issues[0].summary).toBe('左 A 销 Φ2×12 碰到手掌 v3，夹爪舵机 SC09 挡住，销在护板里');
});
const get = (m: ReturnType<typeof buildModel>, id: string) => m.issues.find((i) => i.id === id)!;
it('第一层的孔偏了：说没对齐，不说看得见', () => {
  const m = first({ hole: 'palm.A_l.guard', kind: 'hand', allowed_mm: 0.1, source: '第一层：手送销对孔（看得见），不算盲装', expected_offset_mm: null, status: 'unchecked' }, 'unchecked');
  const row = detailOf(m, get(m, '14c.entry')).evidence!.rows[0].map((c) => c.text).join('|');
  expect(row).not.toContain('看得见');
  expect(row).toContain('没对齐');
});
it('同一条里没出问题的那层不标红', () => {
  const m = edit(() => {}, sampleBundle('原样'));
  expect(labelsOf(m, get(m, '14c.entry')).map((l) => l.tone)).toEqual(['bad', 'ink']);
});
it('能拆的都拆了也顶不出来，要照说；工具只能跟多远也写出来', () => {
  const m = edit((b) => {
    const i = b.report.items.find((x: any) => x.id === '14c.removal');
    i.summary = '顶不出来，把能拆的挡路件都拆了也不行：从另一头顶，手掌 v3 挡住工具';
    i.details.direct[0].blocked_by = [{ part: 'palm', what: '工具跟不进去', tool_can_follow_mm: 9.8 }];
  }, sampleBundle('原样'));
  const d = detailOf(m, get(m, '14c.removal'));
  expect(d.body[0].lead).toBe('顶不出来，把能拆的挡路件都拆了也不行。');
  expect(d.short).toMatch(/^顶不出来，把能拆的挡路件都拆了也不行：/);
  expect(d.body[1].text).toContain('工具跟着销只能走 9.80 mm');
});
it('单边间隙和直径界限放在一起时，写明差一倍', () => {
  const m = edit(() => {}, sampleBundle('原样'));
  expect(detailOf(m, get(m, '14c.press')).evidence!.foot.join()).toContain('是表里单边间隙的两倍');
});

// 第 2 轮评审给的用例
const rename = (from: any, to: Record<string, string>) => {
  let s = JSON.stringify({ report: from.report, assembly: from.assembly });
  for (const [a, b] of Object.entries(to)) s = s.replaceAll(`"${a}"`, `"${b}"`);
  return { ...structuredClone(from), ...JSON.parse(s) };
};

it('a 孔号是 1、2、3：句子里的数不能变成孔名', () => {
  const b = rename(sampleBundle('原样'), { 'palm.A_l.guard': 'h-1', 'link_a_l.A': 'h-2', 'palm.A_l.deck': 'h-3' });
  const at: any = { 'h-1': '1', 'h-2': '2', 'h-3': '3' };
  for (const h of b.assembly.holes) h.id = at[h.id];
  const m = buildModel(b);
  expect.soft(m.firstLine).toBe(b.report.verdict.first_line);
  expect.soft(headline(m, 14)).toContain('等 3 项没查');
  const press = m.issues.find((i) => i.id === '14c.press')!;
  expect.soft(press.summary).toMatch(/^2 处紧配合/);
  expect.soft(press.suggestions![0].text).toContain('里的 1 处孔');
  expect.soft(detailOf(m, m.issues.find((i) => i.id === '14c.entry')!).evidence!.foot.join()).toContain('÷ 2 +');
});
it('b 步骤号和零件内部名一样：步骤还是步骤', () => {
  const b = rename(designBundle('legacy_v1'), { '14a': 'link_a_l', '14b': 'hold_link', '14c': 'pin_al' });
  b.report.plan.steps = ['link_a_l', 'hold_link', 'pin_al'].map((id) => ({ id, name: '放', actions: [id], conclusion: 'x' }));
  for (const i of b.report.items) i.plan_step = i.step;
  b.report.verdict.first_line = '总步数未知（装配包里没有完整计划），查了 3 步：第 link_a_l、hold_link、pin_al 步｜不通过 4';
  expect(buildModel(b).firstLine).toContain('第 1、2、3 步');
});
it('c 零件标签是孔号的开头：孔号不能漏出来', () => {
  const b: any = structuredClone(sampleBundle('原样'));
  b.assembly.parts.link_a_l.label = 'link_a_l';
  Object.assign(b.report.items.find((i: any) => i.id === '14b.locating'), { status: 'unchecked', category: null, reason: 'link_a_l.A 在模型里没找到，算不出容许量' });
  expect(buildModel(b).issues.find((i) => i.id === '14b.locating')!.reason).toBe('左内连杆在模型里没找到，算不出容许量');
});

it('孔号和零件内部名一样，说的是孔就写孔名；零件文件有问题时写零件名', () => {
  const m = edit((b) => {
    b.assembly.holes[1].id = 'link_a_l';
    b.report.items[0].summary = 'link_a_l 在模型里没找到，算不出容许量';
    b.report.items[1].summary = '未查：pin_al：文件版本和说明不符；palm：缺文件 x.step';
  });
  expect(m.issues[0].summary).toBe(`${m.bundle.assembly.holes![1].label}在模型里没找到，算不出容许量`);
  expect(m.issues[1].summary).toBe('未查：左 A 销 Φ2×12：文件版本和说明不符；手掌 v3：缺文件 x.step');
});
it('没写名字的零件和孔，内部名换掉；别的零件标签正好是它，不动', () => {
  const m = edit((b) => {
    delete b.assembly.parts.palm.label;
    delete b.assembly.holes[0].label;
    b.assembly.parts.pin_al.label = 'palm 销';
    b.report.items[0].summary = 'palm 销 碰到 palm，palm.A_l.guard 太紧';
  });
  expect(m.issues[0].summary).toBe('palm 销碰到一个没写名字的零件，没写名字的孔太紧');
});
