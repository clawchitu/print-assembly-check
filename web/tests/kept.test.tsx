// 样例照着拼：网站上用的是事先查好的结果。
// 重新查一遍、写文件：npm run keep（tools/keep.mjs 开好本机的检查程序，再带着 PAC_SERVE 跑这一份）
import fs from 'node:fs';
import path from 'node:path';
import { act, cleanup, renderHook } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import sample from '../public/parts/walle_step14.json';
import { type Asked, type Fit, backward } from '../src/assemble/ask';
import { GUIDE, carries, nextOf, placeNext } from '../src/assemble/guide';
import { type Kept, type KeptOne, guessedIn, keyOf } from '../src/assemble/kept';
import { firstTry, spread } from '../src/assemble/layout';
import { fullText, brief } from '../src/assemble/outcome';
import { HERE, moved } from '../src/assemble/pose';
import { takeKey } from '../src/assemble/service';
import { snapTo } from '../src/assemble/near';
import { type Table, pieceOf, record, say, setPose, tableOf } from '../src/assemble/table';
import { useChecks } from '../src/assemble/useChecks';

const FILE = path.join(import.meta.dirname, '../public/parts/walle_step14.checks.json');
const parts = sample.parts.map((p, i) => ({ id: `i${i + 1}`, name: p.name, kind: p.kind, features: p.features as any, sample: true }));
const start = () => tableOf(spread(parts, firstTry(parts)?.id));
/** 照着拼到第 n 步 */
const upTo = (n: number, t = start()): Table => {
  while (t.steps.length < n) t = placeNext(t, nextOf(t)!)!;
  return t;
};
/** 反过来再反回来：方向没变，变成人定的 */
const twice = (t: Table, n: number): Table => [0, 0].reduce((x) => say(x, n, { dir: backward(x, x.steps[n - 1]) }), t);
const PIN = 5, LINK = 4;
const FITS: Fit[] = ['tight', 'slip', 'loose', 'self_tap', 'heat_set'];
const holes = (a?: Fit, b?: Fit) => ({ fits: { ...(a && { 'i1/h2': a }), ...(b && { 'i1/h5': b }) } });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

/** 查到每一步都有结果为止 */
async function settle(t: Table, first = t.steps.length) {
  const r = renderHook(({ t }) => useChecks(t, parts, first), { initialProps: { t } });
  await vi.waitFor(async () => {
    await act(() => new Promise<void>((x) => setTimeout(x, 60)));
    for (const s of t.steps) expect(r.result.current.of(s.n)?.at).toMatch(/done|failed|unkept/);
  }, { timeout: 300000 });
  return r.result.current;
}

it('照着拼：每个件都落在设计的位置上', () => {
  const t = upTo(GUIDE.length);
  for (const g of GUIDE) pieceOf(t, g.id).pose.forEach((x, i) => expect(x).toBeCloseTo(HERE[i], 6));
  expect(nextOf(t)).toBeNull();
  // 整摊挪走以后接着拼，还是对得上
  const by = moved(HERE, [12.3, -4.5, 6.7]);
  let far = upTo(2);
  for (const id of ['i1', 'i2', 'i3']) far = setPose(far, id, moved(pieceOf(far, id).pose, [12.3, -4.5, 6.7]));
  const all = upTo(GUIDE.length, far);
  for (const g of GUIDE) pieceOf(all, g.id).pose.forEach((x, i) => expect(x).toBeCloseTo(by[i], 6));
});

it.skipIf(process.env.PAC_SERVE)('没有检查程序：照着拼的每一步都有结果，摆得不一样就照写未查', async () => {
  const kept: Kept = JSON.parse(fs.readFileSync(FILE, 'utf8'));
  vi.stubGlobal('fetch', async () => new Response(JSON.stringify(kept)));
  history.replaceState(null, '', '/assemble');
  const t = upTo(GUIDE.length);
  const c = await settle(t);
  expect(t.steps.map((s) => c.of(s.n)!.at)).toEqual(t.steps.map(() => 'done'));
  // 销的两个孔还没答要紧还是松：不能写通过，要问
  const pin = c.of(PIN) as any;
  expect(pin.got.missing.map((m: any) => m.feature)).toEqual(['h2', 'h5']);
  expect(brief(pin).mark).toBe('unchecked');
  cleanup();
  // 答的每一种都有
  for (const said of [holes('tight'), holes(undefined, 'loose'), holes('tight', 'tight'), holes('heat_set', 'slip')]) {
    expect((await settle(say(t, PIN, said))).of(PIN)!.at).toBe('done');
    cleanup();
  }
  // 差 0.01 mm 也不拿存的顶上
  const off = setPose(t, 'i9', moved(pieceOf(t, 'i9').pose, [0, 0, 0.01]));
  const other = await settle(off);
  expect(other.of(PIN)!.at).toBe('unkept');
  expect(other.of(LINK)!.at).toBe('done');
  cleanup();
  // 同一个方向，猜的进不去是没查，人定的进不去就是装不上
  const link = upTo(LINK);
  const path = (x: any) => x.got.report.items.find((i: any) => i.id === '4.path').status;
  expect(path((await settle(link)).of(LINK))).toBe('unchecked');
  cleanup();
  expect(path((await settle(twice(link, LINK))).of(LINK))).toBe('fail');
}, 60000);

