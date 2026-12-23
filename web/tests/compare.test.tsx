// 对比页照引擎的结果显示。对比结果都是真引擎出的（public/reports/compare、tests/compare）
import fs from 'node:fs';
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';
import { type Comparison, type Group, compareCoverage, coverageShort, pairText, readCompare } from '../src/model/compare';
import { type Model, buildModel } from '../src/model/model';
import { Compare } from '../src/pages/Compare';
import { idFrom } from '../src/pages/Home';
import { design, designCompare, sample, sampleBundle, sampleCompare, samples, stubCompare } from './fixtures';

afterEach(cleanup);
const A = sample('原样');
const B = sample('试改 B');
const INTERNAL = /link_a|palm|servo_|pin_al|hex_|_screw|14[abc]|r-[0-9a-f]{16}|undefined|NaN|null|\[object/;
const pub = (a: string, b: string) => readCompare(sampleCompare(a, b), sample(a), sample(b))!;
const own = (a: string, b: string) => readCompare(designCompare(a, b), design(a), design(b))!;
const count = (c: Comparison) => {
  const n: Record<Group, number> = { changed: 0, appeared: 0, remains: 0, solved: 0, unchecked: 0, always_pass: 0 };
  for (const p of c.pairs) n[p.group]++;
  return Object.values(n);
};
const pair = (c: Comparison, id: string) => c.pairs.find((p) => p.id === id)!;
const why = (c: Comparison) => c.stop.map((r) => r.text);
const UNKNOWN = '引擎还写了别的要停的原因，这个页面不认识，用 pac compare 看原文';
// 整条手臂和单独一步不是同一套东西，入口页不让对比
const subject = (s: { name: string }) => sampleBundle(s.name).report.package.name;
const DIRECTIONS = samples.flatMap((a) => samples.filter((b) => b !== a && subject(b) === subject(a)).map((b): [string, string] => [a.name, b.name]));

describe('公开样例', () => {
  it.each(DIRECTIONS)('%s → %s：有引擎的对比，和两份报告对得上，不露内部编号', (a, b) => {
    const c = pub(a, b);
    expect(c).not.toBeNull();
    for (const t of [...c.stop.flatMap((r) => [r.text, ...(r.changes ?? [])]), ...c.notes, ...c.pairs.map((p) => p.note)]) expect(t).not.toMatch(INTERNAL);
  });
  it('多装了一个件：只说多了哪个，不把整串抄两遍', () => {
    expect(pub('原样', '试改 B').stop.at(-1)!.changes![0]).toBe('开始时装着的件：多了「线夹」');
    expect(pub('试改 B', '原样').stop.at(-1)!.changes![0]).toBe('开始时装着的件：少了「线夹」');
  });
  it('没有多余的、对不上样例的对比文件', () => {
    const ids = samples.map((s) => s.id);
    for (const f of fs.readdirSync('public/reports/compare')) {
      const [a, b] = f.replace('.json', '').split('_');
      expect(ids).toEqual(expect.arrayContaining([a, b]));
    }
  });
  it('原样 → 试改 B：六组的数和引擎一样', () => expect(count(pub('原样', '试改 B'))).toEqual([0, 1, 1, 1, 6, 4]));
  it('原样 → 试改 A：要求变了才过的，不算解决', () => {
    const c = pub('原样', '试改 A');
    expect(count(c)).toEqual([1, 0, 1, 1, 5, 5]);
    expect(pair(c, '14c.press')).toMatchObject({ group: 'changed', affected: true });
    expect(pair(c, '14c.press').note).toBe('不算解决：这条用到的要求也改了（「护板」孔：配合原来是紧配合，现在是滑配合），是修好了还是要求放松了，要人看一眼。');
    expect(why(c)).toEqual(['1 条原来没问题，这次没查成', '1 条原来有问题，这次没查成，不算解决', '两版的要求有 1 处不一样，要人确认']);
    expect(c.stop[2].changes).toEqual(['「护板」孔：配合原来是紧配合，现在是滑配合']);
  });
});

describe('引擎的每种说法都写成人话', () => {
  it('没有要停的', () => expect(own('original', 'locating_boss').stop).toEqual([]));
  it('同一版', () => expect(why(own('original', 'original'))).toEqual(['两份查的是同一版，没有改东西']));
  it('原来通过、原来不通过，这次没查成', () => {
    const c = own('original', 'missing_pin_diameter');
    expect(why(c)).toEqual(['3 条原来没问题，这次没查成', '3 条原来有问题，这次没查成，不算解决', '两版的要求有 1 处不一样，要人确认']);
    expect(pair(c, '14c.pin').note).toMatch(/^原来没问题，这次没查成，不能当它还没问题。这一处的要求也改了：/);
    expect(pair(c, '14c.press').note).toMatch(/^原来有问题，这次没查成，不算解决。/);
  });
  it('原来没查', () => {
    const c = own('missing_pin_diameter', 'original');
    expect(pair(c, '14c.press').note).toMatch(/^原来那版没查这一项，不能说是这次改坏的，但一样要处理。/);
    expect(pair(c, '14c.pin')).toMatchObject({ group: 'unchecked' });
    expect(pair(c, '14c.pin').note).toMatch(/^原来没查，这次没问题，没法比。/);
  });
  it('牵涉到的地方多了', () => expect(pair(pub('原样', '试改 B'), '14c.removal').note).toMatch(/^牵涉到的零件或孔比原来多了。/));
  it('更重了、少了一条、少查了步骤、基准换了、引擎不同', () => {
    const drop = (m: Model, id: string) => ({ ...m, issues: m.issues.filter((i) => i.id !== id) });
    const now = drop(A, '14c.pin');
    const base = stubCompare(A, now);
    const c = readCompare({
      ...base, stop: true, baseline_changed: true, engine_differs: true,
      still: base.still!.map((p) => (p.id === '14c.removal' ? { ...p, marks: ['worse'] } : p)),
      coverage_change: { dropped_steps: ['14'], dropped_items: ['14c.pin'] },
    }, A, now)!;
    expect(why(c)).toEqual(['1 条原来没问题，这次没查成', '第 14 步原来查了，这次没查', '1 条原来有，新的这份报告里没有了', '1 条比原来更严重', '两版确认过的要求不是同一份，或者只有一版确认过']);
    expect(pair(c, '14c.pin').note).toBe('原来没问题，新的这份报告里没有这一条，不能当它还没问题。');
    expect(pair(c, '14c.removal').note).toBe('比原来更严重：原来拆不出，现在拆不出。');
    expect(c.notes).toEqual(['两份不是同一版引擎查的，规则版本一样，可以比。']);
  });
  it('件换过要重新说一遍的，写一句，不算要停', () => {
    const c = readCompare(stubCompare(A, A, { say_again: '有没有没画进来的东西，是按以前的件说的' }), A, A)!;
    expect([c.stop, c.notes]).toEqual([[], ['新版的件换过，有没有没画进来的东西要重新说一遍。']]);
    expect(readCompare(stubCompare(A, A, { say_again: null }), A, A)!.notes).toEqual([]);
  });
  it('说要停、原因不认识：也要停', () => expect(why(readCompare(stubCompare(A, A, { stop: true }), A, A)!)).toEqual([UNKNOWN]));
  it('引擎写的原因比页面认得的多：说还有别的', () => {
    const c = structuredClone(sampleCompare('原样', '试改 A'));
    c.stop_reasons!.push('以后才有的原因');
    expect(why(readCompare(c, A, sample('试改 A'))!).at(-1)).toBe(UNKNOWN);
  });
});

describe('对比文件和报告对不上，不照着显示', () => {
  const real = () => structuredClone(sampleCompare('原样', '试改 B'));
  it.each<[string, (c: any) => void]>([
    ['把还不通过的说成解决了', (c) => c.resolved.push(c.still.pop())],
    ['把没查的说成一直通过', (c) => c.always_pass.push(c.unchecked.pop())],
    ['少了一条', (c) => c.unchecked.pop()],
    ['多了报告里没有的', (c) => c.always_pass.push('14z.path')],
    ['没说原来通过、这次没查成', (c) => { for (const p of c.unchecked) p.marks = []; }],
    ['明明要停，写成不用停', (c) => { c.stop = false; }],
    ['少写了没有的条目', (c) => { c.coverage_change.dropped_items = ['14c.pin']; }],
    ['一条写了两遍', (c) => c.still.push(c.still[0])],
    ['要求变了、却没写变了什么', (c) => { const p = c.resolved.pop()!; c.requirement_changed.push({ ...p, requirements: [] }); }],
    ['要求变了的挪进解决了', (c) => { const p = c.resolved[0]; p.requirements = ['limits']; }],
  ])('%s', (_n, spoil) => {
    const c = real();
    spoil(c);
    expect(readCompare(c, A, B)).toBeNull();
    render(<Compare compare={c} left={A} right={B} issueId={null} />);
    expect(screen.getByRole('heading').textContent).toBe('对比打不开');
  });
});

describe('对比页', () => {
  it('一边没查的，写清哪边没查、另一边怎么样', () => {
    expect(pairText(pair(pub('原样', '试改 B'), '14c.press'), A, B)).toMatch(/^原样有问题；试改 B 没查：/);
  });
  it('顶上只写一个数，哪几步点开看', () => {
    expect(coverageShort(A, B)).toMatch(/^2[78] 步没查/);
  });
  it('查的步骤说得清', () => expect(compareCoverage(A, B)).toBe('两版都只查了第 14 步，其余 27 步没查'));

  it('新冒出来的排前面，未查那组里不通过的一边露出类别，没有内部编号', () => {
    const { container } = render(<Compare compare={sampleCompare('原样', '试改 B')} left={A} right={B} issueId={null} />);
    const t = container.textContent!;
    expect(t.indexOf('先别接着改，有 5 件事要人看')).toBeGreaterThan(-1);
    expect(container.querySelector('.pairs')!.textContent!.indexOf('新冒出来 1')).toBe(0);
    expect(container.querySelector('[data-pair="14c.press"]')!.textContent).toContain('原样难装');
    expect(t).not.toMatch(INTERNAL);
    expect(container.querySelector('.pair-unchecked [data-mark="pass"]')).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: /一直没问题 4/ }));
    expect(container.querySelectorAll('.pair-always_pass .pair')).toHaveLength(4);
  });
  it('要求变了的记号不是勾，也不在「解决了」里', () => {
    const { container } = render(<Compare compare={sampleCompare('原样', '试改 A')} left={A} right={sample('试改 A')} issueId={null} />);
    expect(container.querySelector('.pair-changed [data-mark="pass"]')).toBeNull();
    expect(container.querySelector('.pair-solved')!.textContent).not.toContain('压不压得动');
  });
  it('点原因，跳到说的那一条', () => {
    const { container } = render(<Compare compare={sampleCompare('原样', '试改 B')} left={A} right={B} issueId={null} />);
    fireEvent.click(within(container.querySelector('.stop') as HTMLElement).getByRole('button', { name: /牵涉到的零件或孔/ }));
    expect(container.querySelector('.pair.on')!.getAttribute('data-pair')).toBe('14c.removal');
  });
  it('没有要停的，也说还不通过的要处理', () => {
    const { container } = render(<Compare compare={designCompare('original', 'locating_boss')} left={design('original')} right={design('locating_boss')} issueId={null} />);
    expect(container.querySelector('.stop')!.textContent).toBe('和原来比，没有变坏的地方。还有问题的、没查的，照旧要处理。');
  });
  it('还没比过：给出两行命令，不自己比', () => {
    const { container } = render(<Compare compare={null} left={A} right={B} issueId={null} />);
    expect(screen.getByRole('heading').textContent).toBe('这两份还没对比过');
    expect(container.querySelector('pre')!.textContent).toBe(`pac compare ${A.id} ${B.id} --json > compare.json\nnpm run add-compare -- compare.json`);
    expect(container.textContent).not.toMatch(/解决了|一直没问题/);
  });
  it('不能比：规则不同、没有一条对得上，各说各的', () => {
    const b: any = structuredClone(sampleBundle('试改 B'));
    b.report.versions.rules = 2;
    const no = { base: A.id, head: B.id, comparable: false };
    const { container, rerender } = render(<Compare compare={no} left={A} right={buildModel(b)} issueId={null} />);
    expect(container.textContent).toContain('检查规则变过，不能直接比');
    expect(container.querySelector('li')).toBeNull();
    rerender(<Compare compare={{ ...no, not_comparable_reason: '规则变过', rules_changed: ['几块实体的件不算整件留得住'] }} left={A} right={buildModel(b)} issueId={null} />);
    expect([...container.querySelectorAll('li')].map((x) => x.textContent)).toEqual(['几块实体的件不算整件留得住']);
    rerender(<Compare compare={no} left={A} right={B} issueId={null} />);
    expect(container.textContent).toContain('没有一条检查对得上');
    rerender(<Compare compare={{ ...no, not_comparable_reason: '以后才有的原因' }} left={A} right={B} issueId={null} />);
    expect(container.textContent).toContain('引擎说：以后才有的原因');
  });
});

