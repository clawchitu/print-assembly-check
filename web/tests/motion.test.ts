// 网页和引擎算的姿势是同一个：拿引擎写的 tests/motion/poses.json 对。
import fs from 'node:fs';
import path from 'node:path';
import { expect, it } from 'vitest';
import { type Joint, angleAt, anglesOf, driven, legsOf, linksOf, posesOf, secondsOf } from '../src/move/motion';

const root = path.join(import.meta.dirname, '../..');
const told = JSON.parse(fs.readFileSync(process.env.POSES ?? path.join(root, 'tests/motion/poses.json'), 'utf8'));
const pack = JSON.parse(fs.readFileSync(path.join(root, told.package, 'assembly.json'), 'utf8'));
const joints: Joint[] = pack.joints;
const near = (angles: Record<string, number>, want: any) => {
  for (const [id, deg] of Object.entries<number>(want.angles)) expect(Math.abs(angles[id] - deg), id).toBeLessThan(1e-9);
  for (const [id, m] of linksOf(joints, angles)) want.links[id].flat().forEach((x: number, i: number) => expect(Math.abs(x - m[i]), `${id} ${i}`).toBeLessThan(1e-9));
};

it('每个起了名字的姿势，每一节都摆在引擎算的地方', () => {
  expect(Object.keys(told.poses).length).toBeGreaterThan(3);
  for (const p of Object.values<any>(told.poses)) near(anglesOf(joints, p.pose), p);
});
it.runIf(told.motion)('一段动作里的每个时刻也是', () => {
  const legs = legsOf(joints, pack.poses, told.motion.table);
  expect(secondsOf(legs)).toBeCloseTo(told.motion.seconds, 9);
  for (const m of told.motion.moments) near(anglesOf(joints, angleAt(legs, m.t)), m);
});
it('人能动的只有四个，夹爪那几节跟着转；没写进关节的件不动', () => {
  expect(driven(joints).map((j) => j.label)).toEqual(['肩', '肘', '手腕', '夹爪']);
  const at = posesOf(joints, anglesOf(joints, { shoulder: 90 }));
  expect(at('shoulder_module')).toEqual([1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0]);
  expect(at('palm')).not.toEqual(at('shoulder_module'));
});
it('一行没写的关节停在原处；停的那几秒不动；到头以后不再走', () => {
  const legs = legsOf(joints, {}, { start: { shoulder: 10 }, rows: [{ to: { elbow: -100 }, seconds: 2, hold: 1 }, { to: { wrist: 20 }, speed: 10 }] });
  expect(legs.map((l) => [l.t0, l.t1, l.t2])).toEqual([[0, 2, 3], [3, 5, 5]]);
  expect(angleAt(legs, 1)).toMatchObject({ shoulder: 10, elbow: -50, wrist: 0 });
  expect(angleAt(legs, 2.5)).toMatchObject({ elbow: -100, wrist: 0 });
  expect(angleAt(legs, 99)).toMatchObject({ shoulder: 10, elbow: -100, wrist: 20 });
  // 姿势里漏写的也停在原处，和引擎一样
  expect(legsOf(joints, { 抬: { elbow: 5 } }, { start: { shoulder: 10 }, rows: [{ to: '抬', seconds: 1 }] })[0].to).toMatchObject({ shoulder: 10, elbow: 5 });
});
