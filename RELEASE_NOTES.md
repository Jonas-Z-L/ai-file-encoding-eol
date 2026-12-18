v1.0.0 — 首次发布

- 落地 `encoding_audit.py`：一个单文件审计器：能认 UTF-16/BOM/换行混用/缺末尾换行，能 --fix 一次性收敛，带退出码可直接进 CI
- 覆盖的坑：Cursor / Claude Code 在 Windows 上写新文件，常常存成 UTF-16 LE、把 UTF-8 BOM 抹掉、或把 CRLF 改成 LF。聊天窗口里代码完全正确，落盘后 node --check 报 SyntaxError: Invalid or unexpected token、tsc 报非法字符、psql 报 SQL 开头语法错误；git 则把整个文件标成重写，你看不出到底改了几个字。修一次、下一次 Agent 又写坏一次。
- 用法与边界见 README。
