// 从哪里取报告。组件不直接用它，由页面传数据进去；以后换成接口只改这里。
import type { Bundle, MeshMap, RawAssembly, RawReport } from '../model/types';

export interface Sample {
  id: string;
  name: string;
  note?: string;
}
export type LoadFail = 'bad_id' | 'not_found' | 'broken' | 'offline';
export class LoadError extends Error {
  constructor(readonly kind: LoadFail) {
    super(kind);
  }
}

const BASE = import.meta.env.BASE_URL;
export const meshUrl = (file: string) => `${BASE}meshes/${file}`;
export const imageUrl = (id: string, file: string) => `${BASE}reports/${id}/${encodeURIComponent(file)}`;
export const isReportId = (id: string) => /^r-[0-9a-f]{16}$/.test(id);

async function getJson<T>(path: string): Promise<T> {
  let r: Response;
  try {
    r = await fetch(BASE + path);
  } catch {
    throw new LoadError('offline');
  }
  // 静态托管会把找不到的地址回退成首页，拿到网页就是没有这份报告
  if (r.status === 404 || r.headers.get('content-type')?.includes('text/html')) throw new LoadError('not_found');
  if (!r.ok) throw new LoadError('offline');
  try {
    return await r.json();
  } catch {
    throw new LoadError('broken');
  }
}

let samples: Promise<Sample[]> | null = null;
export function loadSamples(): Promise<Sample[]> {
  samples ??= getJson<Sample[]>('reports/samples.json').catch((e) => {
    samples = null;
    throw e;
  });
  return samples;
}

export async function loadBundle(id: string): Promise<Bundle> {
  if (!isReportId(id)) throw new LoadError('bad_id');
  const dir = `reports/${id}`;
  const [report, assembly, meshes, list] = await Promise.all([
    getJson<RawReport>(`${dir}/report.json`),
    getJson<RawAssembly>(`${dir}/assembly.json`),
    getJson<MeshMap>(`${dir}/meshes.json`).catch((): MeshMap => ({})),
    loadSamples().catch((): Sample[] => []),
  ]);
  if (!Array.isArray(report?.items) || !report.package || !Array.isArray(assembly?.steps) || !assembly.parts || report.report_id !== id) throw new LoadError('broken');
  return { id, report, assembly, meshes: matching(report, meshes), version: list.find((s) => s.id === id) };
}

/** 模型要和报告查的是同一版。有一个对不上就都不画：图和结论不是一回事，比没有图更糟。 */
export function matching(report: RawReport, meshes: MeshMap): MeshMap {
  for (const [part, m] of Object.entries(meshes)) {
    const expected = (report.inputs?.[part] as { sha256_expected?: string } | undefined)?.sha256_expected;
    if (m.step && expected && !expected.startsWith(m.step)) return {};
  }
  return meshes;
}
