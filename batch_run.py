#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import re
"""batch_run.py — 批量跑 ocr2epub 流水线
用法: python batch_run.py 输入目录 输出目录

每本 book.txt 的处理链：
  toc_mark_chapters → [sup_note_prep] → renumber_footnotes → make_epub
- book.txt 可配 book.titles.txt（章节标题，一行一个）走 --toc-file；
- sup_note_prep 仅当书中出现上标数字标记（¹²³⁴ 等）时自动插入；
- 单本失败打印原因并继续，结尾汇总成败清单（不再整批中断）；
- 输出 <书名>.marked.txt、<书名>.clean.txt、成品 <书名>.epub。
"""
__VERSION__ = "v1.13.5"  # T3-8/D9 版本戳

import glob, json, locale, os, subprocess, sys

# Windows GBK 控制台打印 UTF-8 输出会乱码，对齐到系统首选编码
try:
    sys.stdout.reconfigure(encoding=locale.getpreferredencoding(False),
                           errors="replace")
except Exception:
    pass

src, dst = sys.argv[1], sys.argv[2]
os.makedirs(dst, exist_ok=True)
here = os.path.dirname(os.path.abspath(__file__))
py = sys.executable
SUP_CHARS = "¹²³⁴⁵⁶⁷⁸⁹⁰"

import re as _re
for _s in ["toc_mark_chapters.py", "sup_note_prep.py",
           "renumber_footnotes.py", "make_epub.py"]:
    try:
        _src = open(os.path.join(here, _s), encoding="utf-8").read()
        _m = _re.search(r'__VERSION__ = "([^"]+)"', _src)
        print(f"[VER] {_s}: {_m.group(1) if _m else '（无版本戳）'}")
    except FileNotFoundError:
        print(f"[VER] {_s}: 缺失！")

