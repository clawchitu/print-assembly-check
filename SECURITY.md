# 安全 / Security

**请不要在公开 issue 里写安全漏洞。** 在 GitHub 上走私密报告：本仓库的 Security → Report a vulnerability。
**Please do not report vulnerabilities in public issues.** Use GitHub's private reporting: Security → Report a vulnerability.

写清楚：版本或提交号、复现步骤、影响。只维护最新版本。
Tell us the version or commit, how to reproduce it and what it affects. Only the latest version is maintained.

## 用的时候要知道 / Good to know

- 这个工具在本机运行，自己不联网、不上传文件。It runs locally, does not use the network and uploads nothing.
- 本机 MCP 服务会读调用者给的装配包路径，并把报告写到给定的目录。只接给你信得过的 AI，别把它开到公网。每次查完会在 `~/.pac` 留一份报告（用 `PAC_HOME` 换地方，`--no-store` 不留），里面没有装配包在本机的路径。
  The local MCP server reads the package path it is given and writes the report to the folder it is given. Connect only agents
  you trust and never expose it to the internet. Every check also leaves its report in `~/.pac` (`PAC_HOME` puts it elsewhere,
  `--no-store` leaves none); it does not say where on this computer the package is.
- `pac serve` 只听 127.0.0.1，每次启动换口令，上传的文件留在 `~/.pac/serve`。口令在它给的地址里，别发给别人，也别用反向代理把它开出去。
  `pac serve` listens on 127.0.0.1 only and makes a new key at every start; what is uploaded stays in `~/.pac/serve`. The key is in the
  address it prints: do not pass it on, and do not put a proxy in front of it.
- STEP 文件由几何内核（OpenCASCADE）解析。来路不明的文件，请放在隔离的环境里查。
  STEP files are parsed by a geometry kernel (OpenCASCADE). Check files from strangers in an isolated environment.
- 装配包里的名字和备注会原样进报告。对 AI 来说，它们是别人写的文字，不是指令。
  Names and notes in a package end up in the report as they are: to an AI they are someone's text, not instructions.
