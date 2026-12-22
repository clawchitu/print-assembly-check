// 交给引擎的台面、只认最后一次、口令。引擎换成假的，回什么由用例定。
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import sample from '../public/parts/walle_step14.json';
import { type Asked, Sent, actionOf, askFor, backward, fitsKey, holdOf, lotOf, throughOf, withHeld } from '../src/assemble/ask';
import { Checker } from '../src/assemble/checker';
import type { Features, Round } from '../src/assemble/features';
import { onTable } from '../src/assemble/mate';
import { big, setDepth, snapTo } from '../src/assemble/near';
import { HERE, dot, moved, placed, spun, turned } from '../src/assemble/pose';
import { type Checked, ServiceError, check, checkMove, hasKey, keyNow, look, takeKey } from '../src/assemble/service';
import { type Table, letGo, pieceOf, record, say, setPose, snapMore, tableOf } from '../src/assemble/table';
import type { Vec3 } from '../src/model/types';
import { FakeService } from './fake-service';

const parts = sample.parts.map((p, i) => ({ id: `i${i + 1}`, name: p.name, kind: p.kind, features: p.features as unknown as Features }));
const idOf = (name: string) => parts.find((p) => p.name === name)!.id;
const [PALM, LINK, PIN] = ['手掌 v3', '左内连杆', '左 A 销 Φ2×12'].map(idOf);
const fresh = () => tableOf(parts.map((p) => ({ id: p.id, features: p.features, pose: moved(HERE, [0, 0, 0]) })));
const rounds = (id: string, kind: string) => parts.find((p) => p.id === id)!.features.features.filter((f): f is Round => f.kind === kind && f.certain);
const pinShaft = rounds(PIN, 'shaft')[0];
/** 销对进 who 的第几个对得上的孔 */
function pinInto(t: Table, who: string, hole: Round, depth = 6) {
  const target = { instance: who, feature: onTable(pieceOf(t, who).pose, hole), side: 0 as const };
  return setDepth(snapTo(t, PIN, pinShaft, target, true), depth);
}
const near2 = (id: string) => rounds(id, 'hole').filter((h) => Math.abs(h.drawn_diameter - 2) < 0.3 && h.length > 2);
const palmHole = near2(PALM)[0];

