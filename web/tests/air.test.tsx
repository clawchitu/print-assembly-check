// 面对着面留多少空：贴死了撞的，试出来留一点就不撞，按那样摆，写明是猜的。引擎是假的：离得够远就说不重叠。
import { act, cleanup, fireEvent, render, renderHook } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import sample from '../public/parts/walle_step14.json';
import { airOf, airSteps, blocked, withAir } from '../src/assemble/air';
import { HERE } from '../src/assemble/pose';
import { takeKey } from '../src/assemble/service';
import { StepCard } from '../src/assemble/StepCard';
import { type Table, pieceOf, record, snap, snapMore, tableOf } from '../src/assemble/table';
import { useChecks } from '../src/assemble/useChecks';

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const parts = sample.parts.map((p, i) => ({ id: `i${i + 1}`, name: p.name, kind: p.kind, features: p.features as any }));
const [PALM, LINK, OTHER] = ['手掌 v3', '左内连杆', '右内连杆'].map((n) => parts.find((p) => p.name === n)?.id ?? 'i5');
const flush = (id: string, to: string, feature: string) => ({ kind: 'flush' as const, mine: parts.find((p) => p.id === id)!.features.features.find((x: any) => x.kind === 'plane').id, to: { instance: to, feature }, flip: false });
const step = (n: number, id: string, mates: any[]) => ({ n, id, mates, open: [], far: false, picked: false, off: 0 });
const t0 = tableOf(parts.map((p) => ({ id: p.id, features: p.features, pose: HERE })));
const one: Table = { ...t0, steps: [step(1, LINK, [flush(LINK, PALM, 'p9')])] };
const two: Table = { ...one, steps: [...one.steps, step(2, OTHER, [flush(OTHER, PALM, 'p9')])] };
const z = (t: Table, id: string) => pieceOf(t, id).pose[11];

it('退开顺着面的朝向走；再改是从贴死算起，不越退越远；最多 5 mm，不往里压', () => {
  // 手掌的 p9 朝 +Z
  expect(airOf(one, one.steps[0])).toMatchObject({ at: { instance: PALM, feature: 'p9' }, out: [0, 0, 1] });
  const a = withAir(one, 1, { mm: 0.3, by: 'guess', for: 1 })!;
  expect(z(a, LINK)).toBeCloseTo(0.3, 9);
  expect(z(withAir(a, 1, { mm: 0.1, by: 'person' })!, LINK)).toBeCloseTo(0.1, 9);
  expect(z(withAir(a, 1, { mm: -1, by: 'person' })!, LINK)).toBeCloseTo(0, 9);
  expect(z(withAir(a, 1, { mm: 99, by: 'person' })!, LINK)).toBeCloseTo(5, 9);
});
it('退开会把别处弄歪的不退；人定过的不替他改', () => {
  // 横着的孔：顺着面退，轴线就错开了
  const cross = parts.flatMap((p) => p.features.features.map((f: any) => ({ p, f }))).find(({ f }) => f.kind === 'hole' && Math.abs(f.axis.dir[2]) < 0.1);
  if (cross) expect(airOf({ ...one, steps: [step(1, LINK, [flush(LINK, PALM, 'p9'), { kind: 'coaxial', mine: 'h1', to: { instance: cross.p.id, feature: cross.f.id }, flip: false }])] }, one.steps[0])).toBeNull();
  expect(airSteps(two, 2, [LINK]).map((s) => s.n)).toEqual([1, 2]);
  expect(airSteps(withAir(two, 1, { mm: 0, by: 'person' })!, 2, [LINK]).map((s) => s.n)).toEqual([2]);
});

