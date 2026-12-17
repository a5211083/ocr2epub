# -*- coding: utf-8 -*-
"""conservation_check.py — 成品验收门 v1.6.2-cutpoint1127

两段式：① 正文守恒（v1.0 1118 起）——batch_run 每书跑完后源文本 vs
renumber 输出做句子级对账：页眉候选（源中独立成行、出现 >=8 次、长度
<=20）先从源剔除，使跨页断句正确接合；剥注释标记；按 。！？切句
（>=12 字）逐一查全串，未命中再以 12 字前缀模糊复核。真缺失即 FAIL
并列清单——正文被整段吞进注释区/章切分丢章/漏页都会在此显形。
② 成品结构审计（v1.5 并入，吸收前窗临时 scan_epub.py 职能）——传
--epub <path> 时执行：良构（mimetype 首位、testzip、container/OPF/
NCX/XHTML 可解析）、dup id、坏链（href/src 目标文件与锚存在性）、
NCX navPoint 锚点全解析，逐条留痕。
退出码 0=PASS，1=FAIL，2=用法错误。
"""
import sys, re
from collections import Counter

def norm(t):
    t = re.sub(r"(?<![\d])\d{1,3}(?![\d])", "", t)   # 页码/短数字剥除（两侧同剥，20世纪→世纪不影响可比性；年份 4 位保留）
    t = re.sub(r"[·•‥․]{1,3}", "", t)                # v1.5.1 孤立点饰剥除：folio 残留/排版点两侧同除（文选案勘误二修）
    return re.sub(r"[\s\x0c]+", "", t)

def strip_marks(t):
    t = re.sub(r"[\u2460-\u2473]", "", t)   # ①-⑳
    t = re.sub(r"\[\d+\]", "", t)
    # v1.4b 选评体方括号标签（[全作梗概]等作品配置标签）非页码，剥除防
    # 断句（文选书实证：题+标签+开篇句被标签断成 0 覆盖假阳性）
    t = re.sub(r"\[(全作梗概|解题|梗概)\]", "", t)
    return t

def header_candidates(lines):
    # v1.3/v1.4 判例注释从略；T1-5：阈限读注册表（pipeline.json），缺键回退 default
    _vf = _var_int("conservation.header_min_freq", 8) or 8
    _lw = _var_list("conservation.header_len_range", [2, 20])
    _dw = _var_list("conservation.header_edge_digit_width", [1, 3])
    _lo = int(_lw[0]) if _lw else 2
    _hi = int(_lw[1]) if _lw and len(_lw) > 1 else 20
    _d1 = int(_dw[0]) if _dw else 1
    _d2 = int(_dw[1]) if _dw and len(_dw) > 1 else 3
    c = Counter()
    for l in lines:
        s = re.sub(r"^\d{%d,%d}\s*" % (_d1, _d2), "", l.strip())
        s = re.sub(r"\s*\d{%d,%d}$" % (_d1, _d2), "", s)
        if _lo <= len(s) <= _hi and re.search(r"[0-9A-Za-z一-鿿]", s):
            c[s] += 1
    return {s for s, n in c.items() if n >= _vf}