describe('两版步骤分法不一样', () => {
  const NAME: Record<string, string> = { prep: '先放左内连杆', link: '压销' };
  /** 编号不是数字，页面按先后数。drop：新版没有 prep 这一步，也没有它的条目 */
  const plan = (ids: string[], drop = false) => {
    const b: any = structuredClone(sampleBundle('原样'));
    b.report.plan = { known: true, steps: ids.map((id) => ({ id, name: NAME[id] ?? '别的', actions: id === 'prep' ? ['14a'] : id === 'link' ? ['14b', '14c'] : [], conclusion: NAME[id] ? '这步的结论' : '未查', reason: null })) };
    if (drop) {
      b.report.items = b.report.items.filter((i: any) => i.step !== '14a');
      b.assembly.steps = b.assembly.steps.filter((i: any) => i.id !== '14a');
    }
    for (const i of b.report.items) i.plan_step = i.step === '14a' ? 'prep' : 'link';
    return buildModel(b);
  };
  it('同一步在两版里号不同：按新版的号排', () => {
    const [l, r] = [plan(['prep', 'link']), plan(['base', 'prep', 'link'])];
    const c = readCompare(stubCompare(l, r), l, r)!;
    expect(new Set(c.pairs.map((p) => p.step))).toEqual(new Set([2, 3]));
    expect(c.notes).toEqual(['两版的步骤分法不一样，下面按新版的步骤排。']);
    expect(compareCoverage(l, r)).toMatch(/，其余 1 步没查$/);
  });
  it('查过的步骤一多，说没查的是哪几步', () => {
    const many = (skip: number[]) => {
      const b: any = structuredClone(sampleBundle('原样'));
      const ids = Array.from({ length: 12 }, (_, i) => String(i + 1));
      b.report.plan = { known: true, steps: ids.map((id) => ({ id, name: `第 ${id} 件事`, actions: [], conclusion: '', reason: null })) };
      b.report.items = ids.filter((id) => !skip.includes(Number(id))).map((id) => ({ ...b.report.items[0], id: `${id}.path`, step: id, plan_step: id }));
      b.assembly.steps = [];
      return buildModel(b);
    };
    expect(compareCoverage(many([4, 9]), many([4, 9]))).toBe('两版第 4、9 步没查');
    expect(compareCoverage(many([4]), many([]))).toBe('原样第 4 步没查，原样每一步都查了');
  });
  it('同一个号不是同一步：不说「两版都只查了第 N 步」', () => {
    const said = compareCoverage(plan(['link', 'prep', 'tail']), plan(['prep', 'link', 'tail']));
    expect(said).toMatch(/，其余 1 步没查$/);
    expect(said).not.toContain('两版都');
  });
  it('动作只有一条「写法还不会查」：不算两版都查全', () => {
    const some = () => {
      const b: any = structuredClone(plan(['prep', 'link']).bundle);
      const why = '用到了本版还不会查的写法：in';
      const was = b.report.items.find((i: any) => i.step === '14b');
      b.report.items = [...b.report.items.filter((i: any) => i.step !== '14b'), { ...was, id: '14b.not_yet', title: '这一步的写法', status: 'unchecked', category: null, summary: `未查：${why}`, reason: why, where: null, details: {}, anchors: [], suggestions: [], unknowns: [] }];
      return buildModel(b);
    };
    expect(compareCoverage(some(), some())).toMatch(/第 2 步的动作 1 没查/);
  });
  it('一步都没查的那版，直说一步都没查', () => {
    const none = (ids: string[]) => {
      const b: any = structuredClone(plan(ids).bundle);
      for (const i of b.report.items) Object.assign(i, { status: 'unchecked', category: null, reason: '缺文件' });
      return buildModel(b);
    };
    expect(compareCoverage(none(['prep', 'link']), none(['prep', 'link']))).toBe('两版一步都没查');
    expect(compareCoverage(none(['prep', 'link']), plan(['link', 'prep']))).toMatch(/一步都没查，.*查了第 1、2 步$/);
  });
  it('分法不一样，但两版每一步都查过：没有未查要提醒', () => {
    expect(compareCoverage(plan(['link', 'prep']), plan(['prep', 'link']))).toBe('');
  });
  it('动作没查的号碰巧一样、其实不是同一步：两版各说各的', () => {
    const gap = (ids: string[]) => {
      const b: any = structuredClone(plan(ids).bundle);
      b.report.items = b.report.items.filter((i: any) => i.step !== '14b');
      return buildModel(b);
    };
    expect(compareCoverage(gap(['prep', 'link', 'x']), gap(['prep', 'link', 'y'])).match(/第 2 步的动作 1 没查/g)).toHaveLength(2);
  });
  it('新版说明里没有、只在确认过的要求里留着的步骤：按原来的号说', () => {
    const l = plan(['base', 'prep', 'link']);
    const b: any = structuredClone(plan(['base', 'link'], true).bundle);
    b.report.plan.steps.push({ id: 'prep', name: '', actions: [], conclusion: '未查', reason: '基准里有，这次的说明里没有' });
    b.report.baseline = { status: 'changed', changes: [] };
    b.report.requirements.entries.plan = ['base', 'link'];
    const r = buildModel(b);
    const base = stubCompare(l, r);
    const c = readCompare({ ...base, coverage_change: { ...base.coverage_change, dropped_steps: ['prep'] } }, l, r)!;
    expect(why(c)).toContain('原来的第 2 步（先放左内连杆）原来查了，这次没查');
  });
  it('旧版才有的步骤：单独列，不混进新版同号的那一步', () => {
    const [l, r] = [plan(['base', 'prep', 'link']), plan(['base', 'link', 'tail'], true)];
    const base = stubCompare(l, r);
    const raw = { ...base, coverage_change: { ...base.coverage_change, dropped_steps: ['prep'] } };
    const c = readCompare(raw, l, r)!;
    expect(pair(c, '14a.final_clear').step).toBe(-2);
    expect(pair(c, '14c.pin').step).toBe(2);
    expect(why(c)).toContain('原来的第 2 步（先放左内连杆）原来查了，这次没查');
    const { container } = render(<Compare compare={raw} left={l} right={r} issueId="14a.final_clear" />);
    expect(container.querySelector('.step-head h2')!.textContent).toBe('原来的第 2 步　先放左内连杆');
    expect([...container.querySelectorAll('.pair')].map((p) => p.getAttribute('data-pair')).sort()).toEqual(l.issues.filter((i) => i.id.startsWith('14a.')).map((i) => i.id).sort());
  });
});

