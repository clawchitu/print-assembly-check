// 把标准件库放进网页：npm run add-library -- <export_library.py 写的文件夹>
import fs from 'node:fs';
import path from 'node:path';
import { Logger, NodeIO } from '@gltf-transform/core';
import { EXTMeshoptCompression, KHRMeshQuantization } from '@gltf-transform/extensions';
import { meshopt } from '@gltf-transform/functions';
import { MeshoptEncoder } from 'meshoptimizer';
import { createHash } from 'node:crypto';

const [src] = process.argv.slice(2);
if (!src) {
  console.error('用法：npm run add-library -- <export_library.py 写的文件夹>');
  process.exit(2);
}
const OUT = path.resolve(import.meta.dirname, '../public/library');
fs.rmSync(OUT, { recursive: true, force: true });
fs.mkdirSync(OUT, { recursive: true });
await MeshoptEncoder.ready;
const io = new NodeIO().setLogger(new Logger(Logger.Verbosity.ERROR)).registerExtensions([EXTMeshoptCompression, KHRMeshQuantization]).registerDependencies({ 'meshopt.encoder': MeshoptEncoder });

const library = JSON.parse(fs.readFileSync(path.join(src, 'library.json'), 'utf8'));
for (const i of library.groups.flatMap((g) => g.items)) {
  const doc = await io.read(path.join(src, 'meshes', `${i.id}.glb`));
  await doc.transform(meshopt({ encoder: MeshoptEncoder, level: 'medium', quantizePosition: 16 }));
  const bytes = Buffer.from(await io.writeBinary(doc));
  i.mesh = `${createHash('sha256').update(bytes).digest('hex').slice(0, 12)}.glb`;
  fs.writeFileSync(path.join(OUT, i.mesh), bytes);
}
fs.writeFileSync(path.join(OUT, 'library.json'), `${JSON.stringify(library)}\n`);
console.log(`标准件 ${library.groups.flatMap((g) => g.items).length} 个`);