def audit_epub(path):
    """v1.5 成品结构审计（2026-11-24 并入；吸收前窗临时 scan_epub.py 职能）：
    良构（mimetype 首位且值正确、zip testzip、OPF/container/XML 可解析）、
    dup id、坏链（href/src 目标文件与锚存在性）、NCX navPoint 锚点全解析。
    只读、逐条缺陷留痕，返回缺陷字符串列表（空=全绿）。"""
    import posixpath
    import zipfile
    from xml.dom import minidom
    issues = []
    z = zipfile.ZipFile(path)
    names = z.namelist()
    if not names or names[0] != "mimetype":
        issues.append(f"mimetype 非首位: {names[0] if names else '(空包)'}")
    elif z.read("mimetype").decode().strip() != "application/epub+zip":
        issues.append("mimetype 内容非法")
    _bad = z.testzip()
    if _bad:
        issues.append(f"zip 损坏条目: {_bad}")
    try:
        _c = minidom.parseString(z.read("META-INF/container.xml"))
        _opf = _c.getElementsByTagName("rootfile")[0].getAttribute("full-path")
    except Exception as _e:
        issues.append(f"container.xml 解析失败: {_e}")
        return issues
    _base = posixpath.dirname(_opf)

    def _abs(href):
        return posixpath.normpath(posixpath.join(_base, href))

    try:
        _opfdom = minidom.parseString(z.read(_opf))
    except Exception as _e:
        issues.append(f"OPF 解析失败: {_e}")
        return issues
    _manifest = {}
    for _it in _opfdom.getElementsByTagName("item"):
        _iid = _it.getAttribute("id")
        if _iid:
            _manifest[_iid] = _abs(_it.getAttribute("href"))
    _docs = [v for v in _manifest.values()
             if v.endswith((".xhtml", ".html"))]
    _ids = {}
    for _d in _docs:
        try:
            _dom = minidom.parseString(z.read(_d))
        except Exception as _e:
            issues.append(f"{_d} XML 解析失败: {_e}")
            continue
        _dl = []
        for _el in _dom.getElementsByTagName("*"):
            _i = _el.getAttribute("id")
            if _i:
                _dl.append(_i)
        _seen = set()
        _dup = set()
        for _i in _dl:
            if _i in _seen:
                _dup.add(_i)
            _seen.add(_i)
        if _dup:
            issues.append(f"{_d} dup id ×{len(_dup)}: {sorted(_dup)[:4]}")
        _ids[_d] = _seen
        for _el in _dom.getElementsByTagName("*"):
            for _a in ("href", "src"):
                _h = _el.getAttribute(_a)
                if not _h:
                    continue
                if _h.startswith("#"):
                    _f = _h[1:]
                    if _f and _f not in _ids[_d]:
                        issues.append(f"{_d} 链 {_h} 本页锚缺失")
                    continue
                if _h.startswith(("http:", "https:", "mailto:", "data:")):
                    continue
                _f, _, _frag = _h.partition("#")
                _tgt = _abs(_f)
                if _tgt not in names and _tgt not in _manifest.values():
                    issues.append(f"{_d} 链 {_h} 目标文件缺失")
                elif _frag and _tgt in _ids and _frag not in _ids[_tgt]:
                    issues.append(f"{_d} 链 {_h} 锚缺失")
    for _n in [v for v in _manifest.values() if v.endswith(".ncx")]:
        try:
            _nd = minidom.parseString(z.read(_n))
        except Exception as _e:
            issues.append(f"{_n} 解析失败: {_e}")
            continue
        for _np in _nd.getElementsByTagName("navPoint"):
            for _sn in _np.getElementsByTagName("content"):
                _s = _sn.getAttribute("src")
                if not _s:
                    continue
                _f, _, _frag = _s.partition("#")
                _tgt = _abs(_f)
                if _tgt not in _manifest.values():
                    issues.append(f"NCX navPoint 目标缺失: {_s}")
                elif _frag and _tgt in _ids and _frag not in _ids[_tgt]:
                    issues.append(f"NCX navPoint 锚缺失: {_s}")
    return issues


def _var_int(name, fallback):
    """pipeline.json 变量注册表加载器（T1-5）；None=enabled:false。"""
    try:
        import json as _json
        import os as _os
        _p = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)),
                           "pipeline.json")
        _e = _json.load(open(_p, encoding="utf-8")).get(name)
        if _e is None:
            return fallback
        if not _e.get("enabled", True):
            return None
        return int(_e.get("value", _e.get("default", fallback)))

        _v = _e.get("value", _e.get("default", fallback))
        return list(_v) if isinstance(_v, (list, tuple)) else fallback
    except Exception:
        return fallback

def _var_list(name, fallback):
    """pipeline.json 列表变量加载器（T1-5）；None/缺键回退 fallback。"""
    try:
        import json as _json
        import os as _os
        _p = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "pipeline.json")
        _e = _json.load(open(_p, encoding="utf-8")).get(name)
        if _e is None or not _e.get("enabled", True):
            return fallback
        _v = _e.get("value", _e.get("default", fallback))
        return list(_v) if isinstance(_v, (list, tuple)) else fallback
    except Exception:
        return fallback
    except Exception:
        return fallback


