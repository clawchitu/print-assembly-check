// @vitest-environment jsdom
// 一步外面先说的几行：只有能不能装、为什么、怎么办、还有几项没查；有没查的，绝不写「能装」。
import fs from 'node:fs';
import path from 'node:path';
import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';
import { countNow, lacks, outcomeOf, stateText } from '../src/assemble/outcome';
import { first, gistOf, othersText } from '../src/model/gist';
import { buildModel, issuesOf } from '../src/model/model';
import { topLine } from '../src/model/verdict';
import { GistCard } from '../src/ui/GistCard';
import { Verdict } from '../src/ui/Verdict';
import { arm, item } from './arm';
import { DESIGN, design } from './fixtures';

afterEach(cleanup);
const kept = JSON.parse(fs.readFileSync(path.join(import.meta.dirname, '../public/parts/walle_step14.checks.json'), 'utf8')).all.filter((x: any) => x.got).map((x: any) => x.got);

describe('一句话', () => {
  it('去掉括号，到第一个句号、分号为止；超了在逗号上断，写明没说完', () => {
    expect(first('手掌（左边（靠外））挡住；别的')).toBe('手掌挡住…');
    expect(first('手掌挡住。')).toBe('手掌挡住');
    expect(first('手掌的孔 Ø2.00（先后第 1 个）和 手掌的孔 Ø2.00（先后第 2 个）')).toContain('第 2 个');
    expect(first('没有括号，也不长')).toBe('没有括号，也不长');
    expect(first(`${'一'.repeat(25)}，${'二'.repeat(25)}`)).toBe(`${'一'.repeat(25)}…`);
    expect(first('三'.repeat(50))).toBe(`${'三'.repeat(40)}…`);
  });
});

describe('有没查的，不说能装', () => {
  it.each(DESIGN)('%s', (name) => {
    const m = design(name);
    const g = gistOf(m, 14);
    expect(g.open).toMatch(/还有 \d+ 项没查/);
    expect(g.word).not.toContain('能装');
    const { container } = render(<><Verdict model={m} step={14} /><GistCard {...g} opened={false} onOpen={() => {}} /></>);
    expect(container.textContent).not.toMatch(/能装/);
    expect(container.querySelector('[data-mark="pass"]')).toBeNull();
  });
  it('事先查好的每一份都是：几行话，最重的在前，没查的带数', () => {
    expect(kept.length).toBeGreaterThan(30);
    for (const got of kept) {
      const o = outcomeOf(got);
      const n = Number(got.step);
      const all = issuesOf(o.model!, n);
      const un = all.filter((i) => i.status === 'unchecked').length;
      const g = gistOf(o.model!, n, lacks(got));
      expect(un > 0 || o.mark === 'unchecked').toBe(o.open);
      if (un) expect(g.open).toContain(`${un} 项`);
      if (o.open) expect(`${g.word}${stateText([{ ...o, mark: o.mark }])}`).not.toContain('能装');
      expect(g.lead[0]?.status ?? 'fail').toBe('fail');
      expect([...g.why].length).toBeLessThanOrEqual(41);
      expect([...(g.how?.text ?? '')].length).toBeLessThanOrEqual(61);
      // 不合的一条都不漏：最重的那条之外，数得出还有几处
      const bad = all.filter((i) => i.status === 'fail').length;
      expect(Number(/另外还有 (\d+) 处/.exec(g.more)?.[1] ?? 0) + g.lead.length).toBe(bad);
    }
  });
  it('只有空隙小、别的都查过，才说「能装，空隙小」；还有没查的只说空隙小', () => {
    const small = item('1b.passage', '1b', '1', 'fail', { category: 'low_margin' });
    const all = (more: any[]) => buildModel(arm([small, item('1a.path', '1a', '1', 'pass'), ...more]));
    const done = all([]);
    // 这一步的动作都有结果才算
    const full = gistOf(done, 1);
    expect(full.word).toBe(full.open ? '空隙小' : '能装，空隙小');
    expect(gistOf(all([item('1b.held', '1b', '1', 'unchecked', { reason: '要等整套装完才能判' })]), 1)).toMatchObject({ word: '空隙小', open: expect.stringContaining('固不固定得住') });
    // 查过的都好，可还有要人答的
    const asked = gistOf(done, 1, true);
    expect(asked.word).toBe('空隙小');
    expect(asked.open).not.toBe('');
  });
  it('一共几步没写的，这一步全好也要说别的没查', () => {
    const b: any = arm([item('5a.path', '5a', '5', 'pass')]);
    b.report.plan = { known: false, steps: [{ id: '5', name: '盖盖子', actions: ['5a'], conclusion: '这一步检查全部通过' }] };
    b.assembly.steps = b.assembly.steps.filter((s: any) => ['0', '5a'].includes(s.id));
    expect(render(<Verdict model={buildModel(b)} step={5} />).container.textContent).toContain('一共几步没写');
  });
  it('顶上抄引擎的，也用页面的叫法', () => {
    const b: any = arm([item('1b.held', '1b', '1', 'fail', { category: 'loose' })]);
    b.report.plan.steps.find((s: any) => s.id === '1').conclusion = '装上后留不住，余量小；这几项还没查';
    expect(topLine(buildModel(b), 1)).toBe('装上后固定不住，空隙小');
  });
});

describe('顶上那一句', () => {
  const now = (mark: any, text: string, open: boolean) => ({ mark, text, open, guessed: 0, waived: [] });
  const [ok, small, half, none, hard, busy] = [now('pass', '能装', false), now('low_margin', '空隙小', true), now('unchecked', '没查完', true), now('unchecked', '没查', true), now('hard', '难装', true), now('busy', '正在查', true)];
  it.each([
    [[ok, ok], '拼了 2 步，都能装'],
    [[ok, { ...small, open: false }], '拼了 2 步，都能装，1 步空隙小'],
    [[small], '拼了 1 步：空隙小'],
    [[ok, half], '拼了 2 步，查过的没问题，1 步没查完'],
    [[half, none], '拼了 2 步，查过的没问题，1 步没查完，1 步没查'],
    [[none, none], '拼了 2 步，都没查'],
    [[small, half, hard], '拼了 3 步：第 3 步难装'],
    [[ok, busy], '拼了 2 步，正在查第 2 步'],
  ])('%#', (all, text) => expect(stateText(all as any)).toBe(text));
  it('数得清，点得到头一个', () => expect(countNow([half, small, half] as any).map((c) => [c.now.text, c.n, c.at])).toEqual([['空隙小', 1, 2], ['没查完', 2, 1]]));
});

it('细节收着时不画出来；别的步骤一句话带过', () => {
  const m = design('original');
  const r = render(<GistCard {...gistOf(m, 14)} opened={false} onOpen={() => {}}>细节</GistCard>);
  expect(r.container.textContent).not.toContain('细节收');
  expect(screen.getByRole('button', { name: '点开看细节' }).getAttribute('aria-expanded')).toBe('false');
  expect(othersText(m, 14)).toBe('其余 27 步都没查');
});
