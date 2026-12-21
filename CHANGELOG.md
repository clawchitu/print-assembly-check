# 更新记录 / Changelog

格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本号按[语义化版本](https://semver.org/lang/zh-CN/)。

## 未发布 / Unreleased

还没有正式发布过版本。第一个正式版本等整条手臂的考题通过后再发。
Nothing has been released yet. The first release waits until the checks pass their exam on a whole robot arm.

### 有了 / Added

- 装配包格式 `pac.assembly/2`：零件 STEP、尺寸和来源、孔、步骤，加上版本名和整套装配的完整计划。`/1` 照样能读。
- 沿一根直轴压销或螺丝的检查：销和孔对说明、整段直插、每层配合、几处紧配合同时压、找孔、反向顶出；活动件的定位。
- 三种结果：通过、不通过、未查。未查不算通过。
- 考题：整条右手臂的两个版本，和 10 道已知有问题的题；引擎还查不出的题标着「预期失败」，查出一道去掉一道。装配包可以先写还不会查的内容，用到的动作报未查。
- 成组的螺丝和孔只写一条（`patterns`、`repeat`），逐颗检查，摘要里相同的合并成一行。视线、打印后松紧这两样还不会查的，在第一行单独数。
- 命令行 `pac check` 和本机 MCP 服务 `pac-mcp`，写出 `report.json`、`summary.md` 和剖面图。
- 考题：小布同学右手第 14 步，连同改过一处的对照版本。
- 报告 `pac.report/2`：报告号就是结果内容的指纹，改过的报告读不进来；记下规则版本和每个文件的实际指纹。
- 报告写明整套一共几步、查了几步、其余为什么没查；整套只有全部查全、全部通过才算通过。
- 不通过分四类：装不上、难装、拆不出、余量小。每份报告有一句话结论；办法单独列出，写明引擎有没有算过。
- 报告按报告号存在本机，`pac report`、`pac reports` 和 MCP 的 `get_report` 可以取回，也可以只取一条的全部证据。
- 要求（配合、必查的动作、固定方式、尺寸来源、界限）由人用 `pac baseline accept` 确认一次；以后变了，报告第一行就写出来，整套不会算通过。
- 对比两份报告：`pac compare`、MCP 的 `compare_reports`。不通过变通过、要求又没变，才算解决；有新增、少查、要求变了就停下来让人看。
- 每条不通过都带上量到的数、用的界限和它的来历、出问题的点的坐标。
