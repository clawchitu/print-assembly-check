# 参与 / Contributing

Issues and pull requests are welcome in Chinese or English.

## 最有用的反馈 / The most useful report

**误报通过**：实际装不上、压不动、拆不出，它却说通过。请附上能复现的装配包（或一段画零件的 build123d 代码）和实际发生了什么。
A **false pass**: the parts do not go together and the check says they do. Please attach a package that shows it (or a few
lines of build123d) and what really happened. Only attach parts you may share: issues are public.

## 开发 / Development

```bash
uv sync
uv run pytest -q -n 4                                     # one to a few minutes
uv run pac check fixtures/walle_step14 --step 14
```

- 代码在 `src/pac/`：`package.py` 读说明，`context.py` 是一次压入的几何，`fits.py`、`locating.py`、`removal.py` 是各项检查，`engine.py` 汇总报告。
- 小测试用 `tests/synth.py` 拼几块板；真实零件的对照题在 `tests/test_contrasts.py`。

## 规矩 / Rules

1. **未查不算通过。** 缺数据、算不出来的，报「未查」并写明缺什么。Unknown is never a pass.
2. 改行为就要加测试，而且这个测试在改动前会失败。Every change in behaviour comes with a test that fails without it.
3. 新的界限写成常量，注明来源：实测、图纸，还是估的。New limits are named constants with their source.
4. 不猜没有数据的东西，比如压入力。Do not guess what there is no data for.
5. 借来的代码保留许可和出处，记进 `THIRD_PARTY_NOTICES.md`。Borrowed code keeps its licence and source, listed there.
6. 同样的输入会得出不同的状态、分类或数字，`src/pac/report.py` 的 `RULES` 就加 1，并在 `RULES_CHANGED` 写一句改了哪条；动作检查的是 `moves.py` 的 `RULES`。
   When the same input gets another status, category or number, raise `RULES` and say in `RULES_CHANGED` what is judged otherwise.

## 提 PR / Pull requests

从 `main` 开分支，一个 PR 只做一件事，按模板填。CI 要绿，再经过评审才合并（squash）。评审规则在 [REVIEW.md](REVIEW.md)。
Branch from `main`, one thing per pull request, fill in the template. CI has to be green and the change is reviewed under the
rules in [REVIEW.md](REVIEW.md) before it is squash-merged.

提交的内容按本仓库的 Apache-2.0 许可发布。Contributions are licensed under Apache-2.0 like the rest of the repository.

## 版本 / Versions

按[语义化版本](https://semver.org/lang/zh-CN/)。1.0 之前，次版本号变了，报告格式和判定就可能变。改动写进 [CHANGELOG.md](CHANGELOG.md) 的「未发布」。
[Semantic versioning](https://semver.org/). Before 1.0 a new minor version may change the report format and the verdicts.
