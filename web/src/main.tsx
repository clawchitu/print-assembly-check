import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { App } from './App';
import { hasKey, takeKey } from './assemble/service';
import { freshen } from './freshen';
import './styles/tokens.css';
import './styles/base.css';

addEventListener('vite:preloadError', (e) => freshen(e));

// 口令和问题号在同一个位置，要在认路之前取走。检查程序重开以后换了口令，在同一个标签页里打开也认
takeKey();
// 重新打开时再取：口令还在地址里，不让存东西的浏览器也不会丢
addEventListener('hashchange', () => hasKey() && location.reload());

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