def audit_cutpoints(path):
    """v1.6 第三级验收（T2-1，第 23 案）：切点正确性三检——
    ① 碎裂：同题多档且档间内容交叠（前一档尾窗出现在后一档正文）；
    ② 页眉重复：档内题名行出现次数超阈（仅多词题名适用，单词题名免检
       防正文提及误报，登记为方法边界）；
    ③ 页码残留：folio 形态独立短行超容差。
    阈限全部读 pipeline.json（T1-5）。返回缺陷字符串列表。"""
    import html
    import zipfile
    from collections import defaultdict
    z = zipfile.ZipFile(path)
    docs = []
    for n in z.namelist():
        if re.match(r"OEBPS/chap_\d+\.xhtml", n):
            _raw = z.read(n).decode("utf-8")
            # v1.6.2（T2-8 附款）：只取 <body> 内文本——剥 head/title 后
            # <title> 头标签会被误计为题名出现（本门两度自误之二：子串→
            # 行等值含 title 头）。无 body 标记回退全文并 WARN。
            _m = re.search(r"<body[^>]*>(.*)</body>", _raw, re.S | re.I)
            if _m:
                _seg = _m.group(1)
            else:
                _seg = _raw
                print(f"[AUDIT] WARN {n} 无 body 标记，切点检回退全文")
            t = html.unescape(re.sub(r"<[^>]+>", "", _seg))
            docs.append((n, t))
    win = _var_int("conservation.cut_overlap_window", 200) or 200
    max_occ = _var_int("conservation.max_title_occurrences_per_doc", 1)
    folio_tol = _var_int("conservation.folio_lines_per_doc_tolerance", 0)
    issues = []
    by_key = defaultdict(list)
    for n, t in docs:
        first = next((l.strip() for l in t.split("\n") if l.strip()), "")
        key = re.sub(r"\s+", "", first).rstrip(".")
        if key:
            by_key[key].append((n, t))
    # ① 碎裂
    for key, group in by_key.items():
        if len(group) < 2:
            continue
        for a in range(len(group)):
            tail = re.sub(r"\s+", "", group[a][1])[-win:]
            for b in range(len(group)):
                if a == b or len(tail) < 40:
                    continue
                if tail in re.sub(r"\s+", "", group[b][1]):
                    issues.append(f"碎裂嫌疑：{group[a][0]} 尾窗交叠入 {group[b][0]}"
                                  f"（题「{key[:20]}」）")
                    break
    # ② 页眉重复（多词题名；v1.6.1 修正：按**独立成行等值**计，非子串——
    # 子串计数把正文提及误报为页眉，违 T2-2。页眉形态=题名的独立行。）
    if max_occ is not None:
        for n, t in docs:
            first = next((l.strip() for l in t.split("\n") if l.strip()), "")
            if len(first.split()) < 2:
                continue
            key = re.sub(r"\s+", "", first).rstrip(".").lower()
            if len(key) < 10:
                continue
            occ = sum(1 for l in t.split("\n")
                      if re.sub(r"\s+", "", l).rstrip(".").lower() == key)
            if occ > max_occ:
                issues.append(f"页眉重复嫌疑：{n} 题「{first[:24]}」×{occ}")
    # ③ 页码残留（v1.6.3 收紧：只认点饰 folio——'N·'或'·N·'；'N.'（ASCII
    # 句点）不收：与编号列句形态不可分（talmy chap_015 '11.'=正文的编号例句
    # 实证；EPUB 侧无第二证据可取，按 T2-8 附款登记盲区，禁计）。
    if folio_tol is not None:
        FOLIO = re.compile(r"^\s*\d{1,4}\s*[·•]+\s*$|^\s*[·•]\s*\d{1,4}\s*[·•]?\s*$")
        for n, t in docs:
            cnt = sum(1 for l in t.split("\n") if FOLIO.match(l or ""))
            if cnt > folio_tol:
                issues.append(f"页码残留嫌疑：{n} folio 形态行 ×{cnt}")
    return issues


def _apply_hdrdel(src, sidecar):
    """T3-40（v16）删除对账：整族形态置空 + inline 对整行替换 + 命中率报告。
    匹配键=双侧 strip_marks 归一（prep ①→【1】改写对齐）；仅 in_clean=False 且
    src 出现数==删除数的整族形态对账；部分形态列报告不沉默。"""
    _marks = lambda _s: strip_marks(_s).strip()
    _lines = src.split("\n")
    _src_forms = Counter()
    for _l in _lines:
        _k = _marks(_l)
        if _k:
            _src_forms[_k] += 1
    _inls = {}
    for _e in sidecar.get("inline_strips", []):
        _k = _marks(_e.get("before", ""))
        if _k:
            _inls[_k] = (_marks(_e.get("after", "")), 0)
    _recon = []
    _partial = []
    for _f in sidecar.get("deleted_forms", []):
        if _f.get("in_clean"):
            continue
        _key = _marks(_f.get("raw", ""))
        if not _key:
            continue
        if _src_forms.get(_key, 0) == _f.get("count", 0):
            _recon.append(_key)
        else:
            _partial.append((_f.get("raw", "")[:40], _f.get("count", 0), _src_forms.get(_key, 0)))
    _left = Counter(_recon)
    _out = []
    for _l in _lines:
        _k = _marks(_l)
        if _k in _inls and _inls[_k][1] > 0:
            _b, _n = _inls[_k]
            _inls[_k] = (_b, _n - 1)
            _out.append(_b)
        elif _k in _left and _left[_k] > 0:
            _left[_k] -= 1
            _out.append("")
        else:
            _out.append(_l)
    if _partial:
        print(f"[GATE] WARN 对账部分命中 {len(_partial)} 形态（归 skip 档或回退闸）:", file=sys.stderr)
        for _p3 in _partial[:10]:
            print(f"        删{_p3[1]} 实{_p3[2]} | {_p3[0]}", file=sys.stderr)
    return "\n".join(_out)


