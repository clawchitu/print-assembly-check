// 假的本机检查程序，照 docs/serve-check.md 的格式回话。结果的内容抄自第 14 步的真报告，只把编号换成拼装页交来的；不代表真的查过。
import fs from 'node:fs';
import path from 'node:path';
import samples from '../public/reports/samples.json';
import { zip } from './zip';

const dir = path.join(import.meta.dirname, '../public/reports', samples.find((s) => s.name === '试改 A')!.id);
const real = JSON.parse(fs.readFileSync(path.join(dir, 'report.json'), 'utf8'));
const read = JSON.parse(fs.readFileSync(path.join(dir, 'assembly.json'), 'utf8'));

const WHEN = '2026-12-22T14:05:00';
export interface FakeOptions {
  /** 查一步要几毫秒 */
  slow?: number;
  /** 引擎按间隙猜得出哪几种 */
  suggest?: string | null;
  /** 底座的那个孔认不准：没点名就只列出来，等人说是不是穿过它。must：不说清整步没法查 */
  vague?: 'must' | 'extra';
  /** 猜的方向走不通时，另外走得通的 */
  other?: number[];
  /** 每条结果一律是这个 */
  all?: 'pass' | null;
  /** 平常的端口被占了，换了一个 */
  moved?: boolean;
  /** 查一段动作，回什么报告 */
  move?: (asked: any) => unknown;
  /** 传上来的文件叫什么 → 读出来是什么；字符串是用不了的原因 */
  /** 这几个文件还没读完 */
  reading?: string[];
  /** 装配包整套查：几步、查出来的是哪份样例报告；没有就是没查成的原因 */
  whole?: { steps?: number | null; actions?: number; report?: { report: any; assembly: any }; error?: string; refuse?: string; broken?: boolean };
  files?: Record<string, { sha256: string; features: unknown; mesh: Uint8Array } | string>;
}
export class FakeService {
  o: FakeOptions;
  asked: any[] = [];
  /** 交来的动作 */
  moved: any[] = [];
  cancelled: string[] = [];
  sent = 0;
  sampled = 0;
  #files = new Map<string, string>();
  #shaOf(name: string) {
    const f = this.o.files![name];
    // 存过的台面里，文件名就是指纹
    return typeof f === 'string' ? 'bad0' : f?.sha256 ?? name.replace('.step', '');
  }
  #jobs = new Map<string, { body: any; at: number; stop: boolean }>();
  constructor(o: FakeOptions = {}) {
    this.o = o;
  }

  /** 交来的装配包原文，第几个就是它的编号 */
  wholes: { assembly: string; agreed?: string }[] = [];
  handle(method: string, url: string, key: string | null, text: string): { status: number; body: unknown } {
    if (key !== 'k') return { status: 401, body: { error: '口令不对' } };
    if (url === '/api/state') return { status: 200, body: { max_bytes: 1000, moved: this.o.moved ?? false } };
    if (method === 'POST' && url === '/api/benches') {
      const { bench, files } = JSON.parse(text);
      if (files.some((f: string) => !Object.keys(this.o.files ?? {}).some((n) => this.#shaOf(n) === f))) return { status: 409, body: { error: '有零件文件找不到了' } };
      return { status: 200, body: zip({ 'bench.json': JSON.stringify(bench), ...Object.fromEntries(files.map((f: string) => [`parts/${f}.step`, f])) }) };
    }
    if (method === 'POST' && url.startsWith('/api/parts?name=')) {
      const id = `p${++this.sent}`;
      this.#files.set(id, decodeURIComponent(url.split('=')[1]));
      return { status: 202, body: { id, status: 'queued' } };
    }
    if (this.#files.has(url.slice('/api/jobs/'.length))) return { status: 200, body: { id: url.slice(10), status: this.o.reading?.includes(this.#files.get(url.slice(10))!) ? 'running' : 'done', sha256: this.#shaOf(this.#files.get(url.slice(10))!) } };
    const part = /^\/api\/parts\/([0-9a-f]+)(\/mesh\.glb)?$/.exec(url);
    if (part) {
      const [, f] = Object.entries(this.o.files ?? {}).find(([name]) => this.#shaOf(name) === part[1]) ?? [];
      if (!f) return { status: 404, body: { error: '没有这个' } };
      if (typeof f === 'string') return { status: 200, body: { schema: 'pac.part/1', sha256: part[1], usable: false, problem: f, features: null, mesh: null } };
      return { status: 200, body: part[2] ? f.mesh : { schema: 'pac.part/1', sha256: part[1], usable: true, problem: null, features: f.features, mesh: {} } };
    }
    if (url === '/api/samples/walle_step14') this.sampled++;
    if (url === '/api/samples/walle_step14') return { status: 200, body: { jobs: [{ id: 'part', status: 'done' }], table: {} } };
    if (method === 'POST' && url === '/api/tables') {
      const { table } = JSON.parse(text);
      return { status: 200, body: { steps: Object.fromEntries(table.steps.slice(1).map((x: any) => [x.id, this.#look({ table, step: x.id })])) } };
    }
    if (method === 'POST' && url === '/api/checks') {
      const body = JSON.parse(text);
      for (const j of this.#jobs.values()) if (j.body.lane === body.lane) j.stop = true;
      this.asked.push(body);
      const id = `j${this.asked.length}`;
      this.#jobs.set(id, { body, at: Date.now(), stop: false });
      return { status: 202, body: { id, status: 'queued', key: id } };
    }
    if (method === 'POST' && url === '/api/assemblies') {
      if (this.o.whole?.refuse) return { status: 400, body: { error: this.o.whole.refuse } };
      this.wholes.push(JSON.parse(text));
      return { status: 200, body: this.#about(String(this.wholes.length)) };
    }
    const told = /^\/api\/assemblies\/(\w+)\/not_drawn$/.exec(url);
    if (told) {
      const was = this.wholes[Number(told[1]) - 1];
      const said = JSON.parse(was.assembly);
      this.wholes.push({ ...was, assembly: JSON.stringify({ ...said, not_drawn: { by: 'person', parts: Object.fromEntries(Object.entries<any>(said.parts).map(([id, p]) => [id, p.sha256])), items: JSON.parse(text).items } }) });
      return { status: 200, body: this.#about(String(this.wholes.length)) };
    }
    const whole = /^\/api\/assemblies\/(\w+)(\/check)?$/.exec(url);
    if (whole && !this.wholes[Number(whole[1]) - 1]) return { status: 404, body: { error: '没有这个' } };
    if (whole && this.o.whole?.broken) return { status: 500, body: { error: '磁盘读不了' } };
    if (whole?.[2]) {
      const id = `w${whole[1]}`;
      if (!this.#jobs.has(id) || this.#jobs.get(id)!.stop) this.#jobs.set(id, { body: {}, at: Date.now(), stop: false });
      return { status: 202, body: { id, status: 'queued', kind: 'assembly' } };
    }
    if (whole) return { status: 200, body: this.#about(whole[1]) };
    if (/^\/api\/jobs\/w\d+$/.test(url) && this.o.whole?.error) return { status: 200, body: { id: url.slice(10), status: 'failed', error: this.o.whole.error } };
    if (url.startsWith('/api/reports/')) return url.slice(13) === this.o.whole?.report?.report.report_id ? { status: 200, body: { ...this.o.whole!.report!, checked_at: WHEN, boxes: {} } } : { status: 404, body: { error: '没有这个' } };
    if (method === 'POST' && url === '/api/motions') {
      const body = JSON.parse(text);
      for (const j of this.#jobs.values()) if (j.body.lane === body.lane) j.stop = true;
      this.moved.push(body);
      const id = `m${this.moved.length}`;
      this.#jobs.set(id, { body, at: Date.now(), stop: false });
      return { status: 202, body: { id, status: 'queued', key: id } };
    }
    const move = /^\/api\/motions\/(\w+)$/.exec(url);
    if (move) return { status: 200, body: { schema: 'pac.move/1', key: move[1], engine: 'fake', report: this.o.move?.(this.#jobs.get(move[1])!.body) ?? null } };
    const job = /^\/api\/jobs\/(\w+)(\/cancel)?$/.exec(url);
    if (job) {
      const j = this.#jobs.get(job[1]);
      if (!j) return { status: 404, body: { error: '没有这个任务' } };
      if (job[2]) {
        this.cancelled.push(job[1]);
        j.stop = true;
      }
      return { status: 200, body: { id: job[1], key: job[1], status: j.stop ? 'cancelled' : Date.now() - j.at < (this.o.slow ?? 0) ? 'running' : 'done', ...(job[1].startsWith('w') && { at: 9, of: 28 }) } };
    }
    const got = /^\/api\/checks\/(\w+)$/.exec(url);
    const j = got && this.#jobs.get(got[1]);
    return j ? { status: 200, body: this.#result(got![1], j.body) } : { status: 404, body: { error: '没有这个结果' } };
  }

  #about(n: string) {
    const { steps = 28, actions = 5, report, error } = this.o.whole ?? {};
    const j = this.#jobs.get(`w${n}`);
    const over = j && !j.stop && Date.now() - j.at >= (this.o.slow ?? 0);
    const said = JSON.parse(this.wholes[Number(n) - 1].assembly);
    const parts = Object.fromEntries(Object.entries<any>(said.parts ?? {}).map(([id, p]) => [id, { label: p.label ?? id, sha256: p.sha256 }]));
    return { key: n, parts, not_drawn: said.schema === 'pac.assembly/1' ? null : (said.not_drawn ?? {}), not_drawn_why: said.schema === 'pac.assembly/1' ? '这份装配包是旧格式，先转成新格式' : null, steps, actions, job: j && !j.stop && !over ? `w${n}` : null, result: over && !error && report ? { report_id: report.report.report_id, checked_at: WHEN } : null };
  }

  /** 引擎找到的孔和还缺的松紧。填上了的不再猜 */
  #look({ table, step }: any) {
    const s = table.steps.find((x: any) => x.id === step);
    const base = table.steps[0].installed[0];
    const placed = table.steps.filter((x: any) => x.action === 'place' && Number(x.id) < Number(step)).map((x: any) => x.part);
    const holes = s.action === 'insert' ? [{ instance: base, feature: 'h2', certain: true, drawn_diameter: 2, secured: true }, ...placed.map((id: string) => ({ instance: id, feature: 'h1', certain: true, drawn_diameter: 2.1, secured: false }))]
      .map((h) => ({ ...h, fit: s.fits[`${h.instance}/${h.feature}`] ?? null, held: !!s.hold?.includes(h.instance) }))
      .map((h) => (this.o.vague && h.instance === base ? { ...h, certain: false, named: !!h.fit } : { ...h, named: true }))
      .map((h) => ({ ...h, suggest: h.named && !h.fit && this.o.suggest ? { fit: this.o.suggest, text: '' } : null })) : [];
    const missing = holes.filter((h) => !h.fit && (h.named || this.o.vague === 'must')).map((h) => ({ step, need: h.named ? 'fit' : 'hole', instance: h.instance, feature: h.feature, text: `${h.instance} 的孔没说松紧` }));
    return { missing, holes, after: [] };
  }

  #result(key: string, body: any) {
    const { table, step } = body;
    const s = table.steps.find((x: any) => x.id === step);
    const insert = s.action === 'insert';
    const { missing, holes } = this.#look(body);
    const from = insert ? '14c' : '14a';
    const items = real.items.filter((i: any) => i.step === from).map((i: any) => ({
      ...i, id: i.id.replace(from, step), step, plan_step: step,
      ...(this.o.all && { status: this.o.all, category: null, reason: null, suggestions: [] }),
    }));
    if (missing.some((m) => m.need === 'hole')) return { schema: 'pac.check/1', key, step, engine: 'fake', missing, holes, guessed: [], inputs: [], after: [], other_ways: [], report: null, assembly: null };
    // 认不准、没点名的：找孔未查。点了名的开槽孔：按整圆判不了，也未查
    const vague = holes.filter((h) => !h.certain);
    for (const i of items) if (vague.length && i.id === `${step}.holes`) Object.assign(i, { status: 'unchecked', category: null, summary: '未查', reason: '还有孔没点名', details: { holes: vague.filter((h) => h.named).map((h) => ({ hole: `${h.instance}/${h.feature}`, problems: ['这个孔有缺口，没法按整圆判（只有 328°）'] })) } });
    const old = read.steps.find((x: any) => x.id === from);
    const guessed = table.steps.flatMap((x: any) => Object.entries(x.from ?? {}).filter(([k, v]) => v === 'guess' && (k !== 'hold' || x.hold)).map(([k]) => `steps.${x.id}.${k}`));
    return {
      schema: 'pac.check/1', key, step, engine: 'fake', missing, holes, guessed, inputs: [], after: [],
      other_ways: this.o.other && s.from.way === 'guess' ? [{ dir: this.o.other, text: '另一头' }] : [],
      report: { ...real, step_filter: step, items, actions: {}, plan: { known: true, steps: table.steps.map((x: any) => ({ id: x.id, name: '', actions: [x.id], conclusion: '' })) } },
      assembly: { ...read, steps: table.steps.map((x: any) => (x.id === '0' ? { id: '0', action: 'state', installed: x.installed, title: '' } : { ...old, id: x.id, action: x.action, title: '拼的一步' })) },
    };
  }
}
