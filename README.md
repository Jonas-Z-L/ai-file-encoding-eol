# AI 写的新文件在 Windows 上是坏的

**30 秒列出「编辑器里正常、机器上坏掉」的文件，并一次修好，不用再靠 hex 猜编码**

## 你会遇到的情况

Cursor / Claude Code 在 Windows 上写新文件，常常存成 UTF-16 LE、把 UTF-8 BOM 抹掉、或把 CRLF 改成 LF。聊天窗口里代码完全正确，落盘后 `node --check` 报 `SyntaxError: Invalid or unexpected token`、`tsc` 报非法字符、`psql` 报 SQL 开头语法错误；`git diff` 则把整个文件标成重写，你看不出到底改了几个字。修一次，下一次 Agent 又写坏一次。

## 为什么现成做法不够

`files.encoding`、`.editorconfig`、甚至规则文件里写死「always UTF-8」都拦不住写入管线；官方论坛确认这是 Windows 上的已知问题，且没有修复时间。而 git 的提示只会说「整个文件都变了」，不告诉你是编码变了、还是换行变了、还是多了个 BOM。结果是每次都要人肉 hex 看 `0x00` 才定位得到，token 和时间全花在修同一个 bug 上。

## 30 秒用起来

1. 把仓库根目录的 `encoding_audit.py` 存到你项目里（或直接 `curl -O` 拿这个文件），零依赖，Python 3.8+ 就能跑。
2. 跑 `python3 encoding_audit.py`：按目录扫文本文件，逐条报 UTF-16、BOM、换行混用、缺末尾换行。
3. 跑 `python3 encoding_audit.py --fix`：统一成 UTF-8，换行保持原样；要强制 LF 就加 `--eol lf`。
4. 再跑一次，命中应为 0；此时 `git diff` 只剩真实改动，不再整文件翻红。
5. 把它挂成 pre-commit 或 CI 的第一步，Agent 每次写完都会被同一道闸门挡一次。

```yaml
# .pre-commit-config.yaml
- repo: local
  hooks:
    - id: encoding-audit
      name: encoding / EOL audit
      entry: python3 encoding_audit.py
      language: system
      pass_filenames: false
```

## 判定标准

| 现象 | 报什么 | 为什么会炸 | `--fix` 怎么处理 |
| --- | --- | --- | --- |
| 文件头 `EF BB BF` | `UTF-8 BOM` | 部分解析器把 BOM 当第一个字符，报 unexpected token | 去掉 BOM，转 UTF-8 无 BOM |
| 文件头 `FF FE` / `FE FF` | `UTF-16 LE/BE BOM` | 按 UTF-8 读出来全是乱码或 `\0` | 按 BOM 指定字节序解码，转 UTF-8 |
| 大量 `0x00` 交替、无 BOM | `疑似 UTF-16（无 BOM，判定 utf-16-le/be）` | Agent 用了 UTF-16 却没写 BOM，编辑器能猜出来、编译器不能 | 两种字节序都试解码，按可读字符比例选对的再转 |
| 同时存在 `CRLF` 和 `LF` | `换行混用 CRLF=n/LF=m` | 差异工具整文件翻红，shell 脚本里的 `\r` 会让 `#!/bin/bash` 失效 | 统一成一种；`--eol` 不给就保留原样（混用收敛为 LF） |
| 末尾没有换行 | `缺末尾换行` | diff 显示 `\ No newline at end of file`，多文件拼接时粘成一行 | 补一个与目标换行一致的结尾 |
| 含非法 UTF-8 字节 | `非法 UTF-8 字节` | 二进制混进文本文件，或源文件其实是 GBK | **不改**，列进「需人工确认」并返回退出码 2 |

## 常见问题（误报怎么读）

1. **它说「疑似 UTF-16」但我的文件明明能打开。** 编辑器（VS Code / Notepad++）会自动猜编码，所以人看着正常；编译器不猜。看报的 `判定 utf-16-le` 还是 `utf-16-be`，`--fix` 会按这个转；若报「字节序无法判定」，说明两种解法都可读，脚本故意不动，请手动另存为 UTF-8。
2. **`--fix` 会不会把我文件改坏？** 只在编码能严格解码时才写；解不出来的（非法 UTF-8、字节序判不出）一律不覆盖，单独列出并返回退出码 2。想先看清楚再动手，就先跑一遍不加 `--fix` 的。
3. **结束码怎么看？** `0` 干净或全部修好；`1` 有命中但没修；`2` 有文件需要人工确认（或参数用错）。CI 里建议 `--fix` 后重跑一次，用第二次的 `0` 作为通过条件。
4. **为什么 `git diff` 显示整个文件都变了？** 编码或换行变了，git 逐字节比不了，就把每一行都当改动。修完之后 diff 只剩真实改动——这也是判断「修没修干净」的最快办法。
5. **UTF-8 BOM 到底该不该留？** 一般项目不要。只有 Excel 打开的 CSV、部分 Windows 老工具需要；要留就显式排除那个目录：`--exclude 'exports/*.csv'`。
6. **团队一半人用 CRLF 一半人用 LF 怎么办？** 别让脚本去猜，用仓库根 `.gitattributes` 定规矩：`* text=auto eol=lf`，需要 CRLF 的单独写 `*.bat text eol=crlf`。脚本只负责把已经写坏的收敛回来。
7. **会不会扫到 `node_modules`、构建产物、截图？** 默认跳过 `.git` / `node_modules` / `.venv` / `dist` / `build` 等目录，只按扩展名收文本文件；再要排除就 `--exclude 'vendor/*' '*.min.js'`。
8. **为什么提示「需人工确认」的文件没被修？** 说明那个文件本来就不是 UTF-8（常见是 GBK 或二进制混入）。强行转会把中文变问号，所以脚本只报告不动手；确认原编码后先另存成 UTF-8，再跑一遍就干净了。

## 文件

- `encoding_audit.py` — 单文件审计器（仓库根目录）：认 UTF-16 / BOM / 换行混用 / 缺末尾换行 / 非法字节，能 `--fix` 一次性收敛，支持 `--exclude` 与 `--json`，带退出码可直接进 CI。

## 边界

- 只在本地跑，读代码、打印结论；除显式加 `--fix` 外不改任何文件。
- 不联网、不上传任何内容；示例里的路径、编码问题都是通用假值。
- 结论以「有/没有、几处、哪一行」回答，避免看完还得自己判断。

## English

`ai-file-encoding-eol` is a single-file, dependency-free audit for the files AI agents write on Windows.
It flags UTF-16 (with or without BOM), stray UTF-8 BOMs, mixed CRLF/LF, and missing trailing newlines —
the four things that make `node --check`, `tsc` or `psql` fail on a file that looks correct in the editor,
and make `git diff` mark the whole file as rewritten.

Run `python3 encoding_audit.py` for a report, `--fix` to normalize to UTF-8, `--eol lf|crlf` to force a line
ending, `--exclude` to skip paths, `--json` for machine-readable output. Files that cannot be decoded
strictly are never overwritten — they are listed separately and the run exits with code 2.

Exit codes: `0` clean (or fully fixed), `1` problems found and not fixed, `2` files needing manual review.

## 适合谁

在 Windows 上用 Cursor / Claude Code / Copilot 写代码、被「编辑器里正常、跑起来报错」坑过一次以上的人；以及要给 AI 提交加一道编码闸门的团队。

## 许可

MIT