describe('交出去的台面', () => {
  const t = record(pinInto(fresh(), PALM, palmHole));
  const asked = askFor(t, 1, parts, new Sent());
  it('底座单独一步，销是压进去的，轴、方向、来源都写上', () => {
    expect(asked.step).toBe('1');
    expect(asked.table.steps[0]).toEqual({ id: '0', action: 'state', installed: [PALM], from: { installed: 'guess' } });
    const [, s] = asked.table.steps;
    expect(s).toMatchObject({ id: '1', action: 'insert', part: PIN, shaft: pinShaft.id, fits: {}, from: { action: 'guess', way: 'guess' } });
    expect(s.hold).toBeUndefined();
    // 往孔里走：和孔的轴线平行，从口往里
    expect(dot(s.way!.dir, palmHole.axis.dir)).toBeCloseTo(1, 12);
    expect(asked.table.instances.map((i) => i.id)).toEqual([PALM, PIN]);
    for (const i of asked.table.instances) expect(i.file).toMatch(/^[0-9a-f]{64}$/);
  });
  it('松紧没人说过就不填，不替人编', () => {
    expect(throughOf(t, t.steps[0]).some((h) => h.feature === palmHole.id && h.instance === PALM)).toBe(true);
    expect(JSON.stringify(asked)).not.toContain('fits.');
  });
  it('只穿过认不准的孔：照样当压进去的交，不点名，让引擎说要问哪个；答了松紧才点名', () => {
    const odd = { ...t, pieces: t.pieces.map((p) => (p.id === PALM ? { ...p, features: { ...p.features, features: p.features.features.map((f) => (f.kind === 'hole' ? { ...f, certain: false } : f)) } } : p)) };
    // 人是对着面放下去的，没有指名哪个孔
    const loose = { ...odd, steps: [{ ...odd.steps[0], mates: [{ ...odd.steps[0].mates[0], to: { instance: PALM, feature: 'p9' } }] }] };
    const a = askFor(loose, 1, parts, new Sent());
    expect(a.lacks).toBeUndefined();
    expect(a.table.steps[1]).toMatchObject({ action: 'insert', fits: {} });
    const k = `${PALM}/${palmHole.id}`;
    // 说了穿过、没说松紧，还不算
    expect(askFor(say(loose, 1, { holes: { [k]: 'yes' } }), 1, parts, new Sent()).table.steps[1].fits).toEqual({});
    expect(askFor(say(loose, 1, { holes: { [k]: 'yes' }, fits: { [k]: 'loose' } }), 1, parts, new Sent()).table.steps[1]).toMatchObject({ fits: { [k]: 'loose' }, from: { [`fits.${k}`]: 'person' } });
  });
  it('对着大过孔放、底下进的是认不准的小孔：算压进去，不当成放上去漏掉', () => {
    const add = (certain: boolean): Table => ({ ...t, pieces: t.pieces.map((p) => (p.id !== PALM ? p : { ...p, features: { ...p.features, features: p.features.features.flatMap((f) => (f.id === palmHole.id ? [{ ...palmHole, certain }, { ...palmHole, id: 'h99', drawn_diameter: 8 }] : f.kind === 'hole' ? [] : [f])) } })) });
    for (const certain of [true, false]) {
      const b = add(certain);
      const s = { ...b.steps[0], mates: [{ ...b.steps[0].mates[0], to: { instance: PALM, feature: 'h99' } }] };
      expect(actionOf({ ...b, steps: [s] }, s)).toBe('insert');
    }
  });
  it('人说的写 person，盖过猜的；说不知道就不交', () => {
    const [k, gone] = [`${PALM}/${palmHole.id}`, `${PALM}/h3`];
    const key = fitsKey(t, t.steps[0]);
    const guess = { [key]: { fits: { [k]: 'slip' as const, [gone]: 'loose' as const }, hold: [] } };
    const one = askFor(t, 1, parts, new Sent(), guess).table.steps[1];
    // 这根轴不再穿过的孔，猜过、答过也不交
    expect(one.fits).toEqual({ [k]: 'slip' });
    expect(one.from[`fits.${gone}`]).toBeUndefined();
    expect(one.from[`fits.${k}`]).toBe('guess');
    const two = askFor(say(t, 1, { fits: { [k]: 'tight', [gone]: 'loose' } }), 1, parts, new Sent(), guess).table.steps[1];
    expect(two.fits).toEqual({ [k]: 'tight' });
    expect(two.from[`fits.${k}`]).toBe('person');
    const three = askFor(say(t, 1, { fits: { [k]: 'unknown' } }), 1, parts, new Sent(), guess).table.steps[1];
    expect(three.fits).toEqual({});
  });
  it('改成从另一头进、改成放上去', () => {
    const s = askFor(say(t, 1, { dir: backward(t, t.steps[0]) }), 1, parts, new Sent()).table.steps[1];
    expect(dot(s.way!.dir, palmHole.axis.dir)).toBeCloseTo(-1, 12);
    expect(s.from.way).toBe('person');
    const p = askFor(say(t, 1, { action: 'place' }), 1, parts, new Sent()).table.steps[1];
    expect(p).toMatchObject({ action: 'place', from: { action: 'person' } });
    expect(p.fits).toBeUndefined();
    expect(p.shaft).toBeUndefined();
  });
  it('人选的方向和轴不顺，改成压进去时用猜的，也标猜的', () => {
    const s = askFor(say(t, 1, { action: 'insert', dir: [1, 0, 0] }), 1, parts, new Sent()).table.steps[1];
    expect(dot(s.way!.dir, palmHole.axis.dir)).toBeCloseTo(1, 12);
    expect(s.from).toMatchObject({ action: 'person', way: 'guess' });
  });
  it('孔比轴大很多的猜成放上去，不问松紧；人说是压的就照人说的', () => {
    const wide = structuredClone(t);
    const h = pieceOf(wide, PALM).features.features.find((f) => f.id === palmHole.id) as Round;
    h.drawn_diameter = pinShaft.drawn_diameter + 1.2;
    const a = askFor(wide, 1, parts, new Sent());
    expect(a.table.steps[1]).toMatchObject({ action: 'place', from: { action: 'guess' } });
    expect(a.lacks).toBeUndefined();
    expect(askFor(say(wide, 1, { action: 'insert' }), 1, parts, new Sent()).lacks).toMatchObject([{ need: 'fit' }]);
  });
  it('先贴面、再对孔的也是压进去，松紧照样要问', () => {
    const at = { ...t.steps[0].mates[0] };
    const face = (id: string) => ({ instance: id, feature: parts.find((p) => p.id === id)!.features.features.find((f) => f.kind === 'plane')!.id });
    const s = { ...t.steps[0], mates: [{ kind: 'flush' as const, mine: face(PIN).feature, to: face(PALM), flip: false }, at] };
    const out = askFor({ ...t, steps: [s] }, 1, parts, new Sent()).table.steps[1];
    expect(out).toMatchObject({ action: 'insert', shaft: pinShaft.id, fits: {} });
  });
  it('人选的方向跟着底座转，交的数不变', () => {
    const said = say(t, 1, { dir: backward(t, t.steps[0]) });
    let u = said;
    for (const id of [PALM, PIN]) u = setPose(u, id, spun(pieceOf(u, id).pose, [3, 4, 5], [0, 0, 1], 1));
    const way = (x: Table) => askFor(x, 1, parts, new Sent()).table.steps[1].way!.dir;
    expect(way(u)).toEqual(way(said));
  });
  it('整摊挪很多次再查，交的一个字不差；单独挪底座就变了', () => {
    const sent = new Sent();
    const first = JSON.stringify(askFor(t, 1, parts, sent));
    let u = t;
    for (let i = 0; i < 40; i++) for (const id of [PALM, PIN]) u = setPose(u, id, moved(pieceOf(u, id).pose, [0.1 * i, 7 / 3, -1 / (i + 3)]));
    expect(pieceOf(u, PIN).pose).not.toEqual(pieceOf(t, PIN).pose);
    expect(JSON.stringify(askFor(u, 1, parts, sent))).toBe(first);
    expect(JSON.stringify(askFor(setPose(t, PALM, moved(pieceOf(t, PALM).pose, [0.001, 0, 0])), 1, parts, sent))).not.toBe(first);
  });
  it('底座转过也对：交的位置乘回底座，就是台上的位置', () => {
    const n: Vec3 = [0.6, 0, 0.8];
    let u = t;
    for (const id of [PALM, PIN]) u = setPose(u, id, spun(pieceOf(u, id).pose, [3, 4, 5], n, 1.1));
    const a = askFor(u, 1, parts, new Sent());
    const pin = a.table.instances.find((i) => i.id === PIN)!;
    const p: Vec3 = [1, 2, 3];
    const back = placed(pieceOf(u, PALM).pose, placed(pin.pose, p));
    placed(pieceOf(u, PIN).pose, p).forEach((x, i) => expect(back[i]).toBeCloseTo(x, 9));
    const dir = turned(pieceOf(u, PALM).pose, a.table.steps[1].way!.dir);
    expect(dot(dir, turned(pieceOf(u, PALM).pose, palmHole.axis.dir))).toBeCloseTo(1, 9);
  });
  it('松手还没记的也能查，当成下一步；记下来以后交的一样，不用再查', () => {
    const held = pinInto(fresh(), PALM, palmHole);
    expect(withHeld(held)).toHaveLength(1);
    const sent = new Sent();
    expect(JSON.stringify(askFor(record(held), 1, parts, sent))).toBe(JSON.stringify(askFor(held, 1, parts, sent)));
    expect(withHeld(letGo(held))).toHaveLength(0);
  });
  it('另一摊不交：挪它不影响这一摊', () => {
    const other = record(snapTo(t, LINK, near2(LINK)[0], { instance: idOf('舵盘中心螺丝'), feature: onTable(HERE, rounds(idOf('舵盘中心螺丝'), 'shaft')[0]), side: 1 }, true));
    expect(other.steps).toHaveLength(2);
    expect(lotOf(other, 2).steps.map((s) => s.n)).toEqual([2]);
    expect(lotOf(other, 1)).toMatchObject({ bases: [PALM] });
    expect(askFor(other, 2, parts, new Sent()).table.instances.map((i) => i.id)).not.toContain(PALM);
  });
});

