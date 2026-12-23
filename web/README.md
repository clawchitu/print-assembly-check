# 装配台网页

看引擎写出来的检查报告：哪一步装不上、被谁挡、怎么办。纯静态页面，没有后端，不上传任何文件。

能做的：按编号打开报告；查了不止一步的，先看每一步一行的总览（结果、一句原因、各有几条）；看要求有没有人确认过、确认后变过哪里；3D 转、切剖面（被切掉的那半留淡影子）、按动作播放；点一条，3D 标出位置（没查的引擎没给位置，只描出说的是哪几个件）；两版对比；把一条问题复制给自己的 AI。桌面和手机都能用。

还不能做：在网页上直接上传零件检查。报告要先用引擎查出来。

```bash
cd web
npm ci
npm run dev        # 打开终端里给的地址
npm test           # 单元测试
npm run look       # 打包以后，用真浏览器把每一页、每个菜单走一遍：字有没有叠、有没有被裁；再真画一页 3D，件数对、画面不空（要有 Chrome）
npm run build      # 类型检查 + 打包到 dist/
                   # npm run dev 时打开 /demo/index.html，看三个可复用组件在 320、380、760 宽下的样子
```

需要 Node 22 以上。

## 打开自己的报告

引擎（或者 AI 调引擎）查完以后，把它的输出文件夹放进来，就能按编号打开：

```bash
npm run add-report -- <文件夹>                        # 只能按编号打开
npm run add-report -- <文件夹> --name 试改C --note 说明  # 同时列进入口页的样例
```

文件夹里要有 `report.json`、`assembly.json`；有 `meshes/<STEP 文件 sha256 前 12 位>.glb` 才有 3D。引擎只写报告，后两样在仓库根目录用 `uv run python web/tools/export_meshes.py <装配包> <文件夹>` 补上。脚本会去掉报告里的本机路径，还有残留就报错不放行。

只收 `pac.report/2`（格式见 [docs/report-format.md](../docs/report-format.md)）。编号就是报告里的 `report_id`，由引擎按内容算，脚本不改算进编号的任何内容。

在入口页打开时，`r-` 可以不写，也可以只写前 8 位以上；短的只在样例和最近打开过的里找，正好对上一份才打开。没列进样例的报告，网站不会列出来，要写完整编号。

## 对比两份报告

对比由引擎来做，页面照着显示，不自己比。两份报告都放进来以后：

```bash
pac compare <旧编号> <新编号> --json > compare.json   # 有要人看的，退出码是 1，不是出错
npm run add-compare -- compare.json
```

旧的写前面；两个方向要分别放。没放过的，对比页会说还没对比过，并写出这两行。报告重出以后编号会变，对比要跟着重出。

限制：两版步骤分法不一样时（比如一步拆成了三步），页面按新版的步骤排，旧版才有的单独列。引擎按编号对：步骤换过先后、同一个号成了两件事的，页面写明「不是同一步」或「换过号」，只把同名的两步并排放，不列逐条的对比；同名的不止一步时分不清是哪个，照实说。

## 拼装页

地址是 `/assemble`，入口页有按钮。把件拖到一起，孔对孔、面贴面会吸上，一步一步记下来。还不能存，刷新就没了。窄屏不能拼。

放自己的零件要靠这台电脑上的 `pac serve`：把 STEP 文件或文件夹拖进来，它量好特征、做好网格再还给页面（`src/assemble/useParts.ts`），文件不出这台电脑。没连着它就只有样例第 14 步的零件，想放自己的，页面会指到 `/setup`：怎么在自己电脑上装。

零件清单底下的「标准件…」能搜、能挑螺丝、销、螺母、轴承和两种舵机，点按钮或把图拖到台上。每个数写着从哪来，没量过的直说。交给引擎时只说库里的编号，尺寸和准不准由引擎的库说。网站上也能放，只是没有事先查好的结果，写没查。

网站上没有检查程序，样例照着拼的 5 步（`src/assemble/guide.ts`）用的是事先查好的结果，存在 `public/parts/walle_step14.checks.json`，页面上写明是事先查好的。摆得和存的不一样就是没查，不拿相近的顶上（`src/assemble/kept.ts`）。重出一份：`npm run keep`（要 uv，几分钟）。引擎改了、结论和存的不一样，`tests/test_kept.py` 会报。

拼装页和报告页的结果卡是同一个（`src/ui/GistCard.tsx`）：外面只有结论、为什么一句、怎么办一句、还有几项没查，其余点开看。句子都是引擎写的，挑哪一句、截多长在 `src/model/gist.ts`；一步里只要还有没查的，就不写「能装」。引擎说「未查」「余量小」「通过」，页面说「没查」「空隙小」「能装」（一条的叫「没问题」），叫法都在 `src/model/model.ts`。

松手就查要靠这台电脑上的 `pac serve`，从它给的地址打开（`docs/serve-check.md`）。别处打开的，比如公开的网站，一个请求也不发，每一步都写未查。

