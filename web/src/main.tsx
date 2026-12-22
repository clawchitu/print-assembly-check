import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { App } from './App';
import { hasKey, takeKey } from './assemble/service';
import './styles/tokens.css';
import './styles/base.css';

// 开着旧页面时网站换了新版，后到的那几包已经不在了：刷新一次拿新的。刷过还缺就不再刷，照常报错
addEventListener('vite:preloadError', (e) => {
  try {
    if (sessionStorage.getItem('reloaded') === location.pathname) return;
    sessionStorage.setItem('reloaded', location.pathname);
  } catch {
    return;
  }
  e.preventDefault();
  location.reload();
});

// 口令和问题号在同一个位置，要在认路之前取走。检查程序重开以后换了口令，在同一个标签页里打开也认
takeKey();
// 重新打开时再取：口令还在地址里，不让存东西的浏览器也不会丢
addEventListener('hashchange', () => hasKey() && location.reload());

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
