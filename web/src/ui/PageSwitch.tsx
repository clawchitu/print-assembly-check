// 同一张台面的两页：拼装、动起来。
import { assemblePath, go, movePath } from '../route';

export function PageSwitch({ on }: { on: 'assemble' | 'move' }) {
  const to = [['assemble', '拼装', assemblePath()], ['move', '动起来', movePath()]] as const;
  return (
    <nav className="pages" aria-label="两页">
      {to.map(([id, name, path]) => <button key={id} aria-current={id === on ? 'page' : undefined} onClick={() => id !== on && go(path, true)}>{name}</button>)}
    </nav>
  );
}
