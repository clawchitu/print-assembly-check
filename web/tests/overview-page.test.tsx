// 整套报告的那一页：先停在总览，点进一步，再回来。
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { buildModel } from '../src/model/model';
import { labelsOf } from '../src/model/scene';
import { Bench } from '../src/pages/Bench';
import { useRoute } from '../src/route';
import { StepTable } from '../src/ui/AllSteps';
import { StepRail } from '../src/ui/StepRail';
import { arm, item } from './arm';

const seen = vi.hoisted(() => ({ props: null as any }));
vi.mock('../src/pages/Stage', () => ({ default: (p: any) => ((seen.props = p), null) }));
const AT = '/r/r-00000000000000aa';
beforeEach(() => {
  vi.spyOn(Element.prototype, 'getBoundingClientRect').mockReturnValue({ width: 1440, height: 900, top: 0, bottom: 900, left: 0, right: 1440 } as DOMRect);
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const model = buildModel(arm([
  item('1b.pin', '1b', '1', 'unchecked', { reason: '孔径是估的', subject: { part: 'screw' } }), item('1b.fits', '1b', '1', 'unchecked', { reason: '孔径是估的', subject: { part: 'screw' } }), item('1b.path', '1b', '1', 'pass'),
  item('2a.path', '2a', '2', 'fail', { category: 'cannot_assemble', summary: '被手臂挡住' }),
  item('5a.path', '5a', '5', 'pass'),
]));
/** 和真的页面一样，问题号从地址来 */
function Page() {
  const r = useRoute();
  return <Bench model={model} issueId={r.page === 'report' ? r.issue : null} samples={[]} />;
}
const open = (hash = '') => {
  history.pushState(null, '', AT + hash);
  render(<Page />);
};
const whole = () => screen.queryByRole('heading', { name: '全部 5 步' }) !== null;
const row = (name: string) => screen.getAllByRole('button', { name: new RegExp(name) }).find((b) => b.closest('.all-steps'))!;
const back = async () => {
  act(() => history.back());
  await waitFor(() => expect(whole()).toBe(true));
};

it('打开停在总览，地址里不带哪一条；链接指着一条的直接到那一条', () => {
  open();
  expect(whole()).toBe(true);
  expect(location.hash).toBe('');
  cleanup();
  open('#2a.path');
  expect(whole()).toBe(false);
  expect(screen.getByRole('heading', { name: /第 2 步　套上去/ })).toBeTruthy();
});

it('点一步到最重的那条，后退回到总览，不离开这份报告', async () => {
  open();
  fireEvent.click(row('套上去'));
  expect(whole()).toBe(false);
  expect(location.hash).toBe('#2a.path');
  await back();
  expect(location.pathname + location.hash).toBe(AT);
});

const details = () => fireEvent.click(screen.getByRole('button', { name: '点开看细节' }));
it('没有不通过的一步：停在没查得最多的那个原因上，后退也回到总览', async () => {
  open();
  fireEvent.click(row('拧螺丝'));
  expect(whole()).toBe(false);
  details();
  expect(screen.getByRole('button', { name: /为什么没查：孔径是估的/ }).getAttribute('aria-expanded')).toBe('true');
  await waitFor(() => expect(seen.props.scene.labels.map((l: any) => l.lines)).toEqual([['螺丝', '没查']]));
  await back();
});

it('「全部步骤」回总览，不越点越厚；换到别的步骤时上一组不留着', async () => {
  open();
  const before = history.length;
  fireEvent.click(row('拧螺丝'));
  fireEvent.click(screen.getByRole('button', { name: '下一步' }));
  expect(screen.queryByText(/孔径是估的/)).toBeNull();
  fireEvent.click(screen.getByRole('button', { name: '全部步骤' }));
  await waitFor(() => expect(whole()).toBe(true));
  fireEvent.click(row('套上去'));
  expect(history.length).toBe(before + 1);
});

it('正看着总览时地址换成某一条，就到那一条', async () => {
  open();
  act(() => { history.pushState(null, '', `${AT}#5a.path`); dispatchEvent(new PopStateEvent('popstate')); });
  await waitFor(() => expect(whole()).toBe(false));
  expect(screen.getByRole('heading', { name: /第 5 步/ })).toBeTruthy();
});

it('点进去的那一步只有一个没查的原因、只有一条：那一条是展开的，地址里带着它', () => {
  const one = buildModel(arm([item('1b.pin', '1b', '1', 'unchecked', { reason: '孔径是估的', subject: { part: 'screw' } }), item('1b.path', '1b', '1', 'pass'), item('5a.path', '5a', '5', 'pass')]));
  history.pushState(null, '', AT);
  render(<Bench model={one} issueId={null} samples={[]} />);
  fireEvent.click(row('拧螺丝'));
  details();
  expect(document.querySelector('.unchecked-head')!.getAttribute('aria-expanded')).toBe('true');
  expect(location.hash).toBe('#1b.pin');
});

it('余量小在步骤轨、总览、3D 牌子上都是轻一档的样子，装不上的不是', async () => {
  const at = { anchors: [{ at: [0, 0, 0], text: '这一边只空 0.20 mm', part: 'screw' }] };
  const both = buildModel(arm([
    item('1b.passage', '1b', '1', 'fail', { category: 'low_margin', summary: '一边只空 0.20 mm', ...at } as any),
    item('2a.path', '2a', '2', 'fail', { category: 'cannot_assemble', summary: '被手臂挡住', ...at } as any),
  ]));
  const red = (i: string) => labelsOf(both, both.issues.find((x) => x.id === i)!).map((l) => l.tone);
  expect(red('1b.passage')).toContain('bad slight');
  expect(red('2a.path')).toContain('bad');
  expect(red('2a.path')).not.toContain('bad slight');
  const { container } = render(<><StepTable model={both} step={null} onStep={() => {}} /><StepRail model={both} step={1} onStep={() => {}} /></>);
  const looks = [...container.querySelectorAll('.bad-text, .cell .bad')].map((e) => [e.textContent, e.classList.contains('slight')]);
  expect(looks).toEqual(expect.arrayContaining([['空隙小', true], ['装不上', false]]));
  expect(looks.filter(([t]) => t === '空隙小').every(([, s]) => s)).toBe(true);
});