const more = () => fireEvent.click(document.querySelector('.gist-toggle')!);
it('留过空以后又有件贴上来：还是原来那个面的空，不换到另一个面上', () => {
  const [SERVO, L, TOP] = ['夹爪舵机 SC09', '左内连杆', '右内连杆 v2'].map((n) => parts.find((p) => p.name === n)!.id);
  const on = (mine: string, instance: string, feature: string) => ({ kind: 'flush' as const, mine, to: { instance, feature }, flip: false });
  let t = record(snap(t0, SERVO, on('p4', PALM, 'p9'), false, false));
  // 连杆底面贴手掌，侧面再贴舵机
  const down = snap(t, L, on('p1', PALM, 'p9'), false, false);
  const sides = pieceOf(t, L).features.features.filter((f: any) => f.kind === 'plane' && Math.abs(f.normal[2]) < 1e-6);
  t = record(sides.reduce<Table | null>((got, f) => got ?? snapMore(down, f.id, { instance: SERVO, feature: 'p3' }), null)!);
  t = withAir(t, 2, { mm: 0.2, by: 'guess', for: 2 })!;
  t = record(snap(t, TOP, on('p1', L, 'p2'), false, false));
  expect(airOf(t, t.steps[1])).toBeNull();
  expect(withAir(t, 2, { mm: 0, by: 'person' })).toBeNull();
  const { container } = render(<StepCard table={t} step={t.steps[1]} nameOf={(x) => x} link="on" state={null} out={null} margin={null} issue={null} onAgain={() => {}} onSay={() => {}} onOpenStep={() => {}} onIssue={() => {}} onAsk={() => {}} />);
  more();
  expect(container.textContent).toContain(`和 ${PALM} 之间留空 0.20 mm。上面又贴了别的件，现在改不了`);
  expect(container.textContent).not.toContain('直接填');
  expect(container.querySelector('.as-air')).toBeNull();
});

const until = (ok: () => void) => vi.waitFor(async () => { await act(() => new Promise<void>((x) => setTimeout(x, 20))); ok(); }, { timeout: 5000 });
it('扶着件压的步拆成 3a、3b，也认得是第 3 步', () => {
  const got = (status: string) => ({ step: '3', report: { items: [{ id: '3b.path', step: '3b', plan_step: '3', status }] } }) as any;
  expect([blocked(got('fail')), blocked(got('pass'))]).toEqual([true, false]);
});

/** clear：这张台面到位后撞不撞 */
function engine(clear: (at: (id: string) => number, step: string) => boolean, broken: (n: string, at: (id: string) => number) => boolean = () => false, slow = 0) {
  const jobs = new Map<string, any>();
  vi.stubGlobal('fetch', async (url: string, init: any = {}) => {
    const reply = (x: unknown, status = 200) => new Response(JSON.stringify(x), { status });
    if (init.body) {
      const { table, step: n } = JSON.parse(init.body);
      if (url === '/api/tables') return reply({ steps: { [n ?? table.steps.at(-1).id]: { missing: [], holes: [] } } });
      const at = (id: string) => table.instances.find((x: any) => x.id === id).pose[11];
      if (broken(n, at) && jobs.size) return reply({ error: '坏了' }, 400);
      if (slow) await new Promise((x) => setTimeout(x, slow));
      const ok = clear(at, n);
      const id = `j${jobs.size}`;
      const items = [{ id: `${n}.final_clear`, step: n, status: ok ? 'pass' : 'fail', category: ok ? null : 'cannot_assemble', summary: '', title: '', details: ok ? {} : { overlaps: [{ part: n === '1' ? PALM : LINK }] } }];
      jobs.set(id, { schema: 'pac.check/1', key: id, step: n, report: { items }, missing: [], holes: [], guessed: ['steps.0.installed'] });
      return reply({ id, key: id, status: 'done' }, 202);
    }
    return reply(jobs.get(url.split('/').at(-1)!));
  });
  history.replaceState(null, '', '/assemble#key=k');
  takeKey();
  return jobs;
}
function bench(t: Table) {
  const all: any[] = [];
  const free = { on: true };
  const r = renderHook(({ t }) => useChecks(t, parts, t.steps.length, (f, n) => (free.on ? !!all.push({ f, n }) : false)), { initialProps: { t } });
  const settle = async (n: number) => vi.waitFor(async () => { await act(() => new Promise<void>((x) => setTimeout(x, 60))); expect(r.result.current.of(n)?.at).toMatch(/done|failed/); }, { timeout: 5000 });
  return { all, free, r, settle };
}

