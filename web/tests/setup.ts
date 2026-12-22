import { afterEach } from 'vitest';
import { forgetSaved } from '../src/assemble/saved';
import { forget } from '../src/ui/useKept';

// 每条测试都是新开的一页
afterEach(() => {
  forget();
  forgetSaved();
});

// jsdom 没有的两样，页面要用它量大小和看窗口宽窄
if (typeof window !== 'undefined') {
  globalThis.ResizeObserver ??= class {
    observe() {}
    unobserve() {}
    disconnect() {}
  };
  window.matchMedia ??= (media: string) => ({ media, matches: false, addEventListener() {}, removeEventListener() {} }) as unknown as MediaQueryList;
}
