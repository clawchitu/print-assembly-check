// 从哪里取报告。组件不直接用它，由页面传数据进去；以后换成接口只改这里。
import type { RawCompare } from '../model/compare';
import { ownReport } from '../assemble/whole';
import { OWN } from '../assemble/service';
import type { Features } from '../assemble/features';
import type { Bundle, MeshMap, RawAssembly, RawReport } from '../model/types';

export interface Sample {
  id: string;
  name: string;
  note?: string;
  /** 资料有错、正在更正的样例，写给看的人的那句话 */
  fixing?: string;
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

export async function getJson<T>(path: string): Promise<T> {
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
  const own = await ownReport(id);
  if (own) {
    const { report, assembly, boxes, checked_at } = own;
    const meshes = Object.fromEntries(Object.entries(assembly.parts).flatMap(([part, p]) => (p.sha256 && boxes[part] ? [[part, { file: OWN + p.sha256, step: p.sha256, box: boxes[part] }]] : [])));
    return { id, report, assembly, meshes: matching(report, meshes), here: checked_at };
  }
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

/** 拼装页的样例零件，tools/export_parts.py 写的 */
export interface SamplePart {
  name: string;
  kind: string;
  mesh: string;
  features: Features;
}
export const loadParts = () => getJson<{ parts: SamplePart[] }>('parts/walle_step14.json').then((x) => x.parts);

/** 两份报告的对比由引擎事先做好放进来（见 README）。没有就是 null，页面不自己比 */
export async function loadCompare(left: string, right: string): Promise<RawCompare | null> {
  if (!isReportId(left) || !isReportId(right)) throw new LoadError('bad_id');
  const c = await getJson<RawCompare>(`reports/compare/${left}_${right}.json`).catch((e) => {
    if (e instanceof LoadError && e.kind === 'not_found') return null;
    throw e;
  });
  if (c && (c.base !== left || c.head !== right || typeof c.comparable !== 'boolean')) throw new LoadError('broken');
  return c;
}

/** 模型要和报告查的是同一版。有一个对不上就都不画：图和结论不是一回事，比没有图更糟。 */
export function matching(report: RawReport, meshes: MeshMap): MeshMap {
  for (const [part, m] of Object.entries(meshes)) {
    const expected = (report.inputs?.[part] as { sha256_expected?: string } | undefined)?.sha256_expected;
    if (m.step && expected && !expected.startsWith(m.step)) return {};
  }
  return meshes;
}
