// 分开装的几摊、每一条说的是哪几个件、切面让到哪：整条手臂那样的报告，3D 里画什么、指哪里。
import { cleanup, render } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';
import samples from '../public/reports/samples.json';
import { cutOut } from '../src/model/cut';
import { evidenceOf } from '../src/model/detail';
import { lotBase, lotsOf } from '../src/model/lots';
import { buildModel } from '../src/model/model';
import { buildScene, partsOf } from '../src/model/scene';
import { ActionCaveat } from '../src/ui/ActionNote';
import { arm, item } from './arm';
import { sample } from './fixtures';

afterEach(cleanup);

const names = (s: { parts: { name: string }[] }) => s.parts.map((p) => p.name);
const part = (s: ReturnType<typeof buildScene>, name: string) => s.parts.find((p) => p.name === name)!;

describe('分开装的几摊', () => {
  it('各摊各记各的，并进来以后才在一起；叫法用最先放好的件', () => {
    const { at, end } = lotsOf(arm().assembly);
    expect(at.get('1b')).toEqual({ there: ['palm'], brings: ['screw', 'washer'] });
    expect(at.get('2a')).toEqual({ there: ['arm', 'board'], brings: ['palm', 'screw', 'washer'] });
    expect([...end].sort()).toEqual(['arm', 'board', 'lid', 'palm', 'screw', 'washer']);
    expect(lotBase(arm().assembly, 'hand')).toBe('palm');
  });
  it('在手掌那一摊上做的时候不画手臂；垫片跟着螺丝一起进来', () => {
    const s = buildScene(buildModel(arm()), 1, 2, null);
    expect(names(s)).toEqual(['palm', 'screw', 'washer']);
    expect(part(s, 'washer')).toMatchObject({ isNew: true, from: [0, 0, 20] });
  });
  it('并进来的整摊沿说明写的方向进来；装不上时停在半路，只有引擎点名的件标红', () => {
    const m = buildModel(arm([item('2a.path', '2a', '2', 'fail', { category: 'cannot_assemble', where: { parts: ['arm'] }, details: { first_contact: { part: 'arm', of: 'palm', remaining_mm: 7 } } })]));
    const s = buildScene(m, 2, 1, null);
    for (const p of ['palm', 'screw', 'washer']) expect(part(s, p)).toMatchObject({ isNew: true, from: [0, 40, 0], offset: [0, 7, 0] });
    expect(['palm', 'screw', 'arm', 'board'].map((p) => part(s, p).role)).toEqual(['fail', 'new', 'blocker', 'plain']);
  });
  it('引擎说「hand 这一摊」，页面说「手掌这一摊」；不是一摊的名字不动', () => {
    const m = buildModel(arm([item('2a.path', '2a', '2', 'fail', { summary: 'hand 这一摊 被手臂挡住；main 这一摊 不动' })]));
    expect(m.issues[0].summary).toBe('手掌这一摊被手臂挡住；手臂这一摊不动');
  });
});

