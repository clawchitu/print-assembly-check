// 把引擎写出来的一个文件夹放进网页，之后能按编号打开。
//
//   npm run add-report -- <引擎输出文件夹> [--name 版本名] [--note 一句说明]
//
// 文件夹里要有 report.json 和 assembly.json；有 meshes/*.glb 才有 3D，有剖面图就一起带上。
// 带 --name 的会列进入口页的样例；不带的只能按编号打开。
import fs from 'node:fs';
import path from 'node:path';
import { createHash } from 'node:crypto';
import { Logger, NodeIO, getBounds } from '@gltf-transform/core';
import { EXTMeshoptCompression, KHRMeshQuantization } from '@gltf-transform/extensions';
import { meshopt } from '@gltf-transform/functions';
import { MeshoptEncoder } from 'meshoptimizer';
import sharp from 'sharp';
import { parseReport, reportId, sanitize } from './report-id.mjs';

const args = process.argv.slice(2);
const opt = (name) => {
  const i = args.indexOf(`--${name}`);
  return i < 0 ? null : args.splice(i, 2)[1];
};
const name = opt('name');
const note = opt('note');
const [src] = args;
if (!src) {
  console.error('用法：npm run add-report -- <引擎输出文件夹> [--name 版本名] [--note 一句说明]');
  process.exit(2);
}

const PUBLIC = path.resolve(import.meta.dirname, '../public');
const read = (f) => JSON.parse(fs.readFileSync(path.join(src, f), 'utf8'));
const raw = parseReport(fs.readFileSync(path.join(src, 'report.json'), 'utf8'));
const id = reportId(raw);
const report = sanitize(raw);
const assembly = read('assembly.json');
sanitize({ assembly }); // 装配说明也不许带本机路径

const dir = path.join(PUBLIC, 'reports', id);
fs.mkdirSync(dir, { recursive: true });
fs.mkdirSync(path.join(PUBLIC, 'meshes'), { recursive: true });

await MeshoptEncoder.ready;
const io = new NodeIO()
  .setLogger(new Logger(Logger.Verbosity.ERROR))
  .registerExtensions([EXTMeshoptCompression, KHRMeshQuantization])
  .registerDependencies({ 'meshopt.encoder': MeshoptEncoder });

// 每个零件用哪个网格文件。报告说这个文件不能用（版本不对、缺）时不给，页面上就不画它
const meshes = {};
for (const [part, p] of Object.entries(assembly.parts)) {
  const hash = String(p.sha256 ?? '').slice(0, 12);
  const file = path.join(src, 'meshes', `${hash}.glb`);
  if (report.inputs?.[part]?.usable === false || !hash || !fs.existsSync(file)) continue;
  const doc = await io.read(file);
  const { min, max } = getBounds(doc.getRoot().listScenes()[0]); // 装好后的外框，毫米
  // 位置量化到 16 位：100 mm 的零件误差约 0.001 mm，不影响看间隙
  await doc.transform(meshopt({ encoder: MeshoptEncoder, level: 'medium', quantizePosition: 16 }));
  const bytes = Buffer.from(await io.writeBinary(doc));
  // 文件名跟着内容走：同一个零件两版共用一个文件，网格重做过就是新名字
  const out = `${createHash('sha256').update(bytes).digest('hex').slice(0, 12)}.glb`;
  fs.writeFileSync(path.join(PUBLIC, 'meshes', out), bytes);
  meshes[part] = { file: out, step: hash, box: [min, max].map((p) => p.map((v) => Number(v.toFixed(3)))) };
}
report.images = (report.images ?? []).filter((img) => fs.existsSync(path.join(src, img)));
// 图里只有几块平涂的颜色和字：收成 256 种颜色，看不出差别，能小一半多。指纹跟着换（它不算进编号）
for (const img of report.images) {
  const bytes = await sharp(path.join(src, img)).removeAlpha().png({ palette: true, dither: 0, effort: 10, compressionLevel: 9 }).toBuffer();
  fs.writeFileSync(path.join(dir, img), bytes);
  if (report.image_sha256?.[img]) report.image_sha256[img] = createHash('sha256').update(bytes).digest('hex');
}

const write = (f, v) => fs.writeFileSync(f, `${JSON.stringify(v, null, 1)}\n`);
write(path.join(dir, 'report.json'), report);
write(path.join(dir, 'assembly.json'), assembly);
write(path.join(dir, 'meshes.json'), meshes);

if (name) {
  const list = path.join(PUBLIC, 'reports', 'samples.json');
  const samples = fs.existsSync(list) ? JSON.parse(fs.readFileSync(list, 'utf8')) : [];
  const entry = { id, name, ...(note ? { note } : {}) };
  const at = samples.findIndex((s) => s.name === name);
  if (at < 0) samples.push(entry);
  else samples[at] = entry;
  write(list, samples);
}
console.log(`报告编号 ${id}　网格 ${Object.keys(meshes).length} 个　打开 /r/${id}`);
