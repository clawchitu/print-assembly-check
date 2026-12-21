// 报告编号的算法。改这里 = 旧链接全部失效，所以规则写死，并由测试钉住。
//
// 引擎还没有给报告编号，先用内容算一个：去掉本机路径和生成时间，键排序，取 sha256 前 12 位。
// 引擎给了 report_id 以后直接用它的。
import { createHash } from 'node:crypto';

// 绝对路径、家目录、Windows 盘符。只先去掉网址的「https://域名」，后面的照查：
// 宁可误拦一个 https://x.com/home/ 这样的网址，也不放过紧跟在网址后面的本机路径。
const URL = /https?:\/\/[\w.-]+/g;
const LOCAL_PATH = /(?<![\w.])(\/(Users|home|private|tmp|var|root|Volumes|opt|mnt|media|etc|srv|usr)\/|~\/|[A-Za-z]:[\\/])/;
const strings = (v) => (typeof v === 'string' ? [v] : v && typeof v === 'object' ? Object.values(v).flatMap(strings) : []);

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
  const leak = strings(out).find((t) => LOCAL_PATH.test(t.replace(URL, '')));
  if (leak) throw new Error(`报告里还有本机路径：${leak.slice(0, 120)}`);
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
