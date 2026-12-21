import fs from 'node:fs';
import path from 'node:path';
import { buildModel } from '../src/model/model';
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

/** 设计定稿时用的 9 份真报告（那一版引擎的输出），验收的数字以它们为准 */
export const DESIGN = fs.readdirSync(path.join(here, 'reports')).map((f) => f.replace('.json', ''));
export const designReport = (name: string): RawReport => read(path.join(here, 'reports', `${name}.json`));
export function designBundle(name: string): Bundle {
  const base = sampleBundle(name === 'fix_slip_boss' ? '试改 A' : name.includes('clip') || name.includes('blocker') ? '试改 B' : '原样');
  return { ...base, id: name, report: designReport(name) };
}
export const design = (name: string) => buildModel(designBundle(name));