- 位置只由 `pac features` 量的特征算（`src/assemble/mate.ts`，双精度，不经过网格）。认不准的地方（`certain: false`）不自动吸，要人点「用它对位」或者在「对位…」里选。
- 「对位…」清单里，孔和轴按直径叫，平面按朝哪边、离外边多深叫（`src/assemble/names.ts`）；清单里选的和 3D 里点的是同一份（`src/assemble/align.ts`）。
- 吸上以后没定的几样（插多深、转多少……）照实写着，记下时算人摆的，不当成定了。
- 装在一起的几个件只能一起挪，还不能整摊再去对别的件。
- 交给引擎的台面在 `src/assemble/ask.ts`：一次只交要查的这一步所在的那一摊，坐标相对底座，整摊挪不用重查。底座、放还是压、从哪边进、扶着谁没人说过就是猜的，写明「猜的」，能改；松紧和扶着谁由引擎先看一眼台面来猜，松紧猜不出的一次问一个孔，没答的不交，那几项就是未查。
- 一次只查一步，样子变了旧的就停（`src/assemble/checker.ts`）。结果跟着样子走，撤销回到查过的样子不用再查。
- 标准件 `public/library/` 由 `tools/export_library.py` 从 `src/pac/library` 写出来，再 `npm run add-library` 压缩放好，用法在文件头上。库改了要重出一份，忘了的话 `tests/test_web_library.py` 会报。
- 样例零件 `public/parts/walle_step14.json` 由 `tools/export_parts.py` 写出来，用法在文件头上。

## 部署

纯静态，放到任何静态托管都行，不要后端、数据库和环境变量。

1. `npm ci && npm run build`，得到 `dist/`。上传整个文件夹：`index.html`、`assets/`、`library/`、`meshes/`、`parts/`、`reports/`。
2. 找不到的路径回退到 `index.html`，状态码 200。报告的地址是 `/r/<编号>`、`/r/<编号>#<问题号>`、`/r/<编号>..<编号>`，磁盘上没有这些文件。
3. 缓存：`assets/`、`meshes/` 的文件名跟着内容走，可以缓存一年（`immutable`）；`index.html` 和 `reports/` 每次都要问一下有没有新的（`no-cache`）。
4. 开压缩（gzip 或 brotli）。`.glb` 已经压过，不用再压。类型给 `model/gltf-binary`，没有的话 `application/octet-stream` 也行。
5. 不放在域名根下时，打包用 `npm run build -- --base=/子路径/`。

nginx 的例子：

```nginx
root /path/to/dist;
gzip on;
gzip_types text/css application/javascript application/json;
location /assets/ { add_header Cache-Control "public, max-age=31536000, immutable"; try_files $uri =404; }
location /meshes/ { add_header Cache-Control "public, max-age=31536000, immutable"; try_files $uri =404; }
location /reports/ { add_header Cache-Control "no-cache"; try_files $uri =404; }
location / { add_header Cache-Control "no-cache"; try_files $uri /index.html; }
```

放好以后看三处：打开 `/`；直接打开 `/r/<样例编号>` 并刷新；打开一个不存在的编号，页面要说没找到。

页面不连外网，不带统计。「最近打开过的」只存在看的人自己的浏览器里。

## 代码怎么放

| 位置 | 内容 |
|---|---|
| `src/model/` | 报告 → 页面用的数据。纯函数，全部有测试 |
| `src/model/interim.ts` | 引擎还没给的字段，先在这一处补 |
| `src/assemble/` | 拼装页：位置怎么算（`mate.ts`）、拖到哪该吸哪（`near.ts`）、台上现在什么样（`table.ts`），都不认识画面；和本机检查程序说话的只有 `service.ts`；另有这一页自己的组件 |
| `src/ui/` | 组件。只吃数据，不发请求、不碰路由 |
| `src/three/` | 3D：读模型、剖面封口、描边、镜头。没人动时不画 |
| `src/pages/` | 页面和取数据 |
| `public/reports/`、`public/meshes/` | 公开样例 |
| `public/parts/` | 拼装页的样例零件和量好的特征 |
| `public/library/` | 标准件：尺寸、出处、特征和模型 |
| `public/reports/compare/` | 引擎对比公开样例的结果，同一套的两版两个方向都有 |
| `tests/compare/` | 引擎对比 `tests/reports/` 的结果 |
| `tests/reports/` | 13 份真报告：第 14 步原样、8 种改法、没写完整计划的旧写法，和要求确认过之后的三种情况（没变、变过、记录坏了） |

第 14 步的样例和 `tests/reports/` 由 `tools/export_samples.py` 用真引擎跑出来；整条右臂的两份是引擎查 `fixtures/walle_arm_new`、`fixtures/walle_arm_old` 的结果，网格用 `export_meshes.py` 补上。样例都用 `add-report` 放进来。改过的零件每次导出文件里带时间，重跑一遍编号会变。

## 许可

代码 Apache-2.0。样例和第三方库的出处、许可见 `THIRD_PARTY_NOTICES.md`。