failed, ok = [], []
for f in sorted(glob.glob(os.path.join(src, "*.txt"))):
    name = os.path.basename(f)
    if name.endswith((".titles.txt", ".marked.txt", ".prepped.txt", ".clean.txt")):
        continue
    stem = name[:-4]
    # v0.9n30-b 元数据旁车：<stem>.meta 每行 key=value（key ∈ title/creator/
    # contributor，# 起行为注释）→ 透传 make_epub，缺省书名仍取文件茎
    _meta = {}
    _mp = os.path.join(src, stem + ".meta")
    if os.path.exists(_mp):
        for _l in open(_mp, encoding="utf-8"):
            _l = _l.strip()
            if "=" in _l and not _l.startswith("#"):
                _k, _v = _l.split("=", 1)
                _meta[_k.strip()] = _v.strip()
    # v1.13 个案插件加载（能力键控）：batch 是插件唯一加载点。
    # plugins/<capability>/ = 契约+实现（DLC 单元，可拆装卸载）；
    # plugins.json = 能力开关 + books.<stem> 参数块（键缺失=启用，
    # 默认加载语义）。书级差异全部参数化：复用=加参数块，能力盲区=
    # 扩 filter.py 的参数化分支。仅注入 toc 阶段；组件不直接读插件目录。
    _plugin_filter = ""
    _plugin_params = "{}"
    _pdir = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                         "plugins")
    _swp = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "plugins.json")
    if os.path.isdir(_pdir):
        _sw = {}
        if os.path.exists(_swp):
            try:
                _sw = json.load(open(_swp, encoding="utf-8"))
            except Exception:
                print("[batch] WARN plugins.json 解析失败，按空板继续")
        for _cap in sorted(os.listdir(_pdir)):
            _cdir = os.path.join(_pdir, _cap)
            if not os.path.isdir(_cdir) or _cap.startswith("_"):
                continue
            _blk = _sw.get(_cap, {})
            if not _blk.get("enabled", True):
                continue
            _prm = _blk.get("books", {}).get(stem)
            if _prm is None:
                continue
            # v1.13.2：参数块独立于 filter.py——params-only 能力（如
            # bare_folio，消费者=renumber --filter-params）无 filter.py
            # 也照常注入参数；filter.py 仅控制 toc 阶段的过滤器加载。
            # v1.13.3：跨能力合并——一书多能力参数块全部并入（此前
            # first-match-break 会丢掉其余能力的参数，如 eko 同时需
            # weak_anchor_zone 与 folio_residue）；键无跨能力重名，浅合安全。
            _cur = json.loads(_plugin_params) if _plugin_params != "{}" else {}
            _cur.update(_prm)
            # v1.13.4：书块可含 "_数据" 指针（plugins.json 只装开关与指针，
            # 手工书数据归位数据文件，用户裁定 2026-11-29）——解析并合并。
            if "_数据" in _cur:
                _df = _cur.pop("_数据")
                _dp = os.path.join(os.path.dirname(os.path.abspath(__file__)), _df)
                with open(_dp, encoding="utf-8") as _fh:
                    _cur.update(json.load(_fh))
            _plugin_params = json.dumps(_cur, ensure_ascii=False)
            _fp = os.path.join(_cdir, "filter.py")
            if os.path.exists(_fp):
                _plugin_filter = _fp
            else:
                print(f"[batch] 插件 {_cap} 为 params-only 能力（无 filter.py），参数照常注入")
            # v1.13.3：不 break——继续合并其余能力的参数块

    # v1.13-b 源预处理钩子：插件 on_source(text, params) 在 auto_split
    # 前改写源文（如水印清除）；门禁基准须同步，否则被删行报缺失。
    _src_use = f
    # v1.13.5（T3-33 三期，用户裁定 2026-12-05）：水印形态规则主路径化——
    # 三层定性=全局形态。形态隔离设计：一切判据锚定"行首"，行中自然语句
    # 含 copyright 字样的永不匹配（防泄露）；胶着行整行删需"余文另存"正
    # 证（篇题覆盖比对），独存者退尾剥保文；容差数读 pipeline.json（T1-5）。
    _gap = 4
    _tailmax = 30
    try:
        _reg = json.load(open(os.path.join(here, "pipeline.json"), encoding="utf-8"))
        _gap = int(_reg.get("batch.watermark.word_gap_max", {}).get("value", 4))
        _tailmax = int(_reg.get("batch.watermark.tail_line_max", {}).get("value", 30))
    except Exception:
        pass
    _WM_HEAD = re.compile(r"^[©\s]{0,2}copyrig\w{0,%d}\s*materia[lz]" % _gap, re.I)
    _WM_GLUE = re.compile(r"^[©\s]{0,2}copyrig\w{0,%d}\s*materia[lz]\s+(.+)$" % _gap, re.I)
    _WM_TAIL = re.compile(r"(?i)\s*copyrig\w{0,%d}\s*materia[lz]\s*$" % _gap)
    _WM_TAILNAME = re.compile(
        r"^((?:(?:[A-Z]\.\s*|[A-Z][a-z'’\-]+\s+))+[A-Z][a-z'’\-]+"
        r"(?:\s+and\s+(?:(?:[A-Z]\.\s*|[A-Z][a-z'’\-]+\s+))*[A-Z][a-z'’\-]+)?)"
        r"\s+copyrig\w{0,%d}\s*materia[lz]\s*$" % _gap, re.I)
    try:
        _raw = open(f, encoding="utf-8").read()
        if re.search(r"copyrig\w{0,%d}\s*materia[lz]" % _gap, _raw, re.I):
            _out_lines = []
            for _ln in _raw.split("\n"):
                if _WM_HEAD.match(_ln):
                    _mg = _WM_GLUE.match(_ln)
                    if _mg:
                        _rest = _mg.group(1).strip()
                        if _rest and _raw.count(_rest) >= 2:
                            continue  # 胶着行整删：余文另存有正证
                        _ln = _WM_GLUE.sub("", _ln).rstrip()  # 独存者尾剥保文
                        if not _ln:
                            continue
                    else:
                        continue  # 独立水印行整删
                elif len(_ln) <= _tailmax and _WM_TAIL.search(_ln):
                    _ln = _WM_TAIL.sub("", _ln).rstrip()  # 短行尾剥
                else:
                    _mn = _WM_TAILNAME.match(_ln)
                    if _mn:
                        _ln = _mn.group(1)  # 行尾水印：前缀为作者名形态者保名剥水印
                    elif re.search(r"\sCopyrighted Material\s+[a-z]", _ln):
                        # 行中胶着（页边水印落进长行句中）：Strict 守卫=大写 exact+
                        # 单侧空格+后随小写（句续证）——防自然语句"copyrighted material"
                        # 被误剥（形态隔离，防泄露）
                        _ln = re.sub(r"\sCopyrighted Material\s+(?=[a-z])", " ", _ln)
                _out_lines.append(_ln)
            _src_use = os.path.join(dst, stem + ".srcprep.txt")
            with open(_src_use, "w", encoding="utf-8") as _sf:
                _sf.write("\n".join(_out_lines))
            import shutil as _shutil
            _sk = os.path.splitext(f)[0] + ".skip"
            if os.path.exists(_sk):
                _shutil.copy(_sk, os.path.splitext(_src_use)[0] + ".skip")
    except Exception as _e:
        print(f"[batch] WARN 水印预过失败按原源继续: {_e}", flush=True)
    if _plugin_filter:
        try:
            import importlib.util as _ilu
            _ms = _ilu.spec_from_file_location("book_plugin", _plugin_filter)
            _mo = _ilu.module_from_spec(_ms); _ms.loader.exec_module(_mo)
            _fn = getattr(_mo, "on_source", None)
            if _fn:
                # v1.13.5：链式读预过产物（水印预过在先），hook 退居增补
                _t = _fn(open(_src_use, encoding="utf-8").read(), json.loads(_plugin_params))
                if _t is not None:
                    _src_use = os.path.join(dst, stem + ".srcprep.txt")
                    open(_src_use, "w", encoding="utf-8").write(_t)
                    # v1.13.1：skip 档随门源——守恒门按源路径查 skip；srcprep
                    # 改写门源后 skip 须伴随（lacan 案：skip 在 run 目录、门源
                    # 在 dst，查找落空致 12 条假缺失 FAIL）。复制不移动，原件随源。
                    _sk = os.path.splitext(f)[0] + ".skip"
                    if os.path.exists(_sk):
                        import shutil as _sh
                        _sh.copy(_sk, os.path.splitext(_src_use)[0] + ".skip")
        except Exception as _e:
            print(f"  [batch] WARN on_source 失败按原源继续: {_e}", flush=True)

    marked = os.path.join(dst, name + ".marked.txt")
    prepped = os.path.join(dst, name + ".prepped.txt")
    clean = os.path.join(dst, stem + ".clean.txt")
    epub = os.path.join(dst, stem + ".epub")
    titles = os.path.join(src, stem + ".titles.txt")
    print(f"===== {name} =====", flush=True)
    try:
        steps = []
        cmd1 = [os.path.join(here, "toc_mark_chapters.py"), _src_use, "-o", marked,
                "--orig-src", os.path.join(src, name)]
        if os.path.exists(titles):
            cmd1 += ["--toc-file", titles]
        if _plugin_filter:
            cmd1 += ["--filter", _plugin_filter,
                     "--filter-params", _plugin_params]
        steps.append(("toc", cmd1))
        cur = marked
        _head = open(_src_use, encoding="utf-8").read()
        if any(c in _head for c in SUP_CHARS) or "\\enclose{circle}" in _head:
            steps.append(("prep", [os.path.join(here, "sup_note_prep.py"), marked, "-o", prepped]))
            cur = prepped
        _rcmd = [os.path.join(here, "renumber_footnotes.py"),
                 cur, "-o", clean, "--yes"]
        if _plugin_params != "{}":
            _rcmd += ["--filter-params", _plugin_params]   # v1.13.2 bare_folio 管道
        steps.append(("renumber", _rcmd))
        _margs = []
        if _meta:
            _margs = ["--title", _meta.get("title", stem)]
            if _meta.get("creator"):
                _margs += ["--author", _meta["creator"]]
            if _meta.get("contributor"):
                _margs += ["--contributor", _meta["contributor"]]
        else:
            _margs = ["--title", stem]
        if _plugin_params != "{}":
            _margs += ["--filter-params", _plugin_params]
        steps.append(("epub", [os.path.join(here, "make_epub.py"), clean,
                               "-o", epub] + _margs))
        for tag, cmd in steps:
            r = subprocess.run([py] + cmd, capture_output=True, text=True,
                               encoding="utf-8", errors="replace")
            last = " | ".join((r.stdout + r.stderr).strip().splitlines()[-2:])
            print(f"  [{tag}] rc={r.returncode} {last[:160]}", flush=True)
            if r.returncode != 0:
                raise RuntimeError(f"{tag} 失败 rc={r.returncode}")
        g = subprocess.run([py, os.path.join(here, "conservation_check.py"), _src_use, clean,
                            "--epub", epub],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        _gl = (g.stdout or g.stderr).strip().splitlines()
        print(f"  [gate] {_gl[0] if _gl else '(无输出)'}", flush=True)
        if g.returncode != 0:
            for _line in _gl[1:8]:
                print(f"         {_line}", flush=True)
            raise RuntimeError("守恒门 FAIL：正文缺失，禁止交付")
        ok.append(name)
    except Exception as e:
        print(f"  [跳过] {e}", flush=True)
        failed.append((name, str(e)))

print(f"\n===== 汇总：成功 {len(ok)} 本，失败 {len(failed)} 本 =====")
for n, w in failed:
    print(f"  失败: {n} — {w}")
for n in ok:
    print(f"  成功: {n}")