describe('一条说的是哪里', () => {
  it('齿轮和估的尺寸：整套装完的样子，说的是那几个件，不是挂名的动作', () => {
    const m = buildModel(arm([item('gear.g.mesh', '1b', '1', 'unchecked', { subject: { part: 'screw' } }), item('stackup.a.b', '1b', '1', 'unchecked', { subject: { part: 'screw' } })]));
    expect(m.issues.map((i) => i.check)).toEqual(['mesh', 'stackup']);
    for (const i of m.issues) {
      const s = buildScene(m, 1, 2, i);
      expect(s.parts).toHaveLength(6);
      expect(s.parts.filter((p) => p.about).map((p) => p.name).sort()).toEqual(['arm', 'palm']);
      expect(s.parts.every((p) => p.role === 'plain' && !p.isNew)).toBe(true);
    }
  });
  it('先擦到不准的模型、后面才真挡住的：停在真挡住的地方，标红引擎点名的那个件，牌子跟着停下的件', () => {
    const m = buildModel(arm([
      item('2a.path', '2a', '2', 'fail', { category: 'cannot_assemble', where: { parts: ['arm'] }, details: { first_contact: { part: 'board', of: 'screw', remaining_mm: 9 }, blocked_by: { part: 'arm', of: 'palm', remaining_mm: 7 }, final_position_clear: true } }),
      item('2a.passage', '2a', '2', 'unchecked', { subject: { part: 'palm' } }),
    ]));
    const s = buildScene(m, 2, 1, m.issues[0]);
    expect(s.parts.filter((p) => p.role === 'fail').map((p) => p.name)).toEqual(['palm']);
    expect(part(s, 'palm').offset).toEqual([0, 7, 0]);
    expect(evidenceOf(m, m.issues[0])!.rows.map((r) => r.map((c) => c.text))).toEqual([['螺丝 碰到 转接板', '9.00 mm', '模型不准，不算'], ['手掌 碰到 手臂', '7.00 mm', '挡住了']]);
    expect(buildScene(m, 2, 1, m.issues[1]).labels[0].at).toEqual([25, 12, 5]);
  });
  it('先后是两个件碰到同一个件：两行写出是谁碰的，不会看着自相矛盾', () => {
    const rows = (of: string) => {
      const m = buildModel(arm([item('2a.path', '2a', '2', 'fail', { category: 'cannot_assemble', details: { first_contact: { part: 'arm', of: 'screw', remaining_mm: 9 }, blocked_by: { part: 'arm', of, remaining_mm: 7 } } })]));
      return evidenceOf(m, m.issues[0])!.rows.map((r) => r[0].text);
    };
    expect(rows('palm')).toEqual(['螺丝 碰到 手臂', '手掌 碰到 手臂']);
    expect(rows('screw')).toEqual(['手臂', '手臂']);
  });
  it('看到位后碰不碰时，画的是到位的样子，不停在半路', () => {
    const m = buildModel(arm([
      item('5a.path', '5a', '5', 'fail', { category: 'cannot_assemble', details: { first_contact: { part: 'arm', remaining_mm: 4 } } }),
      item('5a.final_clear', '5a', '5', 'fail', { category: 'cannot_assemble', where: { parts: ['arm'] } }),
    ]));
    expect(m.issues.map((i) => part(buildScene(m, 5, 1, i), 'lid').offset[2])).toEqual([4, 0]);
  });
  it('切面让到标的地方露出来；不让到件外面', () => {
    const at = (y: number, ...boxes: [[number, number, number], [number, number, number]][]) => cutOut({ point: [0, 0, 0], dir: [0, 0, -1] }, [[0, y, 0]], boxes);
    const deep = (y: number): [[number, number, number], [number, number, number]] => [[-5, -y, 0], [5, y, 9]];
    // 切面朝 -Y：标在 -Y 那边的才要让
    expect([at(-3, deep(8)), at(3, deep(8)), at(-8, deep(8)), at(-20, deep(30))]).toEqual([3, 0, 7.5, 20]);
    const m = buildModel(arm([item('1b.x', '1b', '1', 'fail', { subject: { part: 'screw' }, anchors: [{ at: [45, 2, 5], text: '这里' }] })]));
    expect(buildScene(m, 1, 2, m.issues[0]).out).toBeCloseTo(3);
    expect(buildScene(m, 1, 2, null).out).toBe(0);
  });
  it('没查的：描出说的件，牌子写明引擎没给位置，不标成不通过', () => {
    const m = buildModel(arm([item('1b.entry', '1b', '1', 'unchecked', { subject: { part: 'screw', holes: ['palm.h'] }, details: { layers: [{ hole: 'palm.h', status: 'fail' }] } })]));
    const s = buildScene(m, 1, 2, m.issues[0]);
    // 螺丝指头上：插入方向的反面那头
    expect(s.labels).toEqual([{ at: [45, 5, 10], lines: ['螺丝', '没查，引擎没给位置'], tone: 'ink' }]);
    expect(s.parts.filter((p) => p.about).map((p) => p.name)).toEqual(['palm', 'screw']);
    expect(s.frame.sort()).toEqual(['palm', 'screw']);
  });
  it('插头指着插口', () => {
    const m = buildModel(arm([item('3a.plug', '3a', '3', 'unchecked')]));
    expect(buildScene(m, 3, 1, m.issues[0]).labels[0]).toMatchObject({ at: [40, 0, 5], lines: ['插口', '没查，引擎没给位置'] });
  });
  it('只是顺带提到的件不算', () => {
    const m = buildModel(arm([item('1b.tool', '1b', '1', 'unchecked', { subject: { part: 'screw' }, details: { rough_models: [{ part: 'board', verdict: 'clear' }, { part: 'arm', verdict: 'unsure' }], installed_later: ['lid'] } })]));
    expect(partsOf(m, m.issues[0])).toEqual(['screw', 'arm']);
  });
});

it('只按画的样子查的地方写明画的是多少、可能是多少，和还没核对的尺寸', () => {
  const { container } = render(<ActionCaveat model={buildModel(arm([item('1b.pin', '1b', '1', 'unchecked')]))} step={1} action={2} />);
  expect(container.textContent).toBe('这个动作只按画的样子查，有 3 处还没定准舵盘高出多少：画的是 4.8 mm，实际可能是 4.3～5.2 mm。垫片：厚度还没和模型核对。螺丝：头的直径还没和模型核对。');
});

describe.each(samples.map((s) => [s.name] as const))('样例「%s」', (name) => {
  const m = sample(name);
  const own = [...Object.keys(m.bundle.assembly.parts), ...(m.bundle.assembly.holes ?? []).map((h) => String(h.id)), ...m.actions.map((a) => a.raw.id)];
  it('每一条点开，3D 里都指得到地方，涉及的件都画着；话里不露内部编号', () => {
    for (const i of m.issues) {
      const s = buildScene(m, i.step, i.action || 1, i);
      // 「摆好姿势」「托住」这种动作说的是整摊，没有哪个件可指，镜头看全部
      expect(s.labels.length > 0, i.id).toBe(partsOf(m, i).length > 0);
      expect(s.parts.length, i.id).toBeGreaterThan(0);
      for (const l of s.labels) expect([...l.at, ...(l.to ?? [])].every(Number.isFinite), i.id).toBe(true);
      const said = [i.title, i.summary, i.reason, ...i.unknowns, ...(i.suggestions ?? []).map((x) => x.text), ...s.labels.flatMap((l) => l.lines)].join('\n');
      for (const w of said.match(/(?<![\w.#-])[A-Za-z_][\w.#-]*\w/g) ?? []) expect(own, `${i.id}：${said}`).not.toContain(w);
      expect(said, i.id).not.toMatch(/undefined|NaN|[a-z]_[a-z]/);
    }
  });
});
