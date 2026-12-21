import { describe, expect, it } from 'vitest';
import { comparePath, parseRoute, reportPath } from '../src/route';

describe('地址', () => {
  it('入口、一份报告、带问题号、对比', () => {
    expect(parseRoute('/')).toEqual({ page: 'home' });
    expect(parseRoute('/r/de8b8d139e55')).toEqual({ page: 'report', id: 'de8b8d139e55', issue: null });
    expect(parseRoute('/r/de8b8d139e55', '#14c.removal')).toEqual({ page: 'report', id: 'de8b8d139e55', issue: '14c.removal' });
    expect(parseRoute('/r/aaaaaa..bbbbbb')).toEqual({ page: 'compare', left: 'aaaaaa', right: 'bbbbbb', issue: null });
  });
  it('写出去的再读回来一样', () => {
    const [p, h] = reportPath('abc123', '14c.removal').split('#');
    expect(parseRoute(p, `#${h}`)).toEqual({ page: 'report', id: 'abc123', issue: '14c.removal' });
    expect(parseRoute(comparePath('abc123', 'def456'))).toMatchObject({ left: 'abc123', right: 'def456' });
  });
  it.each(['/x', '/r/', '/r/a/b', '/r/a..', '/r/..b', '/r/a..b..c', '/r/%E0%A4%A'])('看不懂的地址 %s：说打不开，不猜', (p) => {
    expect(parseRoute(p).page).toBe('unknown');
  });
});
