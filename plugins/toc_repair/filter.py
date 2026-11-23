"""toc_repair 能力过滤器（hook_api v1）——目录修复个案的参数化实现。

契约：on_toc_entry_line(line, ctx) -> "title" | "skip" | None
ctx 携带：stem、params（plugins.json 中 books.<stem> 参数块，已叠 defaults）。
分支由参数启用，新书复用 = 加参数块；能力盲区 = 在本文件加参数化分支。
纯函数：禁 I/O、禁全局状态。
"""
import re

_PAREN_ENTRY = re.compile(
    r"^\s*(.{2,}?)[\u22ef\u2026\u2025\u2024\u00b7.\u2022]"
    r"\s*[\uff08(]\s*(?:\d{1,4}|[ivxlcdmIVXLCDM]+)\s*[\uff09)]\s*$")


def on_toc_entry_line(line, ctx):
    s = line.strip()
    if not s:
        return None
    params = ctx.get("params") or {}
    if params.get("paren_entry_skip") and _PAREN_ENTRY.match(s):
        return "skip"
    return None
