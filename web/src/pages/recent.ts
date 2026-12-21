// 最近打开过的报告，只记在这台机器上。只存编号和名称。
const KEY = 'pac:recent';
const MAX = 8;
export interface Recent {
  id: string;
  name: string;
  version: string;
}

export function readRecent(): Recent[] {
  try {
    const list = JSON.parse(localStorage.getItem(KEY) ?? '[]');
    return Array.isArray(list) ? list.filter((x) => typeof x?.id === 'string' && typeof x.name === 'string' && typeof x.version === 'string').slice(0, MAX) : [];
  } catch {
    return [];
  }
}
function write(list: Recent[]) {
  try {
    localStorage.setItem(KEY, JSON.stringify(list.slice(0, MAX)));
  } catch {}
}
export const addRecent = (r: Recent) => write([r, ...readRecent().filter((x) => x.id !== r.id)]);
export const dropRecent = (id: string) => write(readRecent().filter((x) => x.id !== id));