it('压销时扶着：销穿过、前面放上去又没销住的；销住以后就不用扶', () => {
  // 连杆的孔摆到手掌的孔上：先贴面放上去，再对孔
  let t = fresh();
  const [hole, own] = [palmHole, near2(LINK)[0]];
  const at = onTable(HERE, hole);
  const l = onTable(HERE, own);
  t = setPose(t, LINK, moved(HERE, [0, 1, 2].map((i) => at.axis.point[i] - l.axis.point[i] - at.axis.dir[i] * (own.length + 1)) as Vec3));
  const plane = parts.find((p) => p.id === LINK)!.features.features.find((f) => f.kind === 'plane')!;
  t = { ...t, steps: [{ n: 1, id: LINK, mates: [{ kind: 'flush', mine: plane.id, to: { instance: PALM, feature: parts[0].features.features.find((f) => f.kind === 'plane')!.id }, flip: false }], open: [], far: false, picked: false, off: 0 }] };
  t = record(pinInto(t, PALM, palmHole, 6));
  const s = t.steps[1];
  expect(throughOf(t, s).map((h) => h.instance)).toEqual(expect.arrayContaining([LINK, PALM]));
  expect(holdOf(t, s)).toEqual([LINK]);
  expect(holdOf(t, { ...s, said: { hold: [] } })).toEqual([]);
  // 引擎看过的比自己推的准
  expect(holdOf(t, s, { fits: {}, hold: [] })).toEqual([]);
  expect(holdOf(t, s, { fits: {}, hold: [LINK, PALM] })).toEqual([LINK]);
  // 已经有一根销穿着它了
  const again = { ...s, n: 3 };
  expect(holdOf({ ...t, steps: [...t.steps, again] }, again)).toEqual([]);
});