it('前面那步贴死了才撞的：退前面那步，取头一个不撞的；试的时候不先说装不上', async () => {
  engine((at, n) => n === '1' || at(LINK) > 0.15);
  const { all, r, settle } = bench(two);
  const seen: string[] = [];
  await vi.waitFor(async () => { await act(() => new Promise<void>((x) => setTimeout(x, 20))); seen.push(r.result.current.of(2)!.at); expect(all).toHaveLength(1); }, { timeout: 5000 });
  expect(seen.slice(0, -1)).not.toContain('done');
  expect(all[0]).toMatchObject({ f: { step: 1, mm: 0.2 }, n: 2 });
  // 换上以后：不撞了，结论旁边算上这一处猜的
  const next = withAir(two, 1, { mm: 0.2, by: 'guess', for: 2 })!;
  r.rerender({ t: next });
  await settle(2);
  expect((r.result.current.of(2) as any).got).toMatchObject({ report: { items: [{ status: 'pass' }] }, guessed: ['steps.0.installed', 'steps.1.air'] });
  // 撤销回来：照实说撞，也说留多少就不撞；不再替他改
  r.rerender({ t: two });
  await settle(2);
  expect((r.result.current.of(2) as any).got.report.items[0].status).toBe('fail');
  expect(r.result.current.airOf(2)).toMatchObject({ step: 1, mm: 0.2 });
  await act(() => new Promise<void>((x) => setTimeout(x, 300)));
  expect(all).toHaveLength(1);
}, 15000);
it('退开前面那步，会让中间本来放得进去的一步放不进：这种不要', async () => {
  // 真的引擎一步要几秒：开始试的时候，前面的步还没查完
  for (const slow of [0, 80]) {
  // 第 2 步要第 1 步贴死，第 3 步要它退开
  engine((at, n) => (n === '3' ? at(LINK) > 0.15 : n === '2' ? at(LINK) < 0.05 : true), () => false, slow);
  const three: Table = { ...two, steps: [...two.steps, step(3, 'i9', [flush('i9', PALM, 'p9')])] };
  const { all, r } = bench(three);
  await until(() => expect(r.result.current.airOf(3)).toBe('none'));
  expect(all).toEqual([]);
  cleanup();
  }
}, 15000);
it('后面有一步引擎总是退回：不拖累整次试', async () => {
  engine((at, n) => n !== '3' || at(LINK) > 0.15, (n) => n === '2');
  const three: Table = { ...two, steps: [...two.steps, step(3, 'i9', [flush('i9', PALM, 'p9')])] };
  const { all } = bench(three);
  await until(() => expect(all).toMatchObject([{ f: { step: 1, mm: 0.2 }, n: 3 }]));
}, 15000);
it('退开以前查得成、一退开就被退回的步：这种也不要', async () => {
  engine((at, n) => n !== '3' || at(LINK) > 0.15, (n, at) => n === '2' && at(LINK) > 0.05);
  const three: Table = { ...two, steps: [...two.steps, step(3, 'i9', [flush('i9', PALM, 'p9')])] };
  const { all, r } = bench(three);
  await until(() => expect(r.result.current.airOf(3)).toBe('none'));
  expect(all).toEqual([]);
}, 15000);
it('怎么留都撞的，照旧说装不上，写明试过；没试成的不说试过', async () => {
  const jobs = engine((_, n) => n === '1');
  const a = bench(two);
  await a.settle(2);
  expect(a.r.result.current.airOf(2)).toBe('none');
  expect(a.all).toEqual([]);
  expect(jobs.size).toBeGreaterThan(5);
  cleanup();
  let bad = false;
  engine((_, n) => { if (n === '2') bad = true; return n === '1'; }, () => bad);
  const b = bench(two);
  await b.settle(2);
  // 没试成的写没试完，能再试
  expect(b.r.result.current.airOf(2)).toBe('stopped');
}, 15000);

