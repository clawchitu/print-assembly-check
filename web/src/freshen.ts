// 开着旧页面时网站换了新版，后到的那几包已经不在了：刷新一次拿新的。
// 同一版只刷一次：刷过还缺，就不是换版的事，照常报错。断着网也不刷，刷了连眼前这页都没了。

/** version：这一版自己的文件名，换一版就变 */
export function freshen(e: Event, version = import.meta.url, reload = () => location.reload()): void {
  if (!navigator.onLine) return;
  try {
    if (sessionStorage.getItem('reloaded') === version) return;
    sessionStorage.setItem('reloaded', version);
  } catch {
    return;
  }
  e.preventDefault();
  reload();
}
