// 把引擎对比两份报告的结果放进网页，对比页照着它显示，不自己比。
//
//   pac compare <旧编号> <新编号> --json > compare.json      # 有要人看的，退出码是 1，不是出错
//   npm run add-compare -- compare.json [更多对比……]
//
// 两份报告都要先用 add-report 放进来。不能比的也放：页面要分得清「不能比」和「还没比」。
import fs from 'node:fs';
import path from 'node:path';
import { noLocalPath, parseReport } from './report-id.mjs';

const REPORTS = path.resolve(import.meta.dirname, '../public/reports');
const files = process.argv.slice(2);
if (!files.length) {
  console.error('用法：npm run add-compare -- <pac compare --json 的结果>……');
  process.exit(2);
}
for (const file of files) {
  const c = parseReport(fs.readFileSync(file, 'utf8'));
  for (const id of [c.base, c.head]) {
    if (!/^r-[0-9a-f]{16}$/.test(id)) throw new Error(`${file}：不是 pac compare --json 的结果。`);
    if (!fs.existsSync(path.join(REPORTS, id, 'report.json'))) throw new Error(`${file}：报告 ${id} 还没放进来，先用 add-report。`);
  }
  if (typeof c.comparable !== 'boolean') throw new Error(`${file}：不是 pac compare --json 的结果。`);
  noLocalPath(c);
  // 文件名照结果里写的编号，不看给的文件叫什么
  const out = path.join(REPORTS, 'compare', `${c.base}_${c.head}.json`);
  fs.mkdirSync(path.dirname(out), { recursive: true });
  fs.writeFileSync(out, `${JSON.stringify(c, null, 1)}\n`);
  console.log(`打开 /r/${c.base}..${c.head}`);
}
