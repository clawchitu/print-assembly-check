import fs from 'node:fs';
import path from 'node:path';
import type { RawCompare } from '../src/model/compare';
import { type Model, buildModel } from '../src/model/model';
import type { Bundle, RawReport } from '../src/model/types';

const here = path.resolve(import.meta.dirname);
const read = (f: string) => JSON.parse(fs.readFileSync(f, 'utf8'));
const REPORTS = path.join(here, '../public/reports');

export const samples: { id: string; name: string }[] = read(path.join(REPORTS, 'samples.json'));
export const sampleBundle = (name: string): Bundle => {
  const s = samples.find((x) => x.name === name)!;
  const dir = path.join(REPORTS, s.id);
  return { id: s.id, report: read(`${dir}/report.json`), assembly: read(`${dir}/assembly.json`), meshes: read(`${dir}/meshes.json`), version: s };
};
export const sample = (name: string) => buildModel(sampleBundle(name));

/** 13 份真报告：第 14 步原样、8 种改法、没写完整计划的旧写法，和要求确认过之后的三种情况，由 tools/export_samples.py 跑出来 */
export const DESIGN = fs.readdirSync(path.join(here, 'reports')).map((f) => f.replace('.json', ''));
export const designReport = (name: string): RawReport => read(path.join(here, 'reports', `${name}.json`));
export function designBundle(name: string): Bundle {
  const base = sampleBundle(name.endsWith('fix_slip_boss') ? '试改 A' : name.includes('clip') || name.includes('blocker') ? '试改 B' : '原样');
  return { ...base, id: name, report: designReport(name) };
}
/** 按引擎写法改一步的结论；没有这一步就加上 */
export function conclude(b: Bundle, n: number, conclusion: string, actions: string[] = []): void {
  const rows = b.report.plan!.steps;
  const at = rows.find((r) => Number(r.id) === n);
  if (at) Object.assign(at, { conclusion, reason: null, actions: at.actions?.length ? at.actions : actions });
}
export const design = (name: string) => buildModel(designBundle(name));

/** 引擎对比公开样例的结果 */
export const sampleCompare = (a: string, b: string): RawCompare => {
  const id = (n: string) => samples.find((s) => s.name === n)!.id;
  return read(path.join(REPORTS, 'compare', `${id(a)}_${id(b)}.json`));
};
/** 引擎对比 tests/reports 里两份的结果，文件叫 <旧>..<新>.json */
export const designCompare = (a: string, b: string): RawCompare => read(path.join(here, 'compare', `${a}..${b}.json`));
/** 手改过的报告没有引擎结果，按状态拼一份，只用来看页面画得对不对 */
export function stubCompare(l: Model, r: Model, extra: Partial<RawCompare> = {}): RawCompare {
  const gone: string[] = [];
  const out: any = { base: l.id, head: r.id, comparable: true, coverage_change: { dropped_steps: [], dropped_items: gone }, new: [], still: [], resolved: [], unchecked: [], always_pass: [] };
  for (const id of new Set([...r.issues, ...l.issues].map((i) => i.id))) {
    const [a, b] = [l, r].map((m) => m.issues.find((i) => i.id === id)?.status);
    const g = b === 'fail' ? (a === 'fail' ? 'still' : 'new') : b === 'pass' && a === 'fail' ? 'resolved' : b === 'pass' && a === 'pass' ? 'always_pass' : 'unchecked';
    const marks = [g === 'new' && a !== 'pass' && 'was_unchecked', g === 'unchecked' && (a === 'pass' ? 'regressed' : a === 'fail' ? 'lost' : b === 'pass' && 'no_baseline'), !b && 'dropped'].filter(Boolean);
    if (!b) gone.push(id);
    out[g].push({ id, marks, requirements: [] });
  }
  out.stop = !!(out.new.length || gone.length || out.unchecked.some((p: any) => p.marks.includes('regressed') || p.marks.includes('lost')));
  return { ...out, ...extra };
}
