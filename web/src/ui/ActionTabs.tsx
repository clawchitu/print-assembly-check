import { useEffect, useRef } from 'react';
import { type Action, ITEM_LABEL, MARK_LABEL } from '../model/model';
import { StatusMark } from './StatusMark';

export function ActionTabs({ actions, value, onPick }: { actions: Action[]; value: number; onPick: (n: number) => void }) {
  const box = useRef<HTMLDivElement>(null);
  // 动作多的时候这一排要左右滑，选中的那个别留在外面
  useEffect(() => {
    const el = box.current?.querySelector<HTMLElement>('[aria-selected="true"]');
    if (el) box.current!.scrollLeft = el.offsetLeft - (box.current!.clientWidth - el.offsetWidth) / 2;
  }, [value, actions.length]);
  if (actions.length < 2) return null;
  const key = (e: React.KeyboardEvent) => {
    const d = e.key === 'ArrowRight' ? 1 : e.key === 'ArrowLeft' ? -1 : 0;
    if (!d) return;
    const at = actions.findIndex((a) => a.n === value);
    const next = actions[(at + d + actions.length) % actions.length];
    e.preventDefault();
    onPick(next.n);
    (e.currentTarget.children[actions.indexOf(next)] as HTMLElement).focus();
  };
  return (
    <div ref={box} className="tabs" role="tablist" aria-label="这一步的几个动作" onKeyDown={key}>
      {actions.map((a) => (
        <button key={a.n} role="tab" aria-selected={a.n === value} tabIndex={a.n === value ? 0 : -1} onClick={() => onPick(a.n)}>
          <StatusMark mark={a.mark} />
          动作 {a.n}
          <span className="sr-only">{a.mark === 'pass' ? ITEM_LABEL.pass : MARK_LABEL[a.mark]}</span>
        </button>
      ))}
    </div>
  );
}