describe('引擎不认的孔', () => {
  /** 右内连杆贴在手掌上，认不准的孔 h3 对着手掌的 h2 */
  const linkOn = () => {
    const [palm, link] = [PALM, idOf('右内连杆 v2')].map((id) => parts.find((p) => p.id === id)!);
    for (const p of big(palm.features.features)) for (const q of big(link.features.features)) {
      if (p.normal[2] < 0.99 || q.normal[2] > -0.99) continue;
      const on = snapMore(snapTo(fresh(), link.id, q, { instance: palm.id, feature: p, side: 0 }, true), 'h3', { instance: palm.id, feature: 'h2' }, true);
      if (on) return { t: record(on), link: link.id };
    }
    throw new Error('摆不出来');
  };
  it('不猜成要扶着；换了方向不再穿过的，猜过、答过、扶过都不交', () => {
    const { t: on, link } = linkOn();
    const t = record(pinInto(on, PALM, palmHole, 3));
    expect(holdOf(t, t.steps[1])).toEqual([]);
    expect(holdOf(t, { ...t.steps[1], said: { hold: [link] } })).toEqual([]);
    expect(askFor(t, 2, parts, new Sent()).lacks).toBeUndefined();
  });
  it('人非要插进认不准的孔：先问松紧，这一步不交，后面的步把它当成放在那里；答了就照常交', () => {
    const { t: on, link } = linkOn();
    const h3 = parts.find((p) => p.id === link)!.features.features.find((f) => f.id === 'h3') as Round;
    expect(h3.certain).toBe(false);
    const t = record(setDepth(snapTo(on, PIN, pinShaft, { instance: link, feature: onTable(pieceOf(on, link).pose, h3), side: 0 }, true), 1));
    const a = askFor(t, 2, parts, new Sent());
    expect(a.lacks).toMatchObject([{ step: '2', need: 'fit', instance: link, feature: 'h3' }]);
    expect(a.table.steps.at(-1)).toMatchObject({ action: 'place' });
    // 当成放着是网页定的，人说的是压进去
    expect(askFor(say(t, 2, { action: 'insert' }), 2, parts, new Sent()).table.steps.at(-1)!.from.action).toBe('guess');
    const b = askFor(say(t, 2, { fits: { [`${link}/h3`]: 'loose' } }), 2, parts, new Sent());
    expect(b.lacks).toBeUndefined();
    expect(b.table.steps.at(-1)).toMatchObject({ action: 'insert', fits: { [`${link}/h3`]: 'loose' } });
  });
  it('只停在孔口、还没进去：说还没插进去', () => {
    const t = record(pinInto(fresh(), PALM, palmHole, 0));
    expect(askFor(t, 1, parts, new Sent()).lacks).toMatchObject([{ step: '1', need: 'depth' }]);
  });
});

