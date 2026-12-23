import { type ReactNode, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { Icon } from './icons';
import { place } from './place';

export interface MenuItem {
  id: string;
  name: string;
  note?: string;
}

/** 自己画的下拉菜单：方向键选，Esc 关，点外面关。菜单浮在最上层，不被面板裁掉，也不被别的卡片挡住 */
export function Menu({ label, value, items, onPick }: { label: ReactNode; value: string; items: MenuItem[]; onPick: (id: string) => void }) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const btn = useRef<HTMLButtonElement>(null);
  const list = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    if (!open) return;
    const el = list.current!;
    // 老浏览器没有最上层，就只浮着
    if (el.showPopover) {
      el.popover = 'manual';
      el.showPopover();
    }
    const put = () => {
      const rolled = el.scrollTop;
      el.style.width = el.style.height = '';
      const by = btn.current!.getBoundingClientRect();
      el.style.minWidth = `${by.width}px`;
      // 量到的是整数，少算的零头会让最后一个字折行
      const at = place(by, { width: Math.ceil(el.getBoundingClientRect().width), height: el.scrollHeight + el.offsetHeight - el.clientHeight }, { width: document.documentElement.clientWidth, height: window.innerHeight });
      // 放不下要滚的，底下露半行，看得出后面还有
      const last = [...el.children].findLast((x) => (x as HTMLElement).offsetTop + (x as HTMLElement).offsetHeight / 2 <= at.height) as HTMLElement | undefined;
      if (last && at.height < el.scrollHeight - 1 && at.height > 90) {
        const short = at.height - (last.offsetTop + last.offsetHeight / 2);
        at.height -= short;
        if (at.top < by.top) at.top += short;
      }
      for (const k of ['left', 'top', 'width', 'height'] as const) el.style[k] = `${at[k]}px`;
      el.scrollTop = rolled;
      // 没有最上层时，它按外面那层会动的（手机的抽屉）算位置，差多少补多少
      const got = el.getBoundingClientRect();
      if (!el.showPopover && got.width) for (const k of ['left', 'top'] as const) el.style[k] = `${2 * at[k] - got[k]}px`;
    };
    put();
    // 面板滚了、窗口变了，菜单跟着按钮走；菜单自己里面滚不算
    const scrolled = (e: Event) => e.target !== el && put();
    addEventListener('resize', put);
    document.addEventListener('scroll', scrolled, true);
    return () => {
      removeEventListener('resize', put);
      document.removeEventListener('scroll', scrolled, true);
    };
  }, [open, items.length]);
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
        <div role="menu" className="menu-list card" ref={list}>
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
