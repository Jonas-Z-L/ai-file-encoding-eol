#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""encoding_audit.py — 找出"编辑器里看着正常、跑起来就炸"的文件。

用法：
    python3 scripts/encoding_audit.py                 # 扫整个仓库
    python3 scripts/encoding_audit.py src app.py      # 只扫指定路径
    python3 scripts/encoding_audit.py --fix           # 统一成 UTF-8 + 项目换行
    python3 scripts/encoding_audit.py --fix --eol lf  # 强制 LF

判什么：
    - 带 BOM（UTF-8 BOM / UTF-16 LE / UTF-16 BE）
    - 实际是 UTF-16（大量 0x00 交替字节）
    - 换行混用（CRLF / LF / CR 同时出现）
    - 有没有末尾换行（很多工具链会因此报 diff）
退出码：0 干净，1 有问题，2 用法错误。
"""
import argparse
import os
import sys

SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "dist", "build", "__pycache__", ".idea", ".next"}
TEXT_EXT = {
    ".py", ".js", ".jsx", ".ts", ".tsx", ".json", ".md", ".txt", ".yml", ".yaml",
    ".css", ".scss", ".html", ".sql", ".sh", ".ps1", ".bat", ".go", ".java", ".rb",
    ".toml", ".ini", ".cfg", ".env", ".gitignore", ".gitattributes", ".editorconfig",
}


def sniff(path):
    raw = open(path, "rb").read()
    if not raw:
        return None
    issues, enc, eols = [], "utf-8", {"crlf": 0, "lf": 0, "cr": 0}
    if raw.startswith(b"\xef\xbb\xbf"):
        issues.append("UTF-8 BOM")
    elif raw.startswith(b"\xff\xfe"):
        issues.append("UTF-16 LE BOM")
        enc = "utf-16-le"
    elif raw.startswith(b"\xfe\xff"):
        issues.append("UTF-16 BE BOM")
        enc = "utf-16-be"
    else:
        nul = raw.count(b"\x00")
        if len(raw) > 40 and nul > len(raw) * 0.2:
            issues.append("疑似 UTF-16（无 BOM）")
            enc = "utf-16-le" if raw[:2] in (b"#\x00", b"<\x00", b"{\x00") else "utf-16-be"
    body = raw.decode(enc, errors="replace")
    crlf = body.count("\r\n")
    lf = body.count("\n") - crlf
    cr = body.count("\r") - crlf
    eols = {"crlf": crlf, "lf": lf, "cr": cr}
    kinds = [k for k, v in eols.items() if v]
    if len(kinds) > 1:
        issues.append("换行混用 " + "/".join("%s=%d" % (k.upper(), eols[k]) for k in kinds))
    if body and not body.endswith("\n"):
        issues.append("缺末尾换行")
    return {"issues": issues, "enc": enc, "eol": kinds[0] if len(kinds) == 1 else "mixed"}


def iter_files(paths):
    for p in paths:
        if os.path.isdir(p):
            for root, dirs, files in os.walk(p):
                dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
                for f in files:
                    fp = os.path.join(root, f)
                    if os.path.splitext(f)[1].lower() in TEXT_EXT or f in TEXT_EXT:
                        yield fp
        elif os.path.isfile(p):
            yield p


def fix(path, info, eol):
    body = open(path, "rb").read().decode(info["enc"], errors="replace").lstrip("\ufeff")
    body = body.replace("\r\n", "\n").replace("\r", "\n")
    if eol == "crlf":
        body = body.replace("\n", "\r\n")
    tail = "\r\n" if eol == "crlf" else "\n"
    if not body.endswith(tail):
        body += tail
    open(path, "wb").write(body.encode("utf-8"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("paths", nargs="*", default=["."])
    ap.add_argument("--fix", action="store_true")
    ap.add_argument("--eol", choices=["lf", "crlf", "keep"], default="keep")
    a = ap.parse_args()
    paths = a.paths or ["."]

    bad, fixed = [], 0
    for fp in iter_files(paths):
        try:
            info = sniff(fp)
        except (OSError, UnicodeError):
            continue
        if not info or not info["issues"]:
            continue
        bad.append((fp, info))
        if a.fix:
            target = info["eol"] if a.eol == "keep" and info["eol"] in ("lf", "crlf") else (
                "lf" if a.eol == "keep" else a.eol)
            fix(fp, info, target)
            fixed += 1

    print("扫了 %d 个文件，命中 %d 个" % (sum(1 for _ in iter_files(paths)), len(bad)))
    for fp, info in bad[:60]:
        print("  %-60s %s" % (fp, "; ".join(info["issues"])))
    if len(bad) > 60:
        print("  …… 还有 %d 个" % (len(bad) - 60))
    if a.fix:
        print("\n已修：%d 个（统一 UTF-8，换行按项目/参数）" % fixed)
    if bad and not a.fix:
        print("\n下一步：加 --fix 统一，然后把本脚本挂到 pre-commit；"
              "仓库根补一份 .gitattributes（见 README）。")
        return 1
    if bad and a.fix:
        print("\n修完重跑一次应为 0；再 git diff 只看真实改动，不再整文件翻红。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
