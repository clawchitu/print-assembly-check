// 照 Python zipfile 的样子打一个 zip，测试用。
import { crc32, deflateRawSync } from 'node:zlib';

export function zip(files: Record<string, string>, { squeeze = true, lie = 0 } = {}): Uint8Array<ArrayBuffer> {
  const [out, list]: [Buffer[], Buffer[]] = [[], []];
  let at = 0;
  for (const [name, text] of Object.entries(files)) {
    const [id, raw] = [Buffer.from(name), Buffer.from(text)];
    const data = squeeze ? deflateRawSync(raw) : raw;
    // 从「要什么版本」到「名字多长、附加多长」，两处写的一样
    const same = Buffer.alloc(26);
    same.writeUInt16LE(20, 0);
    same.writeUInt16LE(0x800, 2);
    same.writeUInt16LE(squeeze ? 8 : 0, 4);
    same.writeUInt32LE(crc32(raw), 10);
    same.writeUInt32LE(data.length, 14);
    same.writeUInt32LE(raw.length + lie, 18);
    same.writeUInt16LE(id.length, 22);
    const dir = Buffer.alloc(14);
    dir.writeUInt32LE(at, 10);
    out.push(Buffer.from('PK\x03\x04', 'latin1'), same, id, data);
    list.push(Buffer.from('PK\x01\x02\x14\x00', 'latin1'), same, dir, id);
    at += 30 + id.length + data.length;
  }
  const dirs = Buffer.concat(list);
  const end = Buffer.alloc(18);
  end.writeUInt16LE(Object.keys(files).length, 4);
  end.writeUInt16LE(Object.keys(files).length, 6);
  end.writeUInt32LE(dirs.length, 8);
  end.writeUInt32LE(at, 12);
  return new Uint8Array(Buffer.concat([...out, dirs, Buffer.from('PK\x05\x06', 'latin1'), end]));
}
