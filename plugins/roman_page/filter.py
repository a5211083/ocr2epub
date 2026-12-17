"""roman_page 能力插件（hook_api v2，v0.10q 定稿语义）。

双案史（详见 case.json）：Abel 需计数期罗马尾整列预剥（v0.10m 行为），
eko 同形态被误剥塌 8 章；三版形态判别经沙盒实证不可分，按插件架构归书
级参数：books.<stem>.strip_counting=true 即启用整列预剥，未启用书零开销。
on_autosplit_lines(lines, ctx) -> True/None；on_toc_entry_line 为契约存根。
"""
def on_autosplit_lines(lines, ctx):
    p = (ctx or {}).get("params") or {}
    return True if p.get("strip_counting") else None


def on_toc_entry_line(line, ctx):
    return None
