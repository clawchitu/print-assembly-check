import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';
import { buildModel } from '../src/model/model';
import { matching } from '../src/pages/source';
import { IssueList } from '../src/ui/IssueList';
import { StatusMark } from '../src/ui/StatusMark';
import { agreedText } from '../src/model/requirements';
import { Agreed, Verdict } from '../src/ui/Verdict';
import { DESIGN, design, designBundle } from './fixtures';

afterEach(cleanup);

describe('状态记号', () => {
  it('不认识的记号画成未查，不会画成通过', () => {
    const { container } = render(<StatusMark mark={'whatever' as never} />);
    expect(container.querySelector('[stroke-dasharray]')).toBeTruthy();
    expect(container.innerHTML).not.toContain('--good');
  });
});

describe('结论和问题卡', () => {
  it.each(DESIGN)('%s：能画出来，数对得上，没有内部编号，也没有「全部通过」', (name) => {
    const m = design(name);
    const { container } = render(
      <>
        <Verdict model={m} step={14} />
        <IssueList model={m} step={14} openId={m.issues.find((i) => i.status === 'fail')?.id ?? null} onOpen={() => {}} onGroup={() => {}} />
        <Agreed model={m} />
      </>,
    );
    const t = container.textContent!;
    expect(t).toContain(`没查的 ${m.bundle.report.counts!.unchecked} 项`);
    expect(t).toContain(`没问题的 ${m.bundle.report.counts!.pass} 项`);
    expect(t).toContain(name === 'legacy_v1' ? '一共几步没写' : '其余 27 步都没查');
    expect(t).toContain(agreedText(m));
    expect(t).not.toContain('全部通过');
    expect(t).not.toMatch(/link_a|palm|servo_gr|pin_al|14[abc]|\.step|undefined|NaN/);
  });

  it('缺销径那份：8 条未查各有原因，画出来的勾只有「通过」那一组的', () => {
    const { container } = render(<IssueList model={design('missing_pin_diameter')} step={14} openId={null} onOpen={() => {}} onGroup={() => {}} />);
    const rows = container.querySelectorAll('.unchecked-row');
    // 原因一样的合成一行，条数加起来还是 8
    expect([...rows].map((r) => Number(/(\d+) 条$/.exec(r.textContent!)?.[1] ?? 1)).reduce((a, b) => a + b)).toBe(8);
    for (const r of rows) {
      expect(r.querySelector('[data-mark="unchecked"]')).toBeTruthy();
      expect(r.textContent).toContain('为什么没查：');
    }
    expect(container.querySelectorAll('[data-mark="pass"]')).toHaveLength(1);
  });

  it('全查过又都通过时，也不替没查的步骤说话', () => {
    const b = structuredClone(designBundle('original'));
    for (const i of b.report.items) i.status = 'pass';
    render(<Verdict model={buildModel(b)} step={14} />);
    expect(screen.getByText(/其余 27 步都没查/)).toBeTruthy();
  });

  it('点标题展开、收起', () => {
    const m = design('original');
    const got: (string | null)[] = [];
    render(<IssueList model={m} step={14} openId="14b.locating" onOpen={(i) => got.push(i?.id ?? null)} onGroup={() => {}} />);
    fireEvent.click(screen.getByRole('button', { name: /拆不出.*反向顶出/ }));
    fireEvent.click(screen.getByRole('button', { name: /难装.*定位/ }));
    expect(got).toEqual(['14c.removal', null]);
  });
});

it('模型和报告不是同一版：一个都不画', () => {
  const { report, meshes } = designBundle('original');
  expect(Object.keys(matching(report, meshes))).toHaveLength(9);
  expect(matching(report, { ...meshes, palm: { file: 'x.glb', step: '000000000000' } })).toEqual({});
});
