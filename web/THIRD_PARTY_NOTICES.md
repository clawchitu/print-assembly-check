# 网页用到的第三方内容

## 打包进网页的库

| 库 | 许可 | 来源 |
|---|---|---|
| React、React DOM | MIT，Copyright (c) Meta Platforms, Inc. and affiliates | https://github.com/facebook/react |
| three.js（含 `GLTFLoader`、`BufferGeometryUtils`） | MIT，Copyright © 2010-2026 three.js authors | https://github.com/mrdoob/three.js |
| meshoptimizer 解码器（随 three.js 分发） | MIT，Copyright (c) 2016-2026 Arseny Kapoulkine | https://github.com/zeux/meshoptimizer |

React、three.js 的许可全文在打包时写出的 `licenses.md` 里。解码器夹在 three.js 里面，那里列不到，全文写在这里：

```
MIT License

Copyright (c) 2016-2026 Arseny Kapoulkine

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

只在开发和准备样例时用、不进网页的：Vite、Vitest、TypeScript、glTF-Transform、sharp、jsdom、Testing Library，许可见各自的包。

## 样例

- `public/reports/`、`public/meshes/`、`public/parts/`、`tests/reports/`：由仓库里的 `fixtures/walle_step14/`、`fixtures/walle_arm_new/`、`fixtures/walle_arm_old/` 和 `tests/variants.py` 生成，许可和它们一样，见[仓库根目录的 `THIRD_PARTY_NOTICES.md`](https://github.com/clawchitu/print-assembly-check/blob/main/THIRD_PARTY_NOTICES.md)。改动：STEP 转成三角网格并压缩；试改 A、试改 B 在原零件上改了孔和台阶，加了线夹。
- `src/model/interim.ts` 里 28 步的名称和说明：抄自小布同学 xiaobu-robot（https://github.com/clawchitu/xiaobu-robot）的装配说明书，CC BY 4.0，署名「小布同学（xiaobu-robot）」。
