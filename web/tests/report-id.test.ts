import fs from 'node:fs';
import path from 'node:path';
import { describe, expect, it } from 'vitest';
// @ts-expect-error 纯 JS 的命令行工具，没有类型
import { reportId, sanitize } from '../tools/report-id.mjs';
import { designReport, sampleBundle, samples } from './fixtures';

describe('报告编号', () => {
  it('规则钉死：改了这个值，旧链接就全断了', () => {
    expect(reportId(designReport('original'))).toBe('367377fa15ce');
  });
  it('和生成时间、本机路径、键的顺序无关；内容变了就变', () => {
    const a = designReport('original') as any;
    const b = Object.fromEntries(Object.entries({ ...a, generated_at: 'x', files: { report: '/Users/a/r.json' } }).reverse());
    expect(reportId(b)).toBe(reportId(a));
    expect(reportId({ ...a, overall: 'pass' })).not.toBe(reportId(a));
  });
  it('还有本机路径就报错，不放行', () => {
    expect(() => sanitize({ notes: ['见 /Users/someone/a.step'] })).toThrow('本机路径');
    for (const p of ['C:\\work\\a.step', 'D:/cad/a.step', '/Volumes/work/a.step', '/opt/x/a', '/mnt/a', '~/cad/a.step', '（/home/x/a.step）', '源文件:/Users/a/b.step']) {
      expect(() => sanitize({ notes: [p] }), p).toThrow('本机路径');
    }
    expect(() => sanitize({ notes: ['https://github.com/a/home/b', '1/2', '护板/顶板'] })).not.toThrow();
  });
  it('公开样例的编号对得上内容，文件里没有本机路径', () => {
    for (const s of samples) {
      const { report } = sampleBundle(s.name);
      expect(report.report_id).toBe(s.id);
      const { report_id: _id, ...content } = report as any;
      expect(reportId(content)).toBe(s.id);
    }
    const root = path.resolve(import.meta.dirname, '../public/reports');
    for (const f of fs.readdirSync(root, { recursive: true }) as string[]) {
      if (f.endsWith('.json')) expect(fs.readFileSync(path.join(root, f), 'utf8')).not.toMatch(/\/Users\/|\/home\/|[A-Z]:\\/);
    }
  });
});
