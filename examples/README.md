# 例子 / Examples

`two_plates.py` 用代码画两块板和一根 Φ2×12 的销，写成一个装配包。最适合拿来学 `assembly.json` 怎么写。
It draws two plates and a Φ2×12 pin and writes them as an assembly package: the smallest one to learn the format from.

```bash
uv run python examples/two_plates.py /tmp/good
uv run pac check /tmp/good                      # 没有不通过；视线和打印后的松紧是未查 / nothing fails, two items are unchecked

uv run python examples/two_plates.py /tmp/bad --both-tight
uv run pac check /tmp/bad                       # 两处紧配合要同时压：不通过 / two press fits at once: fail
```

真实的零件看 `fixtures/walle_step14/`：小布同学（xiaobu-robot）右手的一步，9 个件。
For real parts see `fixtures/walle_step14/`: one step of the right hand of xiaobu-robot, nine parts.
