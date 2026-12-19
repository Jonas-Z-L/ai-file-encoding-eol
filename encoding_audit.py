#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""encoding_audit.py — 找出"编辑器里看着正常、跑起来就炸"的文件。

用法：
    python3 encoding_audit.py                    # 扫当前目录
    python3 encoding_audit.py src app.py         # 只扫指定路径
    python3 encoding_audit.py --fix              # 统一成 UTF-8（换行保持原样）
    python3 encoding_audit.py --fix --eol lf     # 统一成 UTF-8 + LF
    python3 encoding_audit.py --exclude 'vendor/*' '*.min.js'
    python3 encoding_audit.py --json             # 机器可读，给 CI 用

判什么：
    - 带 BOM（UTF-8 BOM / UTF-16 LE / UTF-16 BE）
    - 实际是 UTF-16 但没 BOM（大量 0x00 交替字节，按可读字符比例判字节序）
    - 换行混用（CRLF / LF / CR 同时出现）
    - 缺末尾换行

安全策略：
    - 只有显式 --fix 才写文件；解码失败或字节序判不出的文件一律不覆盖，单独列出。
    - 不联网、不上传内容。

退出码：0 干净（或全部修好），1 发现问题且未修，2 有文件无法自动判定编码 / 用法错误。
"""
import argparse
import fnmatch
import json
import os
import sys

SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "dist", "build", "__pycache__", ".idea", ".next"}
TEXT_EXT = {
    ".py", ".js", ".jsx", ".ts", ".tsx", ".json", ".md", ".txt", ".yml", ".yaml",
    ".css", ".scss", ".html", ".sql", ".sh", ".ps1", ".bat", ".go", ".java", ".rb",
    ".toml", ".ini", ".cfg", ".env", ".gitignore", ".gitattributes", ".editorconfig",
}
# 判 UTF-16 字节序时，认为"正常文本"的字符区间
TEXTY = set(range(0x20, 0x7F)) | set(range(0x0A, 0x0D)) | set(range(0x4E00, 0xA000))


def _text_score(s):
    """可读程度打分：正常字符加分，替换符和控制字符大幅扣分。"""
    if not s:
        return -1.0
    good = sum(1 for ch in s if ord(ch) in TEXTY)
    bad = s.count("\ufffd") * 4 + sum(1 for ch in s if ord(ch) < 0x20 and ch not in "\r\n\t") * 3
    return (good - bad) / float(len(s))


def _try_decode(raw, enc):
    try:
        return raw.decode(enc, errors="strict")
    except (UnicodeDecodeError, LookupError):
        return None


def sniff(path):
    """返回 {enc, issues, eol, decode_ok, reason}；干净文件 issues 为空。"""
    with open(path, "rb") as fh:
        raw = fh.read()
    if not raw:
        return None

    issues, enc, decode_ok, reason = [], "utf-8", True, ""
    if raw.startswith(b"\xef\xbb\xbf"):
        issues.append("UTF-8 BOM")
        body = raw[3:].decode("utf-8", errors="replace")
    elif raw.startswith(b"\xff\xfe"):
        issues.append("UTF-16 LE BOM")
        enc = "utf-16-le"
        body = _try_decode(raw, enc)
    elif raw.startswith(b"\xfe\xff"):
        issues.append("UTF-16 BE BOM")
        enc = "utf-16-be"
        body = _try_decode(raw, enc)
    else:
        nul = raw.count(b"\x00")
        if len(raw) >= 8 and nul > len(raw) * 0.15:
            # 无 BOM 的 UTF-16：两种字节序都试，按可读字符比例选
            le, be = _try_decode(raw, "utf-16-le"), _try_decode(raw, "utf-16-be")
            s_le = _text_score(le) if le is not None else -99
            s_be = _text_score(be) if be is not None else -99
            if max(s_le, s_be) > 0.5:
                enc = "utf-16-le" if s_le >= s_be else "utf-16-be"
                issues.append("疑似 UTF-16（无 BOM，判定 %s）" % enc)
                body = le if enc == "utf-16-le" else be
            else:
                issues.append("疑似 UTF-16（无 BOM，字节序无法判定）")
                enc, decode_ok = "", False
                reason = "无法判定 UTF-16 字节序，请手动确认后另存"
                body = ""
        else:
            body = _try_decode(raw, "utf-8")
            if body is None:
                body = raw.decode("utf-8", errors="replace")
                decode_ok = False
                reason = "不是合法 UTF-8（含非法字节），未自动修改"
                issues.append("非法 UTF-8 字节")

    if body is None:
        body, decode_ok = "", False
        reason = reason or "解码失败，未自动修改"

    crlf = body.count("\r\n")
    lf = body.count("\n") - crlf
    cr = body.count("\r") - crlf
    eols = {"crlf": crlf, "lf": lf, "cr": cr}
    kinds = [k for k, v in eols.items() if v]
    if len(kinds) > 1:
        issues.append("换行混用 " + "/".join("%s=%d" % (k.upper(), eols[k]) for k in kinds))
    if body and not body.endswith("\n"):
        issues.append("缺末尾换行")
    return {"enc": enc, "issues": issues, "eol": kinds[0] if len(kinds) == 1 else "mixed",
            "decode_ok": decode_ok, "reason": reason}


def _excluded(fp, excludes):
    base = os.path.basename(fp)
    for pat in excludes:
        if fnmatch.fnmatch(fp, pat) or fnmatch.fnmatch(base, pat):
            return True
    return False


def iter_files(paths, excludes):
    for p in paths:
        if os.path.isdir(p):
            for root, dirs, files in os.walk(p):
                dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
                for f in files:
                    fp = os.path.join(root, f)
                    if os.path.splitext(f)[1].lower() not in TEXT_EXT and f not in TEXT_EXT:
                        continue
                    if _excluded(fp, excludes):
                        continue
                    yield fp
        elif os.path.isfile(p):
            if not _excluded(p, excludes):
                yield p


def fix(path, info, eol):
    """按判定结果重写为 UTF-8。返回 True 表示已写入。"""
    if not info["decode_ok"] or not info["enc"]:
        return False
    with open(path, "rb") as fh:
        raw = fh.read()
    if info["enc"] == "utf-8" and raw.startswith(b"\xef\xbb\xbf"):
        raw = raw[3:]
    try:
        body = raw.decode(info["enc"], errors="strict")
    except (UnicodeDecodeError, LookupError):
        return False
    body = body.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    target = eol if eol in ("lf", "crlf") else (info["eol"] if info["eol"] in ("lf", "crlf") else "lf")
    if target == "crlf":
        body = body.replace("\n", "\r\n")
    tail = "\r\n" if target == "crlf" else "\n"
    if not body.endswith(tail):
        body += tail
    with open(path, "wb") as fh:
        fh.write(body.encode("utf-8"))
    return True


def main():
    ap = argparse.ArgumentParser(description="审计并修复文件编码 / 换行 / BOM 问题")
    ap.add_argument("paths", nargs="*", help="要扫的路径，默认当前目录")
    ap.add_argument("--fix", action="store_true", help="统一为 UTF-8 并补末尾换行")
    ap.add_argument("--eol", choices=["lf", "crlf", "keep"], default="keep",
                    help="fix 时的换行：keep 保留原样（混用的收敛为 LF）")
    ap.add_argument("--exclude", nargs="*", default=[], help="排除的 glob，如 'vendor/*' '*.min.js'")
    ap.add_argument("--json", action="store_true", help="输出 JSON，便于 CI 解析")
    a = ap.parse_args()
    paths = a.paths or ["."]

    files = list(iter_files(paths, a.exclude))
    bad, fixed, skipped = [], 0, []
    for fp in files:
        try:
            info = sniff(fp)
        except OSError:
            continue
        if not info or not info["issues"]:
            continue
        bad.append((fp, info))
        if a.fix:
            if fix(fp, info, a.eol):
                fixed += 1
            else:
                skipped.append((fp, info["reason"] or "无法解码"))

    if a.json:
        print(json.dumps({
            "scanned": len(files),
            "problems": [{"file": fp, "issues": info["issues"], "encoding": info["enc"]} for fp, info in bad],
            "fixed": fixed,
            "skipped": [{"file": fp, "reason": r} for fp, r in skipped],
        }, ensure_ascii=False, indent=2))
    else:
        print("扫了 %d 个文件，命中 %d 个" % (len(files), len(bad)))
        for fp, info in bad[:60]:
            print("  %-60s %s" % (fp, "; ".join(info["issues"])))
        if len(bad) > 60:
            print("  …… 还有 %d 个" % (len(bad) - 60))
        if skipped:
            print("\n需人工确认（未改动）：%d 个" % len(skipped))
            for fp, r in skipped[:20]:
                print("  %-60s %s" % (fp, r))
        if a.fix:
            print("\n已修：%d 个（统一 UTF-8，换行按项目/参数）" % fixed)
            print("修完重跑一次应为 0；再 git diff 只看真实改动，不再整文件翻红。")
        elif bad:
            print("\n下一步：加 --fix 统一，然后把本脚本挂到 pre-commit；"
                  "仓库根补一份 .gitattributes（见 README）。")

    if bad and not a.fix:
        return 1
    if skipped:
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
