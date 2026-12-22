// 把一套会动的零件放进网页：npm run add-motion -- <export_motion.py 写的文件夹> <名字>
import fs from 'node:fs';
import path from 'node:path';
import { createHash } from 'node:crypto';
import { Logger, NodeIO, getBounds } from '@gltf-transform/core';
import { EXTMeshoptCompression, KHRMeshQuantization } from '@gltf-transform/extensions';
import { meshopt } from '@gltf-transform/functions';
import { MeshoptEncoder } from 'meshoptimizer';

const [src, name] = process.argv.slice(2);
if (!src || !/^\w+$/.test(name ?? '')) {
  console.error('用法：npm run add-motion -- <export_motion.py 写的文件夹> <名字，字母数字>');
  process.exit(2);
}
const PUBLIC = path.resolve(import.meta.dirname, '../public');
fs.mkdirSync(path.join(PUBLIC, 'moves'), { recursive: true });
await MeshoptEncoder.ready;
const io = new NodeIO().setLogger(new Logger(Logger.Verbosity.ERROR)).registerExtensions([EXTMeshoptCompression, KHRMeshQuantization]).registerDependencies({ 'meshopt.encoder': MeshoptEncoder });

const data = JSON.parse(fs.readFileSync(path.join(src, 'motion.json'), 'utf8'));
for (const p of Object.values(data.parts)) {
  const doc = await io.read(path.join(src, 'meshes', `${p.sha256.slice(0, 12)}.glb`));
  const { min, max } = getBounds(doc.getRoot().listScenes()[0]);
  await doc.transform(meshopt({ encoder: MeshoptEncoder, level: 'medium', quantizePosition: 16 }));
  const bytes = Buffer.from(await io.writeBinary(doc));
  p.mesh = `${createHash('sha256').update(bytes).digest('hex').slice(0, 12)}.glb`;
  p.box = [min, max].map((v) => v.map((x) => Number(x.toFixed(3))));
  fs.writeFileSync(path.join(PUBLIC, 'meshes', p.mesh), bytes);
}
fs.writeFileSync(path.join(PUBLIC, 'moves', `${name}.json`), `${JSON.stringify(data)}\n`);
console.log(`零件 ${Object.keys(data.parts).length} 个，动作 ${data.motions.length} 段`);
