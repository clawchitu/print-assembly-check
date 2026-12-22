// 样例照着拼的几步，重新用引擎查一遍，写 public/parts/walle_step14.checks.json。用法：npm run keep
import { spawn, spawnSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';

const root = path.join(import.meta.dirname, '../..');
const work = fs.mkdtempSync(path.join(os.tmpdir(), 'pac-keep-'));
const serve = spawn('uv', ['run', 'pac', 'serve', '--no-open', '--dir', work], { cwd: root, stdio: ['ignore', 'pipe', 'inherit'] });
const gone = new Promise((done) => serve.on('exit', done));
let code = 1;
try {
  const address = await new Promise((ok, no) => {
    let said = '';
    serve.stdout.on('data', (d) => {
      said += d;
      const m = /http:\/\/127\.0\.0\.1:\d+\/\S*#key=[\w-]+/.exec(said);
      if (m) ok(m[0]);
    });
    serve.on('exit', () => no(new Error('检查程序没开起来')));
    serve.on('error', no);
  });
  code = spawnSync('npx', ['vitest', 'run', '--configLoader', 'runner', 'tests/kept.test.tsx'], { cwd: path.join(root, 'web'), stdio: 'inherit', env: { ...process.env, PAC_SERVE: address } }).status ?? 1;
} finally {
  serve.kill();
  await gone;
  fs.rmSync(work, { recursive: true, force: true });
}
process.exit(code);
