// 网站换新版：旧页面自己刷新一次，不会一直刷。
import { afterEach, expect, it, vi } from 'vitest';
import { freshen } from '../src/freshen';

afterEach(() => { vi.restoreAllMocks(); sessionStorage.clear(); });
const miss = (version: string) => {
  const reload = vi.fn();
  const e = new Event('vite:preloadError', { cancelable: true });
  freshen(e, version, reload);
  expect(e.defaultPrevented).toBe(reload.mock.calls.length === 1);
  return reload.mock.calls.length;
};
it('缺了刷一次；同一版还缺就不刷；又换一版再刷', () => {
  expect([miss('甲'), miss('甲'), miss('乙')]).toEqual([1, 0, 1]);
});
it('存不了东西、断着网：不刷', () => {
  vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(false);
  expect(miss('甲')).toBe(0);
  vi.restoreAllMocks();
  vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => { throw new Error('no'); });
  expect(miss('甲')).toBe(0);
});