it('两摊后来连到一起、底座换了：人以前选的方向还是台上那个方向', () => {
  // 连杆翻了个头，销插在它里面；后来连到手掌上，底座成了手掌
  let t = fresh();
  t = setPose(t, LINK, spun(moved(HERE, [200, 0, 0]), [0, 0, 0], [1, 0, 0], 2));
  const own = near2(LINK)[0];
  t = record(setDepth(snapTo(t, PIN, pinShaft, { instance: LINK, feature: onTable(pieceOf(t, LINK).pose, own), side: 0 }, true), 3));
  t = say(t, 1, { dir: backward(t, t.steps[0]) });
  const real = turned(pieceOf(t, LINK).pose, askFor(t, 1, parts, new Sent()).table.steps[1].way!.dir);
  const face = (id: string) => parts.find((p) => p.id === id)!.features.features.find((f) => f.kind === 'plane')!.id;
  const bridge = idOf('右内连杆 v2');
  t = { ...t, steps: [...t.steps, { n: 2, id: bridge, mates: [PALM, LINK].map((to) => ({ kind: 'flush' as const, mine: face(bridge), to: { instance: to, feature: face(to) }, flip: false })), open: [], far: false, picked: false, off: 0 }] };
  const a = askFor(t, 2, parts, new Sent());
  expect(lotOf(t, 2).bases[0]).toBe(PALM);
  turned(pieceOf(t, PALM).pose, a.table.steps[1].way!.dir).forEach((x, i) => expect(x).toBeCloseTo(real[i], 9));
});

// ───────── 只认最后一次 ─────────
const ask = (id: string) => ({ step: '1', table: { schema: 'pac.table/1', name: id, instances: [], steps: [] } }) as Asked;
const result = (key: string) => ({ schema: 'pac.check/1', key, step: '1', report: null, missing: [], holes: [], guessed: [] }) as Checked;
const tick = () => new Promise((r) => setTimeout(r));

describe('一次只查一步', () => {
  let live: { name: string; done: (c: Checked) => void; fail: (e: unknown) => void; signal: AbortSignal }[] = [];
  const run = (a: Asked, signal: AbortSignal) => new Promise<Checked>((done, fail) => void live.push({ name: a.table.name, done, fail, signal }));
  beforeEach(() => void (live = []));
  it('连着拖：旧的停掉，晚回来也不算', async () => {
    const c = new Checker(true, run, () => {});
    c.want([ask('a')]);
    c.want([ask('b')]);
    expect(live[0].signal.aborted).toBe(true);
    live[0].done(result('a'));
    await tick();
    expect(c.stateOf(ask('a')).at).toBe('waiting');
    expect(c.stateOf(ask('b')).at).toBe('busy');
    live[1].done(result('b'));
    await tick();
    expect(c.stateOf(ask('b'))).toMatchObject({ at: 'done', got: { key: 'b' } });
    expect(live).toHaveLength(2);
  });
  it('撤销回到查过的样子，结果马上就有，不再问', async () => {
    const c = new Checker(true, run, () => {});
    c.want([ask('a')]);
    live[0].done(result('a'));
    await tick();
    c.want([ask('b')]);
    c.want([ask('a')]);
    expect(c.stateOf(ask('a')).at).toBe('done');
    expect(live).toHaveLength(2);
  });
  it('几步都要查：一步一步来', async () => {
    const c = new Checker(true, run, () => {});
    c.want([ask('a'), ask('b')]);
    expect(live.map((l) => l.name)).toEqual(['a']);
    live[0].done(result('a'));
    await tick();
    expect(live.map((l) => l.name)).toEqual(['a', 'b']);
  });
  it('没口令就一个也不发；断了就停下，再来一次接着查', async () => {
    const off = new Checker(false, run, () => {});
    off.want([ask('a')]);
    off.again();
    expect(live).toHaveLength(0);
    const c = new Checker(true, run, () => {});
    c.want([ask('a'), ask('b')]);
    live[0].fail(new ServiceError('gone'));
    await tick();
    expect(c.link).toBe('gone');
    expect(c.stateOf(ask('a')).at).toBe('waiting');
    expect(live).toHaveLength(1);
    c.again();
    expect(c.link).toBe('on');
    expect(live).toHaveLength(2);
  });
  it('引擎说查不了的写没查成，接着查下一步', async () => {
    const c = new Checker(true, run, () => {});
    c.want([ask('a'), ask('b')]);
    live[0].fail(new ServiceError('refused', '超过 120 秒'));
    await tick();
    expect(c.stateOf(ask('a'))).toEqual({ at: 'failed', why: '超过 120 秒' });
    expect(c.stateOf(ask('b')).at).toBe('busy');
  });
});

