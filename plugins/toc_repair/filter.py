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


# watermark_skip：逐页水印样板行拒收（Blackwell 系英文文集
# "Copyrighted Material" 每页 1+ 次，OCR 变体多，按 copyrig+material
# 模糊判定，短行限长防误伤正文）。2026-11-24 Analytic Philosophy 案。
_WATERMARK = re.compile(r"(?i)^.{0,4}copyrig.{0,6}material.{0,4}$")
# 粘连形态：短行尾部带水印（页眉 "Contents Copyrighted Material"），
# 行全长限死，防误伤含 material 字样的真标题。
_WATERMARK_TAIL = re.compile(r"(?i)^.{0,30}copyrig.{0,6}material\s*$")


_TOC_STANDALONE_NUM = re.compile(r"^\s*\d{1,3}\s*$")
# 人名尾：首字母缩写族（H. P. Grice）或 名+姓（Max Black）；限 2-4 词。
_NAME_TAIL = re.compile(
    r"\s+((?:[A-Z]\.\s*){1,3}[A-Z][a-zA-Z'-]+|[A-Z][a-zA-Z'-]+\s+[A-Z][a-zA-Z'-]+)$")
# 纯人名行：2-7 个词元，词元=缩写首字母（G.）、首大写词（Carl）或
# 小写连接词（and/&，复合作者 "H. P. Grice and P. F. Strawson"）。
_NAME_ONLY = re.compile(
    r"^((?:[A-Z]\.|[A-Z][a-zA-Z'-]+|and|&)"
    r"(?:\s+(?:[A-Z]\.|[A-Z][a-zA-Z'-]+|and|&)){1,6})$")
# 印刷页folio（小写罗马数字独立行，目录页脚）
_ROMAN_FOLIO = re.compile(r"^(?=[ivxlcdm]+$)[ivxlcdm]{1,6}$")
_LEAD_NUM = re.compile(r"^\s*\d{1,2}[\s.)]*")
_TRAIL_PAGE = re.compile(r"\s+\d{1,4}\s*$")


def _clean_toc_entry_line(s, params=None):
    """条目行清洗（页码保留——它是 find_toc_region 的条目形态信号）：
    拆出页码核；人名尾剥除仅限"带页码的整行条目"（N 题名 作者 页码），
    非缩写人名尾要求前余 ≥3 词（防 "Moral Philosophy" 类标题词被吃）；
    无页码的题名折行不动。带页码、无篇号、纯人名 → 作者续行删除。"""
    s = s.strip()
    _m = re.match(r"^(.*?)(\s+\d{1,4})$", s)
    _page = _m.group(2) if _m else ""
    _core = _m.group(1) if _m else s
    _had_lead = bool(_LEAD_NUM.match(_core))
    if _had_lead and _page:
        _used_plain = False        # 非缩写人名（Gottlob Frege）至多一次——
        while True:                # 剥完真作者后，剩余尾必是标题词
            m = _NAME_TAIL.search(_core)   # （"Tractatus Logico-Philosophicus"）
            if not m:              # 再剥会吃掉标题（实证：条目 10/36）。
                break
            _head = _core[:m.start()]
            _is_initial = bool(re.match(r"(?:[A-Z]\.\s*){1,3}[A-Z][a-zA-Z'-]+$",
                                        m.group(1)))
            if not _is_initial:
                if _used_plain:
                    break
                _known = (params.get("known_authors") or []) if params else []
                if m.group(1).strip() not in _known and \
                        len(_LEAD_NUM.sub("", _head, count=1).split()) < 3:
                    break
                _used_plain = True
            _core = _head.rstrip()
            _core = re.sub(r"(?i)\s+(and|&)$", "", _core).rstrip()
    if _had_lead:
        while _LEAD_NUM.match(_core):
            _core = _LEAD_NUM.sub("", _core, count=1).strip()
    if _NAME_ONLY.match(_core):
        if not _had_lead and _page:
            return ""            # 作者续行：带页码、无篇号、纯人名
        # 带篇号（残留=标题）或无页码（标题折行）：保留
    return (_core + _page).strip() if _core else ""


