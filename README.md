[English](README.en.md) | 中文

# print-assembly-check

[![ci](https://github.com/clawchitu/print-assembly-check/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/clawchitu/print-assembly-check/actions/workflows/ci.yml)
[![license](https://img.shields.io/badge/license-Apache--2.0-blue)](LICENSE)

**3D 打印件的装配检查：打印之前先在电脑里装一遍。** 装不上、压不动、找不到孔、拆不出来，都先报出来。
给 AI 用（本地 MCP），也给人看（中文摘要 + 剖面图）。

![一根 Φ2 销穿过护板、连杆、顶板的剖面图](docs/images/section_14c.png)

上图是仓库自带的例子：把一根 Φ2×12 的销压过三层零件。它查出三个问题：

- 护板和顶板两处都是紧配合，要同时压过去。
- 中间的连杆没有定位，不用手扶住，孔就会跑偏，销可能找不到孔。
- 销装进去以后顶不出来，下面被舵机挡着。

## 不装 Git 和 Node，一行打开

想在网页里拼自己的零件，照[怎么装](https://assembly.haoqianglyu.com/setup)贴一行（Mac、Windows 各一行）。现在是试用版。

## 五分钟跑起来

要先装 [uv](https://docs.astral.sh/uv/)。它会自己准备 Python 3.12。

```bash
git clone https://github.com/clawchitu/print-assembly-check
cd print-assembly-check
uv sync
uv run pac check fixtures/walle_step14 --step 14
```

终端里是中文摘要。`fixtures/walle_step14/report/` 里是 `report.json`、`summary.md` 和剖面图。

退出码：0 全部通过，1 有不通过，2 没有不通过但有未查，3 输入或参数有问题，4 程序自己出错。3 和 4 都没有检查结果。
现在有压销步骤时最好也是 2，因为视线和打印后的松紧还不会查，一律报未查。

想从一个更小的例子学怎么写装配包，看 [examples/](examples/)。

## 接到 AI（MCP）

本机 stdio 服务，有五个动作：

- `check_assembly(package_dir, step, out_dir, images)`：查一遍装配。
- `get_joints(package_dir)`：哪里会转、哪边是正、限位多少、动作表怎么写。
- `check_motion(package_dir, motion, sweep)`：查一段动作碰不碰、超没超限位、舵机托不托得住；`sweep` 是每个关节单独转到头。
- `get_report(report, issue)`：按报告号取回以前的报告，或其中一条的全部证据。
- `compare_reports(base, head)`：比较改之前和改之后。

教 AI 怎么写装配包、怎么说结果的 skill 在 [skills/print-assembly-check](skills/print-assembly-check/SKILL.md)：把这个文件夹放进 AI 工具的 skills 目录。

没有一个动作能改装配包，或者替人确认要求。在 AI 客户端的 MCP 配置里加：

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

检查全在你的电脑上算，不上传文件。但接的如果是云端 AI，它会读到结果里的尺寸，也可能读到剖面图和零件文件。

## 能查什么

现在只查一类动作：**沿一根直轴，把销或螺丝压进去**。

| 检查 | 怎么判断 |
|---|---|
| 销、孔和说明对得上 | 模型里的位置、直径、长度和说明一不一致；同一零件同一根轴上的几段孔分开对；孔有没有被封住 |
| 整段直插 | 沿轴一路压到底，第一次碰到东西的位置精确到 0.01 mm |
| 每层配合 | 按尺寸范围里最坏的情况，分紧、滑、松 |
| 压不压得动（螺丝写「拧不拧得动」） | 几处紧配合会同时压、各多长 |
| 找孔 | 每层入口容许偏多少，销和活动件实际会偏多少 |
| 反向顶出（螺丝写「取不取得出来」） | 工具伸不伸得进、够不够长，销退不退得出，要先拆哪些件 |
| 留不留得住 | 螺丝、紧销咬在它里面，或者套在销上、两头都有过不去的大盘，或者它被围死，才算通过；直着拉得出来就不通过；说不准的，请人看一眼 |

每一项都是 **通过 / 不通过 / 未查**。缺数据、文件版本不对、算不出来的，一律未查。**未查不算通过。**

## 不能查什么

- 转着装、斜着装、卡扣、线和插头。
- 件放到位的路线：只看放好以后重不重叠。
- 视线、打印出来以后的松紧：还不会查，每个压销或拧螺丝的步骤都报未查。
- 靠胶、卡扣、磁铁、重力留住的：力不算，写了 `secured_by` 报未查。
- 压入力：不猜。「压不压得动」通过，只表示没有几处紧配合同时压、过盈没超限，不表示力气够。
- 手够不够得着：只有插头查，手的大小是估的；别的动作不查，报告里也不会提。
- 强度、寿命。
- 动起来以后线会不会被夹，起步急停的冲力，夹不夹得住，齿轮转起来齿和齿碰不碰。写了关节的，动起来件和件碰不碰、舵机停着托不托得住、线够不够长能查：`pac motion check`，见 [docs/motion-format.md](docs/motion-format.md)。
- 活动件只算平移，不算绕着别的点转。

已知的小缺口记在 [docs/TODO.md](docs/TODO.md)。它是打印前的一道筛子，不能代替试装。

## 装配包

一个文件夹：零件 STEP（摆在装好后的位置）+ `assembly.json`（尺寸、孔、步骤）。格式见 [docs/assembly-format.md](docs/assembly-format.md)。会转的地方怎么写见 [docs/motion-format.md](docs/motion-format.md)。写出来的报告见 [docs/report-format.md](docs/report-format.md)。`pac features <零件.step>` 列出一个零件上的孔、轴、平面，见 [docs/features-format.md](docs/features-format.md)。`pac serve` 在本机开一个页面，把 STEP 拖进去就能看，见 [docs/serve.md](docs/serve.md)。常见螺丝和销的尺寸见 [docs/library.md](docs/library.md)。
结论靠这份说明，说明写错，结论就跟着错。

## 参与

[CONTRIBUTING.md](CONTRIBUTING.md) 写了怎么跑测试、怎么提 PR。最想收到的是**误报通过的例子**：实际装不上，它却说能装。
改动记在 [CHANGELOG.md](CHANGELOG.md)，安全问题看 [SECURITY.md](SECURITY.md)。

## 许可

Apache-2.0，包括 `fixtures/` 里的例子零件，可以商用。借来的代码和零件的出处见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