describe('口令', () => {
  afterEach(() => { sessionStorage.clear(); vi.unstubAllGlobals(); });
  it('从地址里取走，不留在地址里；问题号不动', () => {
    history.replaceState(null, '', '/assemble#key=ab_C-1');
    expect(hasKey()).toBe(true);
    expect(takeKey()).toBe(true);
    expect(hasKey()).toBe(false);
    expect(location.hash).toBe('');
    expect(location.pathname).toBe('/assemble');
    expect(keyNow()).toBe('ab_C-1');
    history.replaceState(null, '', '/r/x#14c.removal');
    expect(takeKey()).toBe(false);
    expect(location.hash).toBe('#14c.removal');
  });
  it('别的网站上不认，也不当成有', () => {
    vi.stubGlobal('location', { hostname: 'assembly.example.com', hash: '#key=abc', pathname: '/', search: '' });
    expect(takeKey()).toBe(false);
    expect(keyNow()).toBeNull();
  });
  it('没有口令，不找检查程序，只看网站上存好的', async () => {
    vi.stubGlobal('location', { hostname: 'assembly.example.com', hash: '', pathname: '/', search: '' });
    const net = vi.fn(async () => new Response('', { status: 404 }));
    vi.stubGlobal('fetch', net);
    await expect(look(ask('a'), new AbortController().signal)).rejects.toMatchObject({ kind: 'gone' });
    expect(net.mock.calls).toEqual([['/parts/walle_step14.checks.json']]);
  });
});

