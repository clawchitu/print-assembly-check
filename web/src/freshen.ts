// 开着旧页面时网站换了新版，后到的那几包已经不在了：刷新一次拿新的。
// 刚刷过还缺，就不是换版的事，不再刷，照常报错；断着网也不刷，刷了连眼前这页都没了。
const AGAIN = 60_000;

export function freshen(e: Event, reload = () => location.reload(), now = Date.now()): void {
  if (!navigator.onLine) return;
  try {
    if (now - Number(sessionStorage.getItem('reloaded') ?? -AGAIN) < AGAIN) return;
    sessionStorage.setItem('reloaded', `${now}`);
  } catch {
    return;
  }
  e.preventDefault();
  reload();
}
