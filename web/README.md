# 装配台网页

看引擎写出来的检查报告：哪一步装不上、被谁挡、怎么办。纯静态页面，没有后端，不上传任何文件。

能做的：按编号打开报告；3D 转、切剖面、按动作播放；点一条问题，3D 标出位置；两版对比；把一条问题复制给自己的 AI。桌面和手机都能用。

还不能做：在网页上直接上传零件检查。报告要先用引擎查出来。

```bash
cd web
npm ci
npm run dev        # 打开终端里给的地址
npm test           # 单元测试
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

文件夹里要有 `report.json`、`assembly.json`；有 `meshes/<STEP 文件 sha256 前 12 位>.glb` 才有 3D。脚本会去掉报告里的本机路径，还有残留就报错不放行。

报告编号现在是内容的 sha256 前 12 位（`tools/report-id.mjs`）。引擎给了 `report_id` 以后直接用引擎的。

## 部署

地址是 `/r/<编号>`、`/r/<编号>#<问题号>`、`/r/<编号>..<编号>`。静态托管要把找不到的路径都回退到 `index.html`。

## 代码怎么放

| 位置 | 内容 |
|---|---|
| `src/model/` | 报告 → 页面用的数据。纯函数，全部有测试 |
| `src/model/interim.ts` | 引擎还没给的字段，先在这一处补 |
| `src/ui/` | 组件。只吃数据，不发请求、不碰路由 |
| `src/three/` | 3D：读模型、剖面封口、描边、镜头。没人动时不画 |
| `src/pages/` | 页面和取数据 |
| `public/reports/`、`public/meshes/` | 公开样例 |
| `tests/reports/` | 设计定稿时的 9 份真报告，验收数字以它们为准 |

样例由 `tools/export_samples.py` 用真引擎跑出来，再用 `add-report` 放进来。

## 许可

代码 Apache-2.0。样例和第三方库的出处、许可见 `THIRD_PARTY_NOTICES.md`。