it('试的时候说得出试到哪了；接着往后拼不打断它；手里拿着东西就等放下再换', async () => {
  const jobs = engine((at, n) => n !== '2' || at(LINK) > 0.35, () => false, 80);
  const { all, free, r } = bench(two);
  await until(() => expect((r.result.current.of(2) as any).trying).toMatchObject({ of: 10, mm: 0.1 }));
  free.on = false;
  // 又记了一步，又放进来一个件
  const more: Table = { ...two, steps: [...two.steps, step(3, 'i9', [flush('i9', OTHER, 'p1')])] };
  r.rerender({ t: more });
  await until(() => expect(r.result.current.airOf(2)).toMatchObject({ step: 1, mm: 0.4 }));
  // 试过的那几种没有从头再来
  const tries = [...jobs.values()].filter((j) => j.step === '2').length;
  expect(tries).toBeLessThanOrEqual(9);
  expect(all).toEqual([]);
  free.on = true;
  r.rerender({ t: { ...more } });
  await until(() => expect(all).toEqual([{ f: { step: 1, mm: 0.4 }, n: 2 }]));
}, 15000);
it('叫停以后照实说撞，也说没试完；能再试', async () => {
  const jobs = engine((at, n) => n === '1' || at(LINK) > 0.35, () => false, 80);
  const { all, r, settle } = bench(two);
  await until(() => expect((r.result.current.of(2) as any).trying).toBeTruthy());
  act(() => r.result.current.stopAir(2));
  await settle(2);
  expect(r.result.current.airOf(2)).toBe('stopped');
  expect((r.result.current.of(2) as any).got.report.items[0].status).toBe('fail');
  const n = jobs.size;
  await act(() => new Promise<void>((x) => setTimeout(x, 500)));
  // 叫停时已经交出去的那一个，和第 1 步自己的，还会回来
  expect(jobs.size).toBeLessThanOrEqual(n + 2);
  expect(all).toEqual([]);
  act(() => r.result.current.tryAir(2));
  await until(() => expect(all).toHaveLength(1));
}, 15000);

it('卡上写明是试出来的最小值、不是设计值；拨一下、直接填数都算人定的，填错的不算', () => {
  const t = withAir(one, 1, { mm: 0.2, by: 'guess', for: 1 })!;
  let put: Table | null = null;
  const { container, getByRole } = render(<StepCard table={t} step={t.steps[0]} nameOf={(x) => x} link="on" state={null} out={null} margin={null} issue={null} onAgain={() => {}} onSay={() => {}} onOpenStep={() => {}} onIssue={() => {}} onAsk={() => {}} onTable={(x) => { put = x; }} />);
  expect(container.textContent).toContain('试出来的最小值，不是设计值');
  more();
  getByRole('button', { name: '多留 0.1 毫米' }).click();
  expect(put!.steps[0].air).toMatchObject({ mm: 0.3, by: 'person' });
  const box = getByRole('spinbutton') as HTMLInputElement;
  expect(box.value).toBe('0.20');
  put = null;
  fireEvent.change(box, { target: { value: '' } });
  fireEvent.blur(box);
  expect([put, box.value]).toEqual([null, '0.20']);
  fireEvent.change(box, { target: { value: '0.25' } });
  box.focus();
  fireEvent.keyDown(box, { key: 'Enter' });
  expect(put!.steps[0].air).toMatchObject({ mm: 0.25, by: 'person' });
  // 设计值正好和试出来的一样：填了就算人定的
  put = null;
  fireEvent.change(box, { target: { value: '0.2' } });
  fireEvent.blur(box);
  expect(put!.steps[0].air).toMatchObject({ mm: 0.2, by: 'person' });
});
it('两步都要试：后面那步排着队也能叫停，停了照实说撞', async () => {
  engine((_, n) => n === '1', () => false, 200);
  const { r, settle } = bench({ ...two, steps: [...two.steps, step(3, 'i9', [flush('i9', LINK, 'p1')])] });
  await until(() => { expect((r.result.current.of(2) as any).trying).toMatchObject({ of: 5 }); expect((r.result.current.of(3) as any).trying).toBe('queued'); });
  act(() => r.result.current.stopAir(3));
  await settle(3);
  expect(r.result.current.airOf(3)).toBe('stopped');
  expect((r.result.current.of(3) as any).got.report.items[0].status).toBe('fail');
  // 前面那步接着试
  expect((r.result.current.of(2) as any).trying).toMatchObject({ of: 5 });
}, 15000);

