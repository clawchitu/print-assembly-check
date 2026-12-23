/** 分给几份并着走：先发重的，每次给手上最轻的那份。别按序号轮，多一页就全错位，慢的会挤进同一份。没说分份就是全部 */
export function deal(work, part) {
  const heavy = ({ size, place }) => (place.cost ?? 1) * (size.deep ? 5 : 1);
  const all = work.toSorted((a, b) => heavy(b) - heavy(a));
  if (!part) return all;
  const load = Array(part.of).fill(0);
  return all.filter((job) => { const to = load.indexOf(Math.min(...load)); load[to] += heavy(job); return to === part.n - 1; });
}
