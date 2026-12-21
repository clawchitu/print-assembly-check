import { type Action, MARK_LABEL } from '../model/model';
import { StatusMark } from './StatusMark';

export function ActionTabs({ actions, value, onPick }: { actions: Action[]; value: number; onPick: (n: number) => void }) {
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
    <div className="tabs" role="tablist" aria-label="这一步的几个动作" onKeyDown={key}>
      {actions.map((a) => (
        <button key={a.n} role="tab" aria-selected={a.n === value} tabIndex={a.n === value ? 0 : -1} onClick={() => onPick(a.n)}>
          <StatusMark mark={a.mark} />
          动作 {a.n}
          <span className="sr-only">{MARK_LABEL[a.mark]}</span>
        </button>
      ))}
    </div>
  );
}