describe('按编号打开', () => {
  const [X, Y] = ['r-8b5564ae09d1f80c', 'r-0f9e57ba3fcf8205'];
  it('编号、整条链接、对比链接都认，别的不认', () => {
    expect(idFrom(` ${X} `)).toBe(`/r/${X}`);
    expect(idFrom(X.slice(2).toUpperCase())).toBe(`/r/${X}`);
    expect(idFrom(`https://x.com/r/${X}#14c.path`)).toBe(`/r/${X}`);
    expect(idFrom(`https://x.com/r/${X}..${Y}`)).toBe(`/r/${X}..${Y}`);
    for (const bad of ['', '你好', 'a/b', '../../etc', 'https://x.com/', 'de8b8d139e55', `${X}0`]) expect(idFrom(bad)).toBeNull();
  });
  it('只写前 8 位以上：只在知道的里找，正好一份才打开', () => {
    expect(idFrom('8b5564ae', [X, Y, X])).toBe(`/r/${X}`);
    expect(idFrom('r-8b5564ae0', [X, Y])).toBe(`/r/${X}`);
    expect(idFrom('8b5564a', [X, Y])).toBeNull();
    expect(idFrom('8b5564ae', [Y])).toBeNull();
    expect(idFrom('8b5564ae', [X, 'r-8b5564ae00000000'])).toBeNull();
  });
});
