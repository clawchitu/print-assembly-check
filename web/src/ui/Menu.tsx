import { type ReactNode, useEffect, useRef, useState } from 'react';
import { Icon } from './icons';

export interface MenuItem {
  id: string;
  name: string;
  note?: string;
}

/** 自己画的下拉菜单：方向键选，Esc 关，点外面关 */
export function Menu({ label, value, items, onPick }: { label: ReactNode; value: string; items: MenuItem[]; onPick: (id: string) => void }) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const btn = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!open) return;
    const away = (e: PointerEvent) => !box.current!.contains(e.target as Node) && setOpen(false);
    document.addEventListener('pointerdown', away, true);
    (box.current!.querySelector<HTMLElement>('[aria-checked="true"]') ?? box.current!.querySelector<HTMLElement>('[role^="menuitem"]'))?.focus();
    return () => document.removeEventListener('pointerdown', away, true);
  }, [open]);
  const key = (e: React.KeyboardEvent) => {
    if (!open) return;
    const all = [...box.current!.querySelectorAll<HTMLElement>('[role^="menuitem"]')];
    const at = all.indexOf(document.activeElement as HTMLElement);
    if (e.key === 'Escape') {
      setOpen(false);
      btn.current?.focus();
    } else if (e.key === 'ArrowDown') all[(at + 1) % all.length].focus();
    else if (e.key === 'ArrowUp') all[(at - 1 + all.length) % all.length].focus();
    else if (e.key === 'Tab') return setOpen(false);
    else return;
    e.preventDefault();
  };
  return (
    <div className="menu" ref={box} onKeyDown={key}>
      <button ref={btn} className="btn" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen(!open)}>
        {label}
        <Icon name="down" />
      </button>
      {open && (
        <div role="menu" className="menu-list card">
          {items.map((i) => (
            <button key={i.id} role="menuitemradio" aria-checked={i.id === value} tabIndex={-1} onClick={() => { setOpen(false); btn.current?.focus(); if (i.id !== value) onPick(i.id); }}>
              <span className="menu-check">{i.id === value && <Icon name="check" />}</span>
              <span>
                {i.name}
                {i.note && <span className="small muted menu-note">{i.note}</span>}
              </span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