def on_source(text, params):
    """watermark_strip：在 auto_split 之前清除水印行——独立行整行删除，
    粘连行剥尾保留页眉题名（"Gottlob Frege Copyrighted Material"→"Gottlob
    Frege"，仍作页眉切页）。auto_split 把独立水印当高频页眉在条目行间
    乱切页，是目录区碎裂、区域中止的根源（Analytic Philosophy 案）。
    v1 修订（2026-11-27）：无任何相关键时原样返回（恒等），splitlines/
    join 的行尾归一化曾扰动守恒门分句（lacan 案：仅传 anchor_listing_guard
    亦触发 srcprep，门 12 句假缺失）。"""
    if not params.get("watermark_strip") and not params.get("toc_entry_join"):
        return text
    out = []
    for line in text.splitlines():
        s = line.strip()
        if not s:
            out.append(line)
            continue
        if _WATERMARK.match(s):
            continue
        m = _WATERMARK_TAIL.match(s)
        if m:
            kept = re.sub(r"(?i)\s*copyrig.{0,6}material\s*$", "", s)
            out.append(kept if kept.strip() else "")
            continue
        out.append(line)
    text = "\n".join(out)
    if not params.get("toc_entry_join"):
        return text
    # 目录区条目归整：独立页码行并入上行（防 auto_split 序列页码误切），
    # 随后条目行统一清洗（剥页码/作者尾/篇号）。限 toc_start..toc_end
    # 区间，正文不受影响。2026-11-24 Analytic Philosophy 案。
    lines = text.splitlines()
    _start = params.get("toc_start", "Contents")
    _end = params.get("toc_end", "")
    _i0 = _i1 = None
    for _i, _l in enumerate(lines):
        if _i0 is None and _l.strip() == _start:
            _i0 = _i
        elif _i0 is not None and _end and _l.strip() == _end:
            _i1 = _i
            break
    if _i0 is None or _i1 is None:
        return text
    _seg = lines[_i0:_i1 + 1]
    _joined = []
    for _l in _seg:
        if _ROMAN_FOLIO.match(_l.strip()):
            continue                        # 目录页脚罗马 folio 删（区域扩展干扰）
        if _TOC_STANDALONE_NUM.match(_l):
            _pg = _l.strip()
            for _k in range(len(_joined) - 1, -1, -1):
                if _joined[_k].strip():
                    if not re.search(r"\d{1,4}\s*$", _joined[_k]):
                        _joined[_k] = _joined[_k].rstrip() + " " + _pg
                    break
            continue
        _joined.append(_l)
    # 末行是 toc_end 锚点本身，免清洗（防页码被剥后锚点失效）。
    # 作者续行被删时其页码上继到前一行——页码是 find_toc_region
    # 的条目形态信号，随作者行一起丢会造成区域提前中止（实证）。
    _out = []
    for _li, _l in enumerate(_joined):
        if not _l.strip() or _li == len(_joined) - 1:
            _out.append(_l)
            continue
        _c = _clean_toc_entry_line(_l, params)
        if _c == "":
            _m = re.match(r"^(.*?)(\s+\d{1,4})\s*$", _l.strip())
            if _m and _m.group(2):
                for _k in range(len(_out) - 1, -1, -1):
                    if _out[_k].strip():
                        _out[_k] = _out[_k].rstrip() + _m.group(2)
                        break
            continue
        _out.append(_c)
    lines[_i0:_i1 + 1] = [l for l in _out if l != ""]
    return "\n".join(lines)


def on_toc_entry_line(line, ctx):
    s = line.strip()
    if not s:
        return None
    params = ctx.get("params") or {}
    if params.get("paren_entry_skip") and _PAREN_ENTRY.match(s):
        return "skip"
    if params.get("watermark_skip") and (_WATERMARK.match(s)
                                         or _WATERMARK_TAIL.match(s)):
        return "skip"
    return None
