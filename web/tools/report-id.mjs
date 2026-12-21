// 报告编号的算法。改这里 = 旧链接全部失效，所以规则写死，并由测试钉住。
//
// 引擎还没有给报告编号，先用内容算一个：去掉本机路径和生成时间，键排序，取 sha256 前 12 位。
// 引擎给了 report_id 以后直接用它的。
import { createHash } from 'node:crypto';

const LOCAL_PATH = /(\/(Users|home|private|tmp|var|root)\/|[A-Za-z]:\\\\?)/;

/** 去掉只在出报告那台机器上有意义的内容。 */
export function sanitize(report) {
  const out = structuredClone(report);
  delete out.files;
  if (out.package) {
    delete out.package.root;
    delete out.package.folder;
    if (out.package.source) delete out.package.source.exported_by;
  }
  if (Array.isArray(out.images)) out.images = out.images.map((p) => String(p).split(/[\\/]/).pop());
  const text = JSON.stringify(out);
  const hit = text.match(LOCAL_PATH);
  if (hit) throw new Error(`报告里还有本机路径：…${text.slice(Math.max(0, hit.index - 40), hit.index + 40)}…`);
  return out;
}

const canonical = (v) => {
  if (Array.isArray(v)) return `[${v.map(canonical).join(',')}]`;
  if (v && typeof v === 'object') {
    return `{${Object.keys(v).sort().map((k) => `${JSON.stringify(k)}:${canonical(v[k])}`).join(',')}}`;
  }
  return JSON.stringify(v);
};

export function reportId(report) {
  if (typeof report.report_id === 'string' && /^[A-Za-z0-9_-]{6,64}$/.test(report.report_id)) return report.report_id;
  const { generated_at: _when, ...content } = sanitize(report);
  return createHash('sha256').update(canonical(content)).digest('hex').slice(0, 12);
}