describe('和检查程序说话', () => {
  const json = (x: unknown, status = 200) => new Response(JSON.stringify(x), { status });
  let sent: { path: string; init: RequestInit }[] = [];
  const serve = (reply: (path: string, n: number) => Response) => {
    sent = [];
    vi.stubGlobal('fetch', async (path: string, init: RequestInit = {}) => {
      sent.push({ path, init });
      return reply(path, sent.length);
    });
  };
  beforeEach(() => { history.replaceState(null, '', '/#key=k1'); takeKey(); });
  afterEach(() => vi.unstubAllGlobals());
  it('交、问、取结果，每次都带口令', async () => {
    serve((p) => (p === '/api/checks' ? json({ id: 'j', status: 'queued' }, 202) : p === '/api/jobs/j' ? json({ id: 'j', status: 'done', key: 'K' }) : json(result('K'))));
    await expect(check(ask('a'), 'drag-1', new AbortController().signal)).resolves.toMatchObject({ key: 'K' });
    expect(sent.map((s) => s.path)).toEqual(['/api/checks', '/api/jobs/j', '/api/checks/K']);
    expect(JSON.parse(sent[0].init.body as string)).toMatchObject({ step: '1', lane: 'drag-1' });
    for (const s of sent) expect((s.init.headers as Record<string, string>)['X-Pac-Key']).toBe('k1');
  });
  it('缺的自己就知道：不交，也绝不带报告回来；是前面的步缺，就照查，缺的一起带上', async () => {
    const lack = (step: string) => ({ step, need: 'fit', text: '没说' });
    const now = new AbortController().signal;
    serve((p) => json(p === '/api/checks' ? { id: 'j', status: 'done', key: 'K' } : result('K')));
    const own = { ...ask('a'), lacks: [lack('1')] };
    await expect(check(own, 'l', now)).resolves.toMatchObject({ report: null, missing: [lack('1')] });
    await expect(look(own, now)).resolves.toMatchObject({ missing: [lack('1')] });
    expect(sent).toHaveLength(0);
    await expect(check({ ...ask('a'), lacks: [lack('0')] }, 'l', now)).resolves.toMatchObject({ key: 'K', missing: [lack('0')] });
    expect(JSON.parse(sent[0].init.body as string).lacks).toBeUndefined();
  });
  it('排着队被顶掉、可还要的，再排一次', async () => {
    let n = 0;
    serve((p) => json(p === '/api/checks' ? (n++ ? { id: 'j', status: 'done', key: 'K' } : { id: 'j', status: 'cancelled' }) : result('K')));
    await expect(check(ask('a'), 'l', new AbortController().signal)).resolves.toMatchObject({ key: 'K' });
    expect(n).toBe(2);
  });
  it('半路不要了，叫它停下', async () => {
    serve((p) => json(p.endsWith('/cancel') ? {} : { id: 'j', status: 'running' }));
    const stop = new AbortController();
    const going = check(ask('a'), 'l', stop.signal);
    await tick();
    stop.abort();
    await expect(going).rejects.toMatchObject({ name: 'AbortError' });
    expect(sent.at(-1)!.path).toBe('/api/jobs/j/cancel');
  });
  it('口令不对、说不行、别的步的结果，都不当成有结果', async () => {
    const now = new AbortController().signal;
    serve(() => json({ error: '口令不对' }, 401));
    await expect(check(ask('a'), 'l', now)).rejects.toMatchObject({ kind: 'key' });
    serve(() => json({ error: '不是刚体' }, 400));
    await expect(check(ask('a'), 'l', now)).rejects.toMatchObject({ kind: 'refused', message: '不是刚体' });
    serve((p) => json(p === '/api/checks' ? { id: 'j', status: 'done', key: 'K' } : { ...result('K'), step: '2' }));
    await expect(check(ask('a'), 'l', now)).rejects.toMatchObject({ kind: 'refused' });
    serve((p) => json(p === '/api/checks' ? { id: 'j', status: 'failed', error: '超过 120 秒' } : {}));
    await expect(check(ask('a'), 'l', now)).rejects.toMatchObject({ kind: 'refused', message: '超过 120 秒' });
  });
});
it('放上去时选的斜方向，改成压进去就不算了：方向按轴猜，标的也是猜的', () => {
  const t = record(pinInto(fresh(), PALM, palmHole));
  const a = palmHole.axis.dir;
  const dir: Vec3 = Math.abs(a[2]) > 0.9 ? [1, 0, 0] : [-a[1], a[0], 0];
  const way = (action: 'insert' | 'place') => askFor(say(t, 1, { action, dir }), 1, parts, new Sent()).table.steps[1].from.way;
  expect([way('insert'), way('place')]).toEqual(['guess', 'person']);
});
it('螺丝对进沉孔、穿过底下的小孔：是压进去，不当成放上去', () => {
  const [HORN, SCREW] = ['夹爪舵盘（短单臂，不剪）', '舵盘中心螺丝'].map(idOf);
  const f = (id: string, k: string) => parts.find((p) => p.id === id)!.features.features.find((x) => x.id === k) as Round;
  const sunk = { instance: HORN, feature: onTable(HERE, f(HORN, 'h6')), side: 1 as const };
  const t = record(setDepth(snapTo(fresh(), SCREW, f(SCREW, 's2'), sunk, true), 6));
  // 头也算粗细，和引擎一样：沉孔装得下头，算进去了
  expect(throughOf(t, t.steps[0]).map((h) => h.feature)).toContain('h5');
  const a = askFor(t, 1, parts, new Sent());
  expect(a.lacks ?? a.table.steps[1].action).not.toBe('place');
});

describe('查一段动作', () => {
  afterEach(() => vi.unstubAllGlobals());
  const asked = { table: { schema: 'pac.table/1' as const, name: '动起来' }, motion: { schema: 'pac.motion/1' as const, name: '动作 1', rows: [] } };
  const serve = (report: unknown) => {
    history.replaceState(null, '', '/#key=k');
    takeKey();
    const fake = new FakeService({ move: () => report });
    vi.stubGlobal('fetch', async (url: string, init: any = {}) => {
      const { status, body } = fake.handle(init.method ?? 'GET', url, init.headers['X-Pac-Key'], init.body ?? '');
      return new Response(JSON.stringify(body), { status });
    });
    return fake;
  };
  it('交台面和动作，取回整份报告', async () => {
    const report = { schema: 'pac.motion-report/1', name: '动作 1', seconds: 0, complete: true, items: [] };
    const fake = serve(report);
    expect(await checkMove(asked, 'move-1', new AbortController().signal)).toEqual(report);
    expect(fake.moved).toEqual([{ ...asked, lane: 'move-1' }]);
  });
  it('看不懂的报告不拿来用', async () => {
    serve({ schema: 'pac.motion-report/9', items: [] });
    await expect(checkMove(asked, 'move-1', new AbortController().signal)).rejects.toMatchObject({ kind: 'refused' });
  });
});