it('照着拼的那个件上已经装了别的：不单独搬，不会扯散', () => {
  const horn = GUIDE[1];
  let t = start();
  const at = (id: string, f: string) => pieceOf(t, id).features.features.find((x: any) => x.id === f)!;
  t = record(snapTo(t, 'i3', at('i3', 'h6') as any, { instance: 'i2', feature: at('i2', 's1') as any, side: 0 }, true));
  expect(t.steps.map((s) => s.id)).toEqual([horn.id]);
  expect(nextOf(t)!.id).toBe('i2');
  expect(carries(t, nextOf(t)!)).toBe(true);
  expect(placeNext(t, nextOf(t)!)).toBeNull();
});

it.runIf(process.env.PAC_SERVE)('重新查一遍，写文件', async () => {
  const at = new URL(process.env.PAC_SERVE!);
  const all = new Map<string, KeptOne & { plain?: string }>();
  const real = fetch;
  let last: Asked | null = null;
  /** 这时候查的把原样也存下来，引擎的测试要拿去再查 */
  let again = true;
  let engine = '';
  // 在这里面断言的话，页面会当成连不上
  const wrong: string[] = [];
  vi.stubGlobal('fetch', async (url: string, init: any = {}) => {
    const r = await real(at.origin + url, init);
    const body = init.body && JSON.parse(init.body);
    if (url === '/api/checks') last = body;
    if (url === '/api/tables') {
      const { steps } = await r.clone().json();
      const step = body.table.steps.at(-1).id;
      const key = keyOf({ table: body.table, step });
      if (!all.has(key)) all.set(key, { key, look: { missing: steps[step].missing, holes: steps[step].holes } });
    }
    if (/^\/api\/checks\/./.test(url)) {
      const { inputs: _, after: __, engine: e, ...got } = await r.clone().json();
      engine = e;
      const a = last!;
      const same = (x: unknown, y: unknown, what: string) => JSON.stringify(x) === JSON.stringify(y) || wrong.push(`${what} 第 ${a.step} 步\n${JSON.stringify(x)}\n${JSON.stringify(y)}`);
      same([...got.guessed].sort(), guessedIn(a).sort(), '猜了几处');
      const one = all.get(keyOf(a))!;
      // 用同一串字找得到的，结论要一样：前面几步从哪边进、靠谁定位真的不影响这一步
      const plain = JSON.stringify(got.report?.items.map((i: any) => [i.id, i.status, i.summary, i.reason]));
      if (one.plain) same(plain, one.plain, '结论');
      // 指纹、猜了几处跟着台面走，用的时候另算
      if (again) one.asked ??= a.table;
      one.plain ??= plain;
      one.got ??= got;
    }
    return r;
  });
  history.replaceState(null, '', `/assemble${at.hash}`);
  takeKey();
  const t = upTo(GUIDE.length);
  const c = await settle(t);
  await settle(say(t, PIN, holes('tight', 'tight')));
  const ways = (c.of(LINK) as any).got.other_ways as { dir: [number, number, number] }[];
  cleanup();
  const tries: Table[] = [
    say(t, 1, { snug: ['i1'] }), say(t, 3, { snug: ['i3'] }),
    ...[1, 2, 3, LINK].map((n) => twice(t, n)),
    ...ways.flatMap((w) => [say(t, LINK, { dir: w.dir }), say(t, LINK, { dir: w.dir, snug: ['i6'] })]),
    ...FITS.map((a) => say(t, PIN, holes(a, a))),
  ];
  // 两个孔各种松紧的搭配太多，引擎的测试只再查两个一样的
  const more = [undefined, ...FITS].flatMap((a) => [undefined, ...FITS].map((b) => say(t, PIN, holes(a, b))));
  for (const x of [...tries, null, ...more]) {
    if (x) await settle(x);
    else again = false;
    cleanup();
  }
  // 前面几步都改过，销那一步的结论不变
  await settle(say(say(say(say(t, 1, { snug: ['i1'] }), 3, { snug: ['i3'] }), LINK, { dir: ways[0].dir }), PIN, holes('tight', 'tight')));
  expect(wrong).toEqual([]);
  fs.writeFileSync(FILE, JSON.stringify({ schema: 'pac.kept/1', engine, all: [...all.values()].map(({ plain: _, ...x }) => x) } satisfies Kept));
  console.log([...all.values()].length, fs.statSync(FILE).size, t.steps.map((s) => fullText(brief(c.of(s.n)))));
}, 1200000);
