/** 这个函数在页面里跑（look.mjs 把它的原文送进去），所以不能用外面的东西 */
export function find(zoom) {
  const LEAST = 2;      // 差不到 2 像素不算：字框比字大一点
  let hovering = false;
  const box = (r) => ({ left: r.left, top: r.top, right: r.right, bottom: r.bottom });
  const cut = (a, b) => ({ left: Math.max(a.left, b.left), top: Math.max(a.top, b.top), right: Math.min(a.right, b.right), bottom: Math.min(a.bottom, b.bottom) });
  const deep = (r) => Math.min(r.right - r.left, r.bottom - r.top);
  const short = (t) => (t.length > 24 ? `${t.slice(0, 24)}…` : t);

  /** 看得见的字，一行一个框 */
  function texts() {
    const all = [];
    const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    for (let node = walk.nextNode(); node; node = walk.nextNode()) {
      const text = node.data.trim();
      const el = node.parentElement;
      if (!text || !el || el.closest('script, style, noscript, .sr-only') || !el.checkVisibility({ opacityProperty: true, visibilityProperty: true })) continue;
      const range = document.createRange();
      range.selectNodeContents(node);
      const size = parseFloat(getComputedStyle(el).fontSize);
      for (const r of range.getClientRects()) {
        if (r.width < 1 || r.height < 1) continue;
        // 字框有行距，收成字身那么高
        const slack = Math.max(0, (r.height - size) / 2);
        all.push({ text, el, line: { left: r.left, right: r.right, top: r.top + slack, bottom: r.bottom - slack } });
      }
    }
    return all;
  }

  /** 从字往外，每一层会裁东西的框把它裁成什么样 */
  function clipped(t) {
    let seen = t.line;
    let free = false;      // 绝对定位的，没有定位的那几层裁不到它
    const rolls = (v) => v === 'auto' || v === 'scroll';
    for (let el = t.el; el && el !== document.body; el = el.parentElement) {
      const s = getComputedStyle(el);
      if (s.overflow !== 'visible' && s.display !== 'inline' && (!free || s.position !== 'static')) {
        const b = box(el.getBoundingClientRect());
        const now = cut(seen, b);
        const gone = deep(now) <= LEAST;
        const lost = { left: b.left - seen.left > LEAST, right: seen.right - b.right > LEAST, top: b.top - seen.top > LEAST, bottom: seen.bottom - b.bottom > LEAST };
        // 省略号是写明了「没写完」
        if (s.textOverflow !== 'ellipsis' && s.webkitLineClamp === 'none') {
          // 往下滚的一块不该横着也能滚；往左、往上超出开头的，怎么滚都看不到
          const strip = rolls(s.overflowX) && el.scrollWidth > el.clientWidth && el.scrollHeight <= el.clientHeight + 1 && el.clientHeight < 100;
          if (lost.left && rolls(s.overflowX) && seen.left < b.left - el.scrollLeft - LEAST) return { by: el };
          if ((lost.left || lost.right) && !strip && (rolls(s.overflowX) || !gone)) return { by: el };
          if (lost.top && rolls(s.overflowY) && seen.top < b.top - el.scrollTop - LEAST) return { by: el };
          // 手机底下的抽屉能往上拖，超出下面的拖得到
          const drawer = !lost.top && !!t.el.closest('.sheet') && !el.closest('.sheet');
          if ((lost.top || lost.bottom) && !rolls(s.overflowY) && !gone && !drawer) return { by: el };
        }
        // 框还在、字全被裁没了，也是裁掉；框收成 0 的是折起来的，能滚的滚得到，带省略号的写明了没写完
        if (gone) return seen === t.line && s.textOverflow !== 'ellipsis' && s.webkitLineClamp === 'none' && !rolls(s.overflowX) && !rolls(s.overflowY) && deep(b) > LEAST && !el.closest('.labels, .as-over, .mv-arc') && !t.el.closest('.sheet') ? { by: el, gone } : { gone };
        seen = now;
      }
      if (s.position === 'fixed' || el.matches(':popover-open, dialog[open]')) break;
      if (s.position !== 'static') free = s.position === 'absolute';
    }
    const win = { left: 0, top: 0, right: document.documentElement.clientWidth, bottom: innerHeight };
    if (seen.left < -LEAST || seen.right > win.right + LEAST) return { by: null };
    const now = cut(seen, win);
    // 整页能往下滚的，下面的滚得到
    if (deep(now) > LEAST && (seen.bottom > win.bottom + LEAST || seen.top < -LEAST) && document.documentElement.scrollHeight <= innerHeight + 1) return { by: null };
    return deep(now) > LEAST ? { seen: now } : { gone: true };
  }

  /** 这一点上看得见谁：从最上面往下，碰到不透明的底就停 */
  function shows(x, y) {
    const seen = [];
    for (const el of document.elementsFromPoint(x, y)) {
      seen.push(el);
      const s = getComputedStyle(el);
      const c = /rgba?\(([^)]+)\)/.exec(s.backgroundColor)?.[1].split(/[ ,/]+/).map(Number);
      const solid = s.backgroundColor.startsWith('color(') ? !/\/ 0?\.?\d*\)/.test(s.backgroundColor) : c && (c.length < 4 || c[3] > 0.9);
      if ((solid && Number(s.opacity) > 0.9) || el instanceof HTMLCanvasElement || el instanceof HTMLImageElement) break;
    }
    return seen;
  }

  const where = (el) => {
    const named = el?.closest('[aria-label], [class]');
    return named ? named.getAttribute('aria-label') || `.${String(named.className.baseVal ?? named.className).split(' ')[0]}` : '窗口';
  };

  /** 能点开的 */
  const folding = () => [...document.querySelectorAll('[aria-haspopup="menu"], [aria-expanded="false"], [aria-pressed="false"], [role="switch"], summary')].filter((el) => el.checkVisibility({ opacityProperty: true, visibilityProperty: true }) && !el.disabled);
  /** 同一种的（标准件的长短、清单里的一行行）看头几个和最后一个 */
  const few = (all) => {
    const kinds = Map.groupBy(all, (el) => `${el.parentElement.className} ${el.className}`.replace(/ on\b/g, ''));
    return all.filter((el) => [...kinds.values()].some((k) => k.indexOf(el) >= 0 && (k.indexOf(el) < most || k.at(-1) === el)));
  };
  const nameOf = (el) => (el.getAttribute('aria-label') || el.innerText || el.textContent).trim().replaceAll(/\s+/g, ' ');
  let opened = null;
  let list = [];
  let most = 10;

  return {
    start() {
      const style = document.createElement('style');
      // 不看动的过程；不接鼠标的也要问得到
      style.textContent = '*, *::before, *::after { transition: none !important; animation-duration: 1ms !important; } * { pointer-events: auto !important; }';
      document.head.append(style);
      if (zoom !== 1) {
        const root = getComputedStyle(document.documentElement);
        for (const k of ['small', 'body', 'title', 'verdict', 'page']) document.documentElement.style.setProperty(`--fs-${k}`, `${parseFloat(root.getPropertyValue(`--fs-${k}`)) * zoom}px`);
      }
    },
    named: (n) => [...document.querySelectorAll('button, a, summary, [role="tab"]')].find((el) => (el.getAttribute('aria-label') === n || el.innerText?.trim().startsWith(n)) && !el.disabled),
    /** 把写了 :hover 的规则都换成一直算数 */
    hover(on) {
      if (on === hovering) return;
      hovering = on;
      if (!on) return document.getElementById('look-hover')?.remove();
      const rules = [];
      const take = (list) => {
        for (const r of list) {
          if (r instanceof CSSMediaRule) { if (matchMedia(r.conditionText).matches) take(r.cssRules); }
          else if (r.selectorText?.includes(':hover')) rules.push(r.cssText.replaceAll(':hover', ''));
        }
      };
      for (const s of document.styleSheets) take(s.cssRules);
      const style = document.createElement('style');
      style.id = 'look-hover';
      style.textContent = rules.join('\n');
      document.head.append(style);
    },
    /** 先把名单记下来：点了一个，另一个会松开，名单跟着变，按当时的名单走才不漏 */
    folds(n) {
      most = n;
      list = few(folding()).map((el) => ({ el, name: nameOf(el) }));
      return list.length;
    },
    /** 点开以后才冒出来的，接在名单后面；一样的（每件标准件都有「这些数从哪来」）只看一次 */
    more() {
      const known = new Set(list.map((x) => x.name));
      for (const el of few(folding())) if (!known.has(nameOf(el))) list.push({ el, name: nameOf(el), via: opened });
      return list.length;
    },
    unfold(i) {
      const was = list[i];
      // 重画过的不是原来那个了，按名字再找
      const now = () => (was.el.isConnected && was.el.checkVisibility() ? was.el : folding().find((x) => nameOf(x) === was.name));
      let el = now();
      if (!el && was.via?.isConnected) {
        was.via.click();
        el = now();
      }
      if (!el) return null;
      list[i].done = true;
      opened = el;
      el.scrollIntoView({ block: 'nearest' });
      // 不给人滚的那几层，人也滚不动，放回去
      for (let up = el.parentElement; up; up = up.parentElement) if (/hidden|clip/.test(getComputedStyle(up).overflowY)) up.scrollTop = up.scrollLeft = 0;
      const name = nameOf(el);
      el.click();
      return short(name);
    },
    missed: () => list.filter((x) => !x.done).map((x) => short(x.name)),
    fold() {
      if (opened?.isConnected && (opened.getAttribute('aria-expanded') === 'true' || opened.getAttribute('aria-pressed') === 'true' || opened.role === 'switch' || opened.closest('details[open]'))) opened.click();
      opened = null;
    },
    /** 能滚的每一块都从头滚到底，一屏一屏看 */
    find() {
      const bad = new Set(this.here());
      const rolls = [document.scrollingElement, ...document.querySelectorAll('body *')].filter((el) => el.scrollHeight > el.clientHeight + 1 && el.clientHeight > 20 && (el === document.scrollingElement || /auto|scroll/.test(getComputedStyle(el).overflowY)));
      for (const el of rolls) {
        const was = el.scrollTop;
        for (let y = 0; ; y += el.clientHeight * 0.7) {
          el.scrollTop = y;
          for (const f of this.here()) bad.add(f);
          if (y + el.clientHeight >= el.scrollHeight) break;
        }
        el.scrollTop = was;
      }
      return [...bad];
    },
    here() {
      const bad = [];
      const seen = [];
      for (const t of texts()) {
        const c = clipped(t);
        if (c.gone && !c.by) continue;
        if (c.seen) seen.push({ ...t, line: c.seen });
        else {
          const x = Math.min(innerWidth - 1, Math.max(0, (t.line.left + t.line.right) / 2)), y = (t.line.top + t.line.bottom) / 2;
          if (!c.by || c.gone || shows(x, y).includes(t.el)) bad.push(`「${short(t.text)}」被裁掉了（${where(t.el)}，出了${c.by ? where(c.by) : '窗口'}）`);
        }
      }
      // 一行字露一头藏一头：被别的卡片挡了（菜单、浮层本来就是盖在上面的）
      // 贴在 3D 上的字跟着零件走，会走到卡片后面去，不算
      for (const t of seen.filter((x) => !x.el.closest('.labels, .as-over, .mv-arc'))) {
        const y = (t.line.top + t.line.bottom) / 2;
        const open = [t.line.left + 3, (t.line.left + t.line.right) / 2, t.line.right - 3].map((x) => shows(x, y));
        const by = open.filter((o) => !o.includes(t.el));
        if (by.length && by.length < 3 && t.line.right - t.line.left > 12 && !by[0][0]?.closest('[role="menu"], dialog, details[open], .sheet, .as-library, .as-over')) bad.push(`「${short(t.text)}」被挡住一截（${where(t.el)}，挡它的是${where(by[0][0])}）`);
      }
      seen.sort((a, b) => a.line.top - b.line.top);
      seen.forEach((a, i) => {
        for (let k = i + 1; k < seen.length && seen[k].line.top < a.line.bottom; k++) {
          const b = seen[k];
          const both = cut(a.line, b.line);
          if (a.el === b.el && a.text === b.text) continue;
          if (both.right - both.left <= LEAST || both.bottom - both.top <= LEAST) continue;
          const here = shows((both.left + both.right) / 2, (both.top + both.bottom) / 2);
          if (here.includes(a.el) && here.includes(b.el)) bad.push(`「${short(a.text)}」和「${short(b.text)}」叠在一起（${where(a.el)}）`);
        }
      });
      for (const m of document.querySelectorAll('[role="menu"], dialog[open]')) {
        const r = m.getBoundingClientRect();
        if (r.left < 0 || r.top < 0 || r.right > innerWidth + 1 || r.bottom > innerHeight + 1) bad.push(`「${short(nameOf(m))}」弹出来的出了窗口`);
        for (const [x, y] of [[r.left + 12, r.top + 12], [r.right - 12, r.top + 12], [r.left + 12, r.bottom - 12], [r.right - 12, r.bottom - 12]]) if (!m.contains(document.elementFromPoint(x, y))) bad.push(`「${short(nameOf(m))}」弹出来的被裁掉或者挡住了`);
      }
      return bad;
    },
  };
}
