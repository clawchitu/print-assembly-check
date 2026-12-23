import { fireEvent, render, screen } from '@testing-library/react';
import { expect, it } from 'vitest';
import { Menu } from '../src/ui/Menu';
import { place } from '../src/ui/place';

const view = { width: 1350, height: 700 };
const btn = (left: number, top: number, width = 94, height = 36) => ({ left, top, right: left + width, bottom: top + height });

it('菜单左边和按钮对齐；靠右放不下就右边对齐；怎么放都不出窗口', () => {
  expect(place(btn(968, 332), { width: 260, height: 56 }, view)).toEqual({ left: 968, top: 374, width: 260, height: 56 });
  expect(place(btn(1220, 628), { width: 260, height: 56 }, view).left).toBe(1314 - 260);
  for (const w of [340, 390, 1350]) for (const left of [0, 100, 250, 1300]) for (const top of [0, 300, 660]) {
    const p = place(btn(left, top), { width: 420, height: 900 }, { width: w, height: 700 });
    expect(p.left).toBeGreaterThanOrEqual(8);
    expect(p.left + p.width).toBeLessThanOrEqual(w - 8);
    expect(p.top).toBeGreaterThanOrEqual(8);
    expect(p.top + p.height).toBeLessThanOrEqual(692);
  }
});

it('下面放不下就往上开；上下都不够高，挑宽敞的一边，里面滚', () => {
  expect(place(btn(1220, 628), { width: 120, height: 150 }, view)).toMatchObject({ top: 628 - 6 - 150, height: 150 });
  expect(place(btn(20, 200), { width: 120, height: 900 }, view)).toMatchObject({ top: 242, height: 450 });
});

it('面板滚了，菜单跟着按钮；关了就不管了', () => {
  let top = 100;
  render(<div data-testid="panel"><Menu label="文件" value="" items={[{ id: 'a', name: '打开' }]} onPick={() => {}} /></div>);
  const b = screen.getByRole('button', { name: '文件' });
  b.getBoundingClientRect = () => ({ ...btn(20, top), width: 94, height: 36, x: 20, y: top, toJSON: () => '' });
  fireEvent.click(b);
  const list = screen.getByRole('menu');
  expect(list.style.top).toBe('142px');
  top = 60;
  fireEvent.scroll(screen.getByTestId('panel'));
  expect(list.style.top).toBe('102px');
  fireEvent.keyDown(list, { key: 'Escape' });
  expect(screen.queryByRole('menu')).toBeNull();
});
