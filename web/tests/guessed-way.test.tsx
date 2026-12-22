// 猜的松紧跟着样子走：引擎这个方向穿不过的孔，交上去整张台面都不收。
import { act, renderHook } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import sample from '../public/parts/walle_step14.json';
import { backward } from '../src/assemble/ask';
import { onTable } from '../src/assemble/mate';
import { setDepth, snapTo } from '../src/assemble/near';
import { HERE } from '../src/assemble/pose';
import { takeKey } from '../src/assemble/service';
import { record, say, tableOf } from '../src/assemble/table';
import { useChecks } from '../src/assemble/useChecks';

const parts = sample.parts.map((p, i) => ({ id: `i${i + 1}`, name: p.name, kind: p.kind, features: p.features as any }));
const [PALM, LINK, PIN] = ['手掌 v3', '左内连杆', '左 A 销 Φ2×12'].map((n) => parts.find((p) => p.name === n)!.id);
const f = (id: string, ok: (x: any) => boolean) => parts.find((p) => p.id === id)!.features.features.find(ok);
const plane = (x: any) => x.kind === 'plane';

/** h2：反着进时，手掌那个孔猜成哪种松紧 */
function service(h2: string | null = null) {
  // 照引擎：这个方向穿不过的孔写进 fits 就是 400；穿过哪几个随方向变（a9b21ef src/pac/table.py _insert、_through）
  const holes = (z: number) => (z < 0 ? [[PALM, 'h2', h2]] : [[PALM, 'h5', null], [LINK, 'h1', 'slip'], [PALM, 'h2', null]]).map(([instance, feature, fit]) => ({ instance, feature, certain: true, drawn_diameter: 2, fit: null, suggest: fit && { fit }, secured: instance === PALM }));
  let last: any;
  const asked: any[] = [];
  vi.stubGlobal('fetch', async (url: string, init: any = {}) => {
    const reply = (x: unknown, status = 200) => new Response(JSON.stringify(x), { status });
    if (url.startsWith('/api/samples')) return reply({ jobs: [] });
    if (init.body) {
      const { table, step } = JSON.parse(init.body);
      if (url === '/api/checks') asked.push({ table, step });
      const steps: any = {};
      for (const s of table.steps.slice(1)) {
        const got = s.action === 'insert' ? holes(s.way.dir[2]) : [];
        const bad = Object.keys(s.fits ?? {}).find((k) => !got.some((h) => `${h.instance}/${h.feature}` === k));
        if (bad) return reply({ error: `第 ${s.id} 步的 fits 里 ${bad} 不是这根轴穿过的孔` }, 400);
        steps[s.id] = { missing: [], holes: got };
      }
      if (url === '/api/tables') return reply({ steps });
      last = { schema: 'pac.check/1', key: 'k', step, report: null, guessed: [], ...steps[step] };
      return reply({ id: 'j', key: 'k', status: 'done' }, 202);
    }
    return reply(last);
  });
  history.replaceState(null, '', '/assemble#key=k');
  takeKey();
  return asked;
}
function pinned() {
  const t0 = { ...tableOf(parts.map((p) => ({ id: p.id, features: p.features, pose: HERE }))), steps: [{ n: 1, id: LINK, mates: [{ kind: 'flush', mine: f(LINK, plane).id, to: { instance: PALM, feature: f(PALM, plane).id }, flip: false }], open: [], far: false, picked: false, off: 0 }] } as any;
  // 销只插进手掌上面那个孔 2 mm，下面还有连杆的孔
  return record(setDepth(snapTo(t0, PIN, f(PIN, (x) => x.id === 's1'), { instance: PALM, feature: onTable(HERE, f(PALM, (x) => x.id === 'h2')), side: 0 }, true), 2));
}

it('改成反方向再撤销，原来查得了的那一步还查得了', async () => {
  service();
  const a = pinned();
  const r = renderHook(({ t }) => useChecks(t, parts, 2), { initialProps: { t: a } });
  const settled = async (t: typeof a) => {
    r.rerender({ t });
    await act(() => new Promise<void>((x) => setTimeout(x, 400)));
    await vi.waitFor(async () => { await act(() => new Promise<void>((x) => setTimeout(x, 50))); expect(r.result.current.of(2)?.at).toMatch(/done|failed/); }, { timeout: 5000 });
    return r.result.current.of(2);
  };
  expect(await settled(a)).toMatchObject({ at: 'done' });
  expect(await settled(say(a, 2, { dir: backward(a, a.steps[1]) }))).toMatchObject({ at: 'done' });
  expect(await settled(a)).toMatchObject({ at: 'done' });
  // 反过来时答过的，再反回去也不交
  const other = say(a, 2, { dir: backward(a, a.steps[1]), fits: { [`${PALM}/h5`]: 'loose' } });
  expect(await settled(other)).toMatchObject({ at: 'done' });
  expect(await settled(say(other, 2, { dir: undefined }))).toMatchObject({ at: 'done' });
}, 20000);

it('叫停的步，引擎替前面的步猜出松紧以后也不自己查起来；再查一次才查', async () => {
  const asked = service('slip');
  const a = pinned();
  const other = parts.find((p) => ![PALM, LINK, PIN].includes(p.id) && p.features.features.some(plane))!.id;
  const t = { ...a, steps: [...a.steps, { ...a.steps[0], n: 3, id: other, mates: [{ kind: 'flush', mine: f(other, plane).id, to: { instance: PALM, feature: f(PALM, plane).id }, flip: false }] }] } as typeof a;
  const r = renderHook(({ first }) => useChecks(t, parts, first), { initialProps: { first: 3 } });
  act(() => r.result.current.stop(3));
  r.rerender({ first: 2 });
  const beat = (ms: number) => act(() => new Promise<void>((x) => setTimeout(x, ms)));
  await vi.waitFor(async () => { await beat(50); expect(r.result.current.of(2)?.at).toBe('done'); }, { timeout: 5000 });
  await beat(600);
  // 第 2 步猜的松紧确实换上了，第 3 步交的台面跟着变了
  expect(asked.findLast((x) => x.step === '2').table.steps[2].fits).toEqual({ [`${PALM}/h2`]: 'slip' });
  expect(r.result.current.of(3)?.at).toBe('stopped');
  expect(asked.every((x) => x.step !== '3')).toBe(true);
  act(() => r.result.current.again());
  await vi.waitFor(async () => { await beat(50); expect(r.result.current.of(3)?.at).toBe('done'); }, { timeout: 5000 });
}, 20000);
