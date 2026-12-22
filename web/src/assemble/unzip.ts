// 打开 zip：只认平常的两种存法（不压、deflate），够读自己存的和 pac 导出的。
/** 一个文件最多解这么大：写错了大小的、坏心的 zip 不让它撑满内存 */
const MOST = 500 * 1024 * 1024;

/** 文件原来在哪个文件夹：File 自己只记得名字 */
const where = new WeakMap<File, string>();
export const placed = (f: File, path: string): File => { where.set(f, path.replace(/^\/|\/?[^/]*$/g, '')); return f; };
/** 不知道是 undefined；最外面是空的 */
export const folderOf = (f: File): string | undefined => where.get(f);

export async function unzip(f: File): Promise<File[]> {
  const buf = await f.arrayBuffer();
  const v = new DataView(buf);
  const bad = new Error('这个 zip 读不了');
  // 目录的结尾在文件最后，后面可能有一段说明
  let end = buf.byteLength - 22;
  while (end >= 0 && end > buf.byteLength - 65600 && v.getUint32(end, true) !== 0x06054b50) end--;
  if (end < 0 || v.getUint32(end, true) !== 0x06054b50) throw bad;
  const out: File[] = [];
  let [at, total] = [v.getUint32(end + 16, true), 0];
  for (let n = v.getUint16(end + 10, true); n > 0; n--) {
    if (at + 46 > buf.byteLength || v.getUint32(at, true) !== 0x02014b50) throw bad;
    const [how, size, whole, nameLen, extra, note, head] = [v.getUint16(at + 10, true), v.getUint32(at + 20, true), v.getUint32(at + 24, true), v.getUint16(at + 28, true), v.getUint16(at + 30, true), v.getUint16(at + 32, true), v.getUint32(at + 42, true)];
    const path = new TextDecoder().decode(new Uint8Array(buf, at + 46, nameLen));
    at += 46 + nameLen + extra + note;
    // 苹果电脑压的会多带一份说明，不是零件
    if (path.endsWith('/') || path.startsWith('__MACOSX/') || path.split('/').pop()!.startsWith('._')) continue;
    if (head + 30 > buf.byteLength || v.getUint32(head, true) !== 0x04034b50 || (how !== 0 && how !== 8)) throw bad;
    if ((total += whole) > MOST) throw new Error('这个 zip 太大了');
    const from = head + 30 + v.getUint16(head + 26, true) + v.getUint16(head + 28, true);
    const raw = buf.slice(from, from + size);
    let data: BlobPart[] = [raw];
    if (how === 8) {
      const parts: Uint8Array<ArrayBuffer>[] = [];
      let got = 0;
      const reader = new Response(raw).body!.pipeThrough(new DecompressionStream('deflate-raw')).getReader();
      for (;;) {
        const { done, value } = await reader.read().catch(() => { throw bad; });
        if (done) break;
        // 比写的大，就是写错了
        if ((got += value.length) > whole) throw bad;
        parts.push(value as Uint8Array<ArrayBuffer>);
      }
      data = parts;
    }
    const file = placed(new File(data, path.split('/').pop()!), `${f.name}/${path}`);
    if (file.size !== whole) throw bad;
    out.push(file);
  }
  return out;
}
