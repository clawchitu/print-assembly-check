import fs from 'node:fs';
import path from 'node:path';
import { describe, expect, it } from 'vitest';
// @ts-expect-error 纯 JS 的命令行工具，没有类型
import { parseReport, reportId, sanitize } from '../tools/report-id.mjs';
import { DESIGN, sampleBundle, samples } from './fixtures';

const text = (name: string) => fs.readFileSync(path.resolve(import.meta.dirname, 'reports', `${name}.json`), 'utf8');

describe('报告编号', () => {
  it.each(DESIGN)('%s：按引擎的算法重算，和编号对得上', (name) => expect(reportId(parseReport(text(name)))).toMatch(/^r-/));
  it('公开样例也对得上，数字留着原来的写法', () => {
    for (const s of samples) {
      const t = fs.readFileSync(path.resolve(import.meta.dirname, '../public/reports', s.id, 'report.json'), 'utf8');
      expect(reportId(parseReport(t))).toBe(s.id);
    }
  });
  it('改过的不收', () => {
    expect(() => reportId(parseReport(text('original').replace('"status": "fail"', '"status": "pass"')))).toThrow('像是被改过');
  });
  it('用引擎给的编号；旧格式、没有编号的不收', () => {
    const a = parseReport(text('original'));
    expect(reportId(a)).toBe(a.report_id);
    expect(() => reportId({ ...a, schema: 'pac.report/1' })).toThrow('重查一遍');
    expect(() => reportId({ ...a, report_id: 'abc' })).toThrow('编号');
  });
  it('还有本机路径就报错，不放行', () => {
    expect(() => sanitize({ notes: ['见 /Users/someone/a.step'] })).toThrow('本机路径');
    for (const p of ['C:\\work\\a.step', 'D:/cad/a.step', '/Volumes/work/a.step', '/opt/x/a', '/mnt/a', '~/cad/a.step', '（/home/x/a.step）', '源文件:/Users/a/b.step']) {
      expect(() => sanitize({ notes: [p] }), p).toThrow('本机路径');
    }
    expect(() => sanitize({ notes: ['https://github.com/a/home/b', '1/2', '护板/顶板'] })).not.toThrow();
  });
  it('公开样例的编号就是引擎给的，文件里没有本机路径', () => {
    for (const s of samples) {
      const { report } = sampleBundle(s.name);
      expect(report.report_id).toBe(s.id);
    }
    const root = path.resolve(import.meta.dirname, '../public/reports');
    for (const f of fs.readdirSync(root, { recursive: true }) as string[]) {
      if (f.endsWith('.json')) expect(fs.readFileSync(path.join(root, f), 'utf8')).not.toMatch(/\/Users\/|\/home\/|[A-Z]:\\/);
    }
  });
});