def main():
    if len(sys.argv) < 3:
        print("usage: conservation_check.py <source.txt> <clean.txt>", file=sys.stderr)
        return 2
    src = open(sys.argv[1], encoding="utf-8", errors="replace").read()
    out = open(sys.argv[2], encoding="utf-8", errors="replace").read()
    # 豁免清单（规范 2026-11-19 登记）：源旁 <名>.skip，每行一子串签名
    import os as _os
    _skips = []
    _sk = _os.path.splitext(_os.path.basename(sys.argv[1]))[0] + ".skip"
    _skp = _os.path.join(_os.path.dirname(sys.argv[1]), _sk)
    if _os.path.exists(_skp):
        _skips = [l.split("#", 1)[0].strip() for l in open(_skp, encoding="utf-8") if l.split("#", 1)[0].strip()]
    hdrs = header_candidates(src.splitlines())
    # T3-40（v16）：删除对账 sidecar 载入（renumber <成品>.hdrdel.json）
    _hd_path = sys.argv[2] + ".hdrdel.json"
    _sidecar = None
    if _os.path.exists(_hd_path):
        try:
            _sidecar = __import__("json").load(open(_hd_path, encoding="utf-8"))
        except Exception:
            _sidecar = None
            print("[GATE] WARN hdrdel.json 解析失败，回退双闸", file=sys.stderr)
    _rescue_pool = (set(_f.get("norm", "") for _f in _sidecar.get("deleted_forms", [])) | hdrs) if _sidecar else hdrs
    if _sidecar:
        # T3-40 对账路径：门零自产动作，仅执行 sidecar 记录（整族置空+inline 替换）
        src = _apply_hdrdel(src, _sidecar)
    else:
        if not _os.path.exists(_hd_path):
            print("[GATE] WARN 无 hdrdel.json，回退双闸（sidecar 缺失）", file=sys.stderr)
        _band = _var_int("conservation.header_edge_band_lines", 2) or 2
        _pages_raw = src.split("\f")
        _edge_ok = set()
        for _pg in _pages_raw:
            _ls = [x.strip() for x in _pg.split("\n") if x.strip()]
            for _x in _ls[:_band] + _ls[-_band:] if _band == 2 else _ls[:_band] + _ls[-_band:]:
                for _h in hdrs:
                    if _h in _x:
                        _edge_ok.add(_h)
        _buf_pages = []
        for _pg in _pages_raw:
            _ls = _pg.split("\n")
            _epos = set(range(min(_band, len(_ls)))) | set(range(max(0, len(_ls) - _band), len(_ls)))
            _buf = []
            for _i, _l in enumerate(_ls):
                _s = _l.strip()
                if _s in hdrs:
                    _buf.append("")
                    continue
                _l = _l.strip().strip("·")
                if _i in _epos:
                    for _h in sorted(_edge_ok, key=len, reverse=True):
                        _l = re.sub(r"(?<![《〈])" + re.escape(_h), "", _l)
                _buf.append(_l)
            _buf_pages.append("\n".join(_buf))
        src = "\n".join(_buf_pages)
    ns = norm(strip_marks(src))
    nc = norm(strip_marks(out))
    _grams = {nc[i:i+8] for i in range(max(0, len(nc) - 7))}
    miss = []
    _dump_miss = []
    n_sents = 0
    for s in re.split(r"[。！？!?]", ns):
        s = s.strip()
        if len(s) < 12:
            continue
        if _skips and any(_k in s for _k in _skips):
            n_sents += 1
            continue
        n_sents += 1
        if s in nc:
            continue
        wins = [s[i:i+8] for i in range(len(s) - 7)]
        cov = sum(1 for w in wins if w in _grams) / len(wins)
        if cov < 0.6:
            # 注尾黏连（"——译者注]X"）：按注界切开，只查 >=8 字片段
            _fr = [f for f in re.split(r"——译者注|【|】", s) if len(f) >= 8]
            if _fr and all(sum(1 for i in range(len(f)-7) if f[i:i+8] in _grams) / (len(f)-7) >= 0.6
                         for f in _fr):
                continue
            # 弯引号形态差：剥引号复测
            _q = re.sub(r"[“”‘’]", "", s)
            if _q != s and _q in nc:
                continue
            # v1.3：容忍性复测——删除任一页眉候选子串后能匹配即视为
            # 页眉黏连假阳性（如"译者注‖导读拉康‖：)"）；不预删，防短标题
            # 吃掉正文（"想象界"在正文中真实出现）
            _rescued = False
            s2 = s
            for _ in range(6):          # 迭代剥页眉（CIP 斜杠串页眉可连黏多次）
                _hit = False
                for _h in _rescue_pool:
                    if len(_h) >= 4 and _h in s2:
                        s2 = s2.replace(_h, "")
                        _hit = True
                if not _hit:
                    break
            if len(s2) >= 10:
                if s2 in nc or sum(1 for i in range(len(s2)-7) if s2[i:i+8] in _grams) / (len(s2)-7) >= 0.6:
                    _rescued = True
            # TOC 斜杠串豁免（lacan CIP 页实证）：≥3 斜杠且多数含 CJK 的
            # 逐段都能在成品中找到 → 目录条目胶合，非丢失
            if not _rescued and s.count("/") >= 3:
                _cks = [c for c in s.split("/") if re.search(r"[\u4e00-\u9fff]", c)]
                if _cks and sum(1 for c in _cks if re.sub(r"\s+", "", c) in nc) / len(_cks) >= 0.6:
                    _rescued = True
            # CIP 斜杠胶合豁免：页眉剥净后剩余以标点/斜杠为主（编目垃圾行）
            if not _rescued and s.count("/") >= 3 and len(re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]", "", s2)) < 8:
                _rescued = True
            if not _rescued and cov < 0.6:   # 8 字窗覆盖率：整段丢失必低覆盖
                miss.append((cov, s))
                _dump_miss.append(s)
    if miss:
        miss.sort()
        if _os.environ.get("GATE_DUMP_MISS"):
            with open(_os.environ["GATE_DUMP_MISS"], "w", encoding="utf-8") as _df:
                _df.write("\n".join(_s for _c,_s in miss))  # 含 epub 审并入句
        print("[GATE] CONSERVATION FAIL: 真缺失/低覆盖 %d 句（最劣 10）:" % len(miss))
        for c, m in miss[:10]:
            print("        - [%.2f] %s" % (c, m[:120]))
        return 1
    print("[GATE] CONSERVATION PASS: %d 句 8 字窗覆盖率 >=0.6，页眉候选 %d 行" % (n_sents, len(hdrs)))
    # v1.5 成品结构审计：--epub 提供成品路径时跑（batch 注入；独立验收也可直调）
    _epub = None
    if "--epub" in sys.argv:
        _ai = sys.argv.index("--epub")
        if _ai + 1 < len(sys.argv):
            _epub = sys.argv[_ai + 1]
    if _epub:
        try:
            _issues = audit_epub(_epub)
        except Exception as _e:
            _issues = [f"审计异常: {_e}"]
        # v1.6：第三级验收并入（T2-1）；v1.6.1 执法开关（T1-5）——默认报告模式
        # （存量伤在册，见 T3-29/T3-30），enforce=true 才计 FAIL。
        try:
            _cp = audit_cutpoints(_epub)
            if _var_int("conservation.cutpoint_gate_enforce", 0):
                _issues += _cp
            else:
                for _c in _cp:
                    print("[CUT-REPORT]", _c[:100])
                if _cp:
                    print(f"[CUT-REPORT] 切点三检 {len(_cp)} 项（报告模式不计 FAIL）")
        except Exception as _e:
            _issues.append(f"切点审计异常: {_e}")
        if _issues:
            print(f"[AUDIT] EPUB STRUCT FAIL: {len(_issues)} 缺陷（前 10）:")
            for _s in _issues[:10]:
                print("   -", _s[:100])
            return 1
        print("[AUDIT] EPUB STRUCT PASS: 良构/dup id/坏链/NCX 锚 全绿")
    return 0

if __name__ == "__main__":
    sys.exit(main())
