// 假的本机检查程序，照 docs/serve-check.md 的格式回话。结果的内容抄自第 14 步的真报告，只把编号换成拼装页交来的；不代表真的查过。
import fs from 'node:fs';
import path from 'node:path';

const dir = path.join(import.meta.dirname, '../public/reports/r-c4f0b966ee4b5eb9');
const real = JSON.parse(fs.readFileSync(path.join(dir, 'report.json'), 'utf8'));
const read = JSON.parse(fs.readFileSync(path.join(dir, 'assembly.json'), 'utf8'));

export interface FakeOptions {
  /** 查一步要几毫秒 */
  slow?: number;
  /** 引擎按间隙猜得出哪几种 */
  suggest?: string | null;
  /** 猜的方向走不通时，另外走得通的 */
  other?: number[];
  /** 每条结果一律是这个 */
  all?: 'pass' | null;
}
export class FakeService {
  o: FakeOptions;
  asked: any[] = [];
  cancelled: string[] = [];
  #jobs = new Map<string, { body: any; at: number; stop: boolean }>();
  constructor(o: FakeOptions = {}) {
    this.o = o;
  }

  handle(method: string, url: string, key: string | null, text: string): { status: number; body: unknown } {
    if (key !== 'k') return { status: 401, body: { error: '口令不对' } };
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
    const job = /^\/api\/jobs\/(\w+)(\/cancel)?$/.exec(url);
    if (job) {
      const j = this.#jobs.get(job[1]);
      if (!j) return { status: 404, body: { error: '没有这个任务' } };
      if (job[2]) {
        this.cancelled.push(job[1]);
        j.stop = true;
      }
      return { status: 200, body: { id: job[1], key: job[1], status: j.stop ? 'cancelled' : Date.now() - j.at < (this.o.slow ?? 0) ? 'running' : 'done' } };
    }
    const got = /^\/api\/checks\/(\w+)$/.exec(url);
    const j = got && this.#jobs.get(got[1]);
    return j ? { status: 200, body: this.#result(got![1], j.body) } : { status: 404, body: { error: '没有这个结果' } };
  }

  /** 引擎找到的孔和还缺的松紧。填上了的不再猜 */
  #look({ table, step }: any) {
    const s = table.steps.find((x: any) => x.id === step);
    const base = table.steps[0].installed[0];
    const placed = table.steps.filter((x: any) => x.action === 'place' && Number(x.id) < Number(step)).map((x: any) => x.part);
    const holes = s.action === 'insert' ? [{ instance: base, feature: 'h2', certain: true, drawn_diameter: 2, secured: true }, ...placed.map((id: string) => ({ instance: id, feature: 'h1', certain: true, drawn_diameter: 2.1, secured: false }))]
      .map((h) => ({ ...h, fit: s.fits[`${h.instance}/${h.feature}`] ?? null, held: !!s.hold?.includes(h.instance) }))
      .map((h) => ({ ...h, suggest: !h.fit && this.o.suggest ? { fit: this.o.suggest, text: '' } : null })) : [];
    const missing = holes.filter((h) => !h.fit).map((h) => ({ step, need: 'fit', instance: h.instance, feature: h.feature, text: `${h.instance} 的孔没说松紧` }));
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
