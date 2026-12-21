// 报告编号用引擎给的 report_id（内容的指纹，见 docs/report-format.md）。
// 放进网页前只去掉不算进编号的本机信息；算进编号的一个字都不动，不然编号就对不上内容了。

// 绝对路径、家目录、Windows 盘符。只先去掉网址的「https://域名」，后面的照查：
// 宁可误拦一个 https://x.com/home/ 这样的网址，也不放过紧跟在网址后面的本机路径。
const URL = /https?:\/\/[\w.-]+/g;
const LOCAL_PATH = /(?<![\w.])(\/(Users|home|private|tmp|var|root|Volumes|opt|mnt|media|etc|srv|usr)\/|~\/|[A-Za-z]:[\\/])/;
const strings = (v) => (typeof v === 'string' ? [v] : v && typeof v === 'object' ? Object.values(v).flatMap(strings) : []);

/** 去掉只在出报告那台机器上有意义的内容。 */
export function sanitize(report) {
  const out = structuredClone(report);
  if (out.package) delete out.package.folder;
  if (Array.isArray(out.images)) out.images = out.images.map((p) => String(p).split(/[\\/]/).pop());
  const leak = strings(out).find((t) => LOCAL_PATH.test(t.replace(URL, '')));
  if (leak) throw new Error(`报告里还有本机路径：${leak.slice(0, 120)}`);
  return out;
}

export function reportId(report) {
  if (report.schema !== 'pac.report/2') throw new Error(`只认 pac.report/2 的报告，这份是 ${report.schema}。用新版引擎重查一遍。`);
  if (!/^r-[0-9a-f]{16}$/.test(report.report_id)) throw new Error('报告里没有编号，或编号的写法不对。');
  return report.report_id;
}