it('试到后面那步时把它撤了：不崩，也不拿别的件的名字顶上', async () => {
  engine((at, n) => n !== '2' || at(LINK) > 0.05, () => false, 300);
  const three: Table = { ...two, steps: [...two.steps, step(3, 'i9', [flush('i9', PALM, 'p9')])] };
  function Page({ t }: { t: Table }) {
    const c = useChecks(t, parts, 2);
    const s = c.of(2);
    return <><i>{s?.at === 'busy' && typeof s.trying === 'object' ? s.trying.step : ''}</i><StepCard table={t} step={t.steps[1]} nameOf={(x) => x} link={c.link} state={s} out={c.stepOf(2)} margin={null} issue={null} onAgain={() => {}} onSay={() => {}} onOpenStep={() => {}} onIssue={() => {}} onAsk={() => {}} /></>;
  }
  const { container, rerender } = render(<Page t={three} />);
  await vi.waitFor(async () => { await act(() => new Promise<void>((x) => setTimeout(x, 20))); expect(container.querySelector('i')!.textContent).toBe('3'); }, { timeout: 9000 });
  expect(container.textContent).toContain('正在查第 3 步 i9');
  rerender(<Page t={two} />);
  expect(container.textContent).toContain('正在试');
  expect(container.textContent).not.toContain('正在查第 3 步');
}, 15000);

it('排着队等试的：写明在等，按钮叫停的是试留空', () => {
  const stop = vi.fn();
  const { container, getByRole, queryByRole } = render(<StepCard table={two} step={two.steps[1]} nameOf={(x) => x} link="on" state={{ at: 'busy', since: Date.now(), trying: 'queued' }} out={null} margin={null} issue={null} onAgain={() => {}} onStop={() => {}} onStopAir={stop} onSay={() => {}} onOpenStep={() => {}} onIssue={() => {}} onAsk={() => {}} />);
  expect(container.textContent).toContain('贴死会撞，等着试留一点空');
  expect(queryByRole('button', { name: '不查了' })).toBeNull();
  getByRole('button', { name: '不试了' }).click();
  expect(stop).toHaveBeenCalled();
});

it('正在试：写第几种、留多少，能叫停', () => {
  const stop = vi.fn();
  const { container, getByRole } = render(<StepCard table={two} step={two.steps[1]} nameOf={(x) => x} link="on" state={{ at: 'busy', since: Date.now(), trying: { no: 3, of: 10, mm: 0.2, step: 1, id: two.steps[0].id } }} out={null} margin={null} issue={null} onAgain={() => {}} onStopAir={stop} onSay={() => {}} onOpenStep={() => {}} onIssue={() => {}} onAsk={() => {}} />);
  expect(container.textContent).toContain(`在试第 3 种，最多 10 种：留 0.20 mm，正在查第 1 步 ${two.steps[0].id}`);
  getByRole('button', { name: '不试了' }).click();
  expect(stop).toHaveBeenCalled();
});
