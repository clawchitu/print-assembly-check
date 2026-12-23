// @vitest-environment jsdom
// 靠什么固定：放上去的件才问，说了才交；引擎不认的写法不收。
import fs from 'node:fs';
import path from 'node:path';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { useState } from 'react';
import { afterEach, expect, it } from 'vitest';
import { type Said, Sent, askFor } from '../src/assemble/ask';
import { Basis } from '../src/assemble/CheckCard';
import { type Table, say, setPose, tableOf } from '../src/assemble/table';
import { usable } from '../src/assemble/valid';
import { HELD, heldText } from '../src/model/secured';
import { WholeVerdict } from '../src/ui/Verdict';
import sample from '../public/parts/walle_step14.json';
import type { Features } from '../src/assemble/features';
import { HERE, moved } from '../src/assemble/pose';
import { buildModel } from '../src/model/model';
import { sampleBundle } from './fixtures';
import { NotDrawn } from '../src/assemble/Unseen';

const parts = sample.parts.map((p, i) => ({ id: `i${i + 1}`, name: p.name, kind: p.kind, sha256: p.features.sha256, features: p.features as unknown as Features }));
/** 盖子贴在一个件上，一步「放上去」 */
const table: Table = {
  ...setPose(tableOf(parts.map((p) => ({ id: p.id, features: p.features, pose: HERE }))), 'i8', moved(HERE, [0, 0, -0.2])),
  steps: [{ n: 1, id: 'i8', mates: [{ kind: 'flush', mine: 'p1', to: { instance: 'i1', feature: 'p9' }, flip: false }], open: [], far: false, picked: false, off: 0 }],
};
const nameOf = (id: string) => parts.find((p) => p.id === id)!.name;
const out = (t: Table, n = 1) => askFor(t, n, parts, new Sent()).table.steps[n];
afterEach(cleanup);

/** 真的点一遍：说的话记在台面上 */
let now = table;
function Card() {
  const n = 1;
  const [t, put] = useState(table);
  now = t;
  return <Basis got={null} out={out(t, n)} holes={[]} table={t} step={t.steps[n - 1]} nameOf={nameOf} onSay={(s: Said) => put(say(t, n, s))} onOpenStep={() => {}} />;
}
const pick = (from: string, to: RegExp) => {
  fireEvent.click(screen.getByRole('button', { name: from }));
  fireEvent.click(screen.getByRole('menuitemradio', { name: to }));
};

it('种类和引擎认的一个不差，推得动的也一样', () => {
  const py = fs.readFileSync(path.join(import.meta.dirname, '../../src/pac/fixing.py'), 'utf8');
  const kinds = [...py.matchAll(/^ {4}"(\w+)": Kind\((.*)\),$/gm)].map(([, k, rest]) => [k, !rest.includes('stops=True') && k !== 'other']);
  expect(kinds).toHaveLength(9);
  expect(Object.entries(HELD).map(([k, v]) => [k, !!v.moves])).toEqual(kinds);
});

it('没说就不交；选了算人说的；收得回', () => {
  render(<Card />);
  expect(out(now)).not.toHaveProperty('secured_by');
  pick('没说', /^胶/);
  expect(out(now)).toMatchObject({ secured_by: { kind: 'glue' }, from: { secured_by: 'person' } });
  expect(document.querySelector('.as-held')!.textContent).toContain('牢不牢引擎不查');
  pick('胶', /不说了/);
  expect(out(now)).not.toHaveProperty('secured_by');
  expect(out(now).from).not.toHaveProperty('secured_by');
});

it('选「别的」要写明靠什么，没写不交', () => {
  render(<Card />);
  pick('没说', /^别的/);
  expect(out(now)).not.toHaveProperty('secured_by');
  const box = screen.getByRole('textbox', { name: '靠什么固定' });
  fireEvent.change(box, { target: { value: '   ' } });
  fireEvent.submit(box);
  expect(out(now)).not.toHaveProperty('secured_by');
  fireEvent.change(box, { target: { value: ' 铆钉 ' } });
  fireEvent.submit(box);
  expect(out(now).secured_by).toEqual({ kind: 'other', note: '铆钉' });
  expect(screen.getByRole('button', { name: '铆钉' })).toBeTruthy();
});

it('存下来的，引擎不认的不收', () => {
  const of = (secured: unknown) => usable({ schema: 'pac.bench/1', count: 9, parts, pieces: table.pieces.map(({ id, pose }) => ({ id, pose: [...pose] })), steps: say(table, 1, { secured } as Said).steps, own: null });
  expect(of({ kind: 'glue', note: '502' })).toBe(true);
  expect(of({ kind: 'other', note: '铆钉' })).toBe(true);
  for (const bad of ['胶', { kind: 'nail' }, { kind: 'toString' }, { kind: 'other' }, { kind: 'other', note: ' ' }, { kind: 'glue', note: 5 }, { kind: 'glue', extra: 1 }, { kind: 'glue', note: 'x'.repeat(201) }]) expect(of(bad)).toBe(false);
});

it('念出来：旧的一句话、带备注的、不认识的', () => {
  expect(['卡扣一扣', null, { kind: 'glue' }, { kind: 'glue', note: '502' }, { kind: 'other', note: '铆钉' }, { kind: 'nail' }].map(heldText)).toEqual(['卡扣一扣', '没写', '胶', '胶（502）', '铆钉', 'nail']);
});

it('报告没有「没画进来的东西」这一栏，写明没人说过；说过就不写', () => {
  const text = (said?: object, why: string[] = []) => {
    cleanup();
    const b = sampleBundle('原样');
    b.report.verdict = { ...b.report.verdict, why_not_pass: why };
    return render(<WholeVerdict model={buildModel({ ...b, assembly: { ...b.assembly, ...(said && { not_drawn: said }) } as typeof b.assembly })} />).container.textContent;
  };
  expect(text()).toContain('没画进来的东西没人说过');
  expect(text({ by: 'person', items: [] })).not.toContain('没画进来的东西');
  // 说过，可是引擎说不算数的，照样写出来。引擎的原话在 src/pac/not_drawn.py
  const engine = fs.readFileSync(path.join(import.meta.dirname, '../../src/pac/not_drawn.py'), 'utf8');
  const [before, ai] = ['SAID_BEFORE', 'NOT_CONFIRMED'].map((k) => new RegExp(`^${k} = "(.*)"$`, 'm').exec(engine)![1]);
  expect(text({ by: 'person', items: [] }, ['有 1 条未查', `${before}，后来件变了（换了手掌），要再看一遍、重新说`])).toContain('说过以后件变了，要重新说');
  expect(text({ by: 'ai', items: [] }, [ai])).toContain('AI 填了「没有」，没人看过');
  expect(text({ by: 'person', items: [] }, ['读不到 手掌的文件，不知道换没换过，「有没有没画进来的东西」先不能算数；把文件找回来再查'])).toContain('有零件文件读不到');
});

it('旧格式的包写不了「没画进来的东西」：照检查程序的话说怎么转，不给按钮', () => {
  const why = '这份装配包是旧格式，先转成新格式';
  render(<NotDrawn about={{ key: 'k', steps: 1, actions: 1, parts: {}, not_drawn: null, not_drawn_why: why, job: null, result: null }} pack={{ key: 'k', name: '小臂' }} cables={[]} onSaid={() => {}} />);
  expect(screen.getByText(why)).toBeTruthy();
  expect(screen.queryByRole('button')).toBeNull();
});
