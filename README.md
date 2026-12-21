# print-assembly-check

3D 打印件的装配检查：打印之前先在电脑里装一遍，把「装不上、压不动、拆不出、找不到孔」报出来。
给 AI 用（本地 MCP），也给人看（中文摘要 + 剖面图）。

现在是第一周：只做一根销——小布同学右手第 14 步的左 A 销。

## 它查什么

对一个「沿轴压销」的步骤：

| 检查 | 怎么判断 |
|---|---|
| 销和说明对得上 | 模型里的销在不在说明写的轴线上，直径、长度和规格一不一致 |
| 孔和说明对得上 | 沿销轴**逐段**找孔（同一零件同一根轴上的两段孔分开对），量孔径、位置、有没有被封住；销还穿过没写进说明的孔时报未查 |
| 整段直插 | 沿销轴扫销的实际外形，从入口上方一路压到底；只有写了紧配合、自攻的孔壁允许有一点过盈；第一次碰到东西的位置二分定位到 0.01 mm |
| 每层配合 | 孔径对销径（按最坏情况），分紧 / 滑 / 松；只按设计值，没有试片数据不报打印后松紧 |
| 压不压得动 | 一根销有几处紧配合、各多长；**不猜压入力** |
| 找孔 | 每层入口能容许偏多少；活动件不扶的时候能横着跑多远（真的在模型里推它）；孔口有没有导向 |
| 反向顶出 | 两个方向：工具伸不伸得进、销退不退得出、工具够不够长；不行就一层层试拆挡路的件再查；只看刚装完这一步时 |
| 视线 | 本周不做，报「未查」 |

每一项都是 **通过 / 不通过 / 未查**。缺数据、文件版本不对、算不出来的，一律未查；未查不算通过。

## 用法

```bash
uv sync
uv run pac check fixtures/walle_step14 --step 14          # 中文摘要 + report/ 下的 report.json、剖面图
uv run pytest -q                                          # 对照题、反例、假通过的回归测试都在这里
```

### 接到 AI（MCP）

本地 stdio 服务，只有一个工具 `check_assembly(package_dir, step=None, out_dir=None, images=True)`。

```json
{
  "mcpServers": {
    "print-assembly-check": {
      "command": "uv",
      "args": ["run", "--directory", "/path/to/print-assembly-check", "pac-mcp"]
    }
  }
}
```

一次调用返回：总结果、每一项的三态结果、中文摘要，以及写出来的 `report.json`、`summary.md`、`section_<步骤>.png`（沿销轴剖开 + 每层横剖）的路径。

## 装配包

一个文件夹：零件 STEP + `assembly.json`。格式见 [docs/assembly-format.md](docs/assembly-format.md)。

## 局限（第一周）

- 只查沿一根直轴的插入；不查转着装、斜着装。
- 定位只查平移，不查绕别的点的转动。
- 视线、手够不够用、工具转不转得动都没做。
- 打印偏差没有试片数据时只报设计值。

## 许可

代码 Apache-2.0（`LICENSE`）。部分几何代码改编自 OpenAI community-plugins 的 physical-engineering（Apache-2.0），见 `THIRD_PARTY_NOTICES.md`。
`fixtures/walle_step14/` 的模型来自 小布同学（xiaobu-robot），CC BY-NC-SA 4.0。
