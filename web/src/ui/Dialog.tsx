import { type ReactNode, useEffect, useRef } from 'react';
import { Icon } from './icons';
import './dialog.css';

/** 浮层。用浏览器自己的 dialog：焦点留在里面，Esc 能关。 */
export function Dialog({ title, onClose, children, actions }: { title: string; onClose: () => void; children: ReactNode; actions?: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const d = ref.current!;
    if (!d.open) d.showModal?.();
    return () => d.close?.();
  }, []);
  return (
    <dialog ref={ref} className="dialog" aria-label={title} onCancel={(e) => { e.preventDefault(); onClose(); }} onClick={(e) => e.target === ref.current && onClose()}>
      <div className="dialog-box">
        <header>
          <h2>{title}</h2>
          <button className="icon-btn" aria-label="关闭" onClick={onClose}>
            <Icon name="close" size={20} />
          </button>
        </header>
        <div className="dialog-main">{children}</div>
        {actions && <footer>{actions}</footer>}
      </div>
    </dialog>
  );
}
