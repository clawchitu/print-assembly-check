import type { Mark } from '../model/model';

/**
 * 状态记号，全站只有这一处。形状各不一样，不靠颜色分：
 * 实心叉 = 装不上，空心叉 = 留不住 / 难装 / 拆不出，三角里一个叹号 = 余量小，虚线空心圈 = 未查，实心勾 = 通过。
 * 旁边一定要有字，所以记号本身对读屏隐藏。
 */
export function StatusMark({ mark, size = 16 }: { mark: Mark; size?: number }) {
  return (
    <svg viewBox="0 0 20 20" width={size} height={size} fill="none" strokeLinecap="round" aria-hidden="true" data-mark={mark}>
      {shape(mark)}
    </svg>
  );
}

function shape(mark: Mark) {
  switch (mark) {
    case 'pass':
      return (
        <>
          <circle cx="10" cy="10" r="9" fill="var(--good)" />
          <path d="M5.8 10.3l2.8 2.8 5.6-5.8" stroke="var(--on-solid)" strokeWidth="2" strokeLinejoin="round" />
        </>
      );
    case 'cannot_assemble':
    case 'mismatch':
    case 'other':
    case 'fail':
      return (
        <>
          <circle cx="10" cy="10" r="9" fill="var(--bad)" />
          <path d="M6.6 6.6l6.8 6.8M13.4 6.6l-6.8 6.8" stroke="var(--on-solid)" strokeWidth="2" />
        </>
      );
    case 'loose':
    case 'hard':
    case 'cannot_remove':
      return (
        <>
          <circle cx="10" cy="10" r="8.1" fill="var(--surface)" stroke="var(--bad)" strokeWidth="1.8" />
          <path d="M7 7l6 6M13 7l-6 6" stroke="var(--bad)" strokeWidth="1.9" />
        </>
      );
    case 'low_margin':
      return (
        <>
          <path d="M10 2.6l8 14.2H2z" fill="var(--surface)" stroke="var(--slight)" strokeWidth="1.7" strokeLinejoin="round" />
          <path d="M10 8v4" stroke="var(--slight)" strokeWidth="1.8" />
          <circle cx="10" cy="14.4" r="1" fill="var(--slight)" />
        </>
      );
    // 剩下的都画成未查，宁可少说也不多说
    default:
      return <circle cx="10" cy="10" r="8.2" stroke="var(--muted)" strokeWidth="1.6" strokeDasharray="2.6 2.2" strokeLinecap="butt" />;
  }
}
