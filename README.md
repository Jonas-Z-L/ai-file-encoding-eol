# AI 写的新文件在 Windows 上是坏的

**30 秒列出「编辑器里正常、机器上坏掉」的文件，并一次修好，不用再看 hex 猜编码**

## 你会遇到的情况

Cursor / Claude Code 在 Windows 上写新文件，常常存成 UTF-16 LE、把 UTF-8 BOM 抹掉、或把 CRLF 改成 LF。聊天窗口里代码完全正确，落盘后 node --check 报 SyntaxError: Invalid or unexpected token、tsc 报非法字符、psql 报 SQL 开头语法错误；git 则把整个文件标成重写，你看不出到底改了几个字。修一次、下一次 Agent 又写坏一次。

## 为什么现成做法不够

files.encoding、.editorconfig、甚至规则文件里写死「always UTF-8」都拦不住写入管线；官方论坛确认这是 Windows 上的已知问题且没有修复时间。而 git 的提示只会说「整个文件都变了」，不告诉你是编码变了。结果是每次都要靠人肉 hex 看 0x00 才定位得到，token 和时间全花在修同一个 bug 上。

## 30 秒用起来

1) 把 encoding_audit.py 放进仓库，零依赖，Python 3.8+ 即可跑。
2) 跑 python3 encoding_audit.py，它按目录扫文本文件，逐条报：UTF-16、BOM、换行混用、缺末尾换行。
3) 跑 python3 encoding_audit.py --fix 统一成 UTF-8 + 项目换行（默认保留原换行，--eol lf 强制 LF）。
4) 修完重跑一次应为 0；此时 git diff 只剩真实改动，不再整文件翻红。
5) 挂到 pre-commit 或 CI 的第一步，Agent 每次写完都会被同一道闸门挡一次。

## 文件

- `encoding_audit.py` — 一个单文件审计器：能认 UTF-16/BOM/换行混用/缺末尾换行，能 --fix 一次性收敛，带退出码可直接进 CI

## 边界

- 只在本地跑，读代码、打印结论；除显式加 `--fix` 外不改任何文件。
- 不联网、不上传任何内容；需要联网的地方会在正文里写清楚。
- 结论以「有/没有、几处、哪一行」回答，避免看完还得自己判断。

## 适合谁

在做 ai-coding, encoding, windows 相关的事、被同一个坑坑过一次以上的人。

## English

`ai-file-encoding-eol` is a single-file, dependency-free checker for ai-coding, encoding, windows.
Drop it into your repo and run it before you commit: it prints the problem with file names and
line numbers, and exits non-zero, so a pre-commit hook or CI step can gate on it.

## 许可

MIT
