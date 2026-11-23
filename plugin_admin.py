#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""plugin_admin.py — 个案插件管理命令（v2，2026-11-22）。

插件按【能力】键控：plugins/<capability>/ 目录（case.json 契约+默认值、
filter.py 钩子实现）。书级差异全部走参数：主路径 plugins.json 的能力
块内 books.<stem> 参数块（batch 加载时叠加 case.json defaults）。

batch_run 默认加载全部启用插件（plugins.json 键缺失 = 启用）。

命令：
  list                 能力清单（开关/参数块分配/钩子/form）
  info <capability>    完整 case.json
  enable|disable <capability>          切换能力开关
  set <capability> <stem> <k=v> [k=v…]   写书级参数块（传参控制复用）
  unset <capability> <stem>            删书级参数块
  uninstall <capability>               卸载（移入 plugins/_archive/）
"""
import json
import os
import re
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PDIR = os.path.join(HERE, "plugins")
SWITCH = os.path.join(HERE, "plugins.json")
ARCHIVE = os.path.join(PDIR, "_archive")


def _load_switch():
    if os.path.exists(SWITCH):
        try:
            return json.load(open(SWITCH, encoding="utf-8"))
        except Exception:
            return {}
    return {}


def _save_switch(sw):
    json.dump(sw, open(SWITCH, "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)


def _caps():
    """[(capability, case_dict, enabled, hooks, books)]。"""
    sw = _load_switch()
    out = []
    if not os.path.isdir(PDIR):
        return out
    for d in sorted(os.listdir(PDIR)):
        p = os.path.join(PDIR, d)
        if not os.path.isdir(p) or d.startswith("_"):
            continue
        case = {}
        cj = os.path.join(p, "case.json")
        if os.path.exists(cj):
            try:
                case = json.load(open(cj, encoding="utf-8"))
            except Exception as e:
                case = {"_error": str(e)}
        hooks = []
        fp = os.path.join(p, "filter.py")
        if os.path.exists(fp):
            try:
                src = open(fp, encoding="utf-8").read()
                hooks = re.findall(r"^def (on_\w+)\(", src, re.M)
            except Exception:
                pass
        blk = sw.get(d, {})
        out.append((d, case, blk.get("enabled", True), hooks,
                    blk.get("books", {})))
    return out


def cmd_list():
    rows = _caps()
    if not rows:
        print("(无插件)")
        return
    for cap, case, en, hooks, books in rows:
        flag = "启用" if en else "停用"
        err = " !case.json 解析失败:" + case.get("_error", "") if "_error" in case else ""
        print(f"{cap:<16} [{flag}] 钩子: {', '.join(hooks) or '-'}{err}")
        form = case.get("form")
        if form:
            print(f"{'':<16} 能力: {form}")
        if books:
            for stem, prm in books.items():
                print(f"{'':<16} └─ {stem}: {json.dumps(prm, ensure_ascii=False)}")


def cmd_info(cap):
    cj = os.path.join(PDIR, cap, "case.json")
    if not os.path.exists(cj):
        print(f"无此能力插件: {cap}")
        sys.exit(1)
    print(open(cj, encoding="utf-8").read())


def _set_enabled(cap, val):
    if not os.path.isdir(os.path.join(PDIR, cap)):
        print(f"无此能力插件: {cap}")
        sys.exit(1)
    sw = _load_switch()
    sw.setdefault(cap, {})["enabled"] = bool(val)
    _save_switch(sw)
    print(f"{cap}: {'启用' if val else '停用'}")


def cmd_set(cap, stem, kvs):
    if not os.path.isdir(os.path.join(PDIR, cap)):
        print(f"无此能力插件: {cap}")
        sys.exit(1)
    prm = {}
    for kv in kvs:
        if "=" not in kv:
            print(f"参数须为 k=v 形: {kv}")
            sys.exit(1)
        k, v = kv.split("=", 1)
        v = v.strip()
        if v.lower() in ("true", "false"):
            v = v.lower() == "true"
        else:
            try:
                v = int(v)
            except ValueError:
                pass
        prm[k.strip()] = v
    sw = _load_switch()
    blk = sw.setdefault(cap, {})
    blk.setdefault("books", {})[stem] = prm
    _save_switch(sw)
    print(f"{cap}/books/{stem}: {json.dumps(prm, ensure_ascii=False)}")


def cmd_unset(cap, stem):
    sw = _load_switch()
    try:
        del sw[cap]["books"][stem]
        _save_switch(sw)
        print(f"{cap}/books/{stem}: 已删除")
    except KeyError:
        print(f"无此参数块: {cap}/books/{stem}")
        sys.exit(1)


def cmd_uninstall(cap):
    src = os.path.join(PDIR, cap)
    if not os.path.isdir(src):
        print(f"无此能力插件: {cap}")
        sys.exit(1)
    os.makedirs(ARCHIVE, exist_ok=True)
    dst = os.path.join(ARCHIVE, cap)
    if os.path.exists(dst):
        shutil.rmtree(dst)
    shutil.move(src, dst)
    print(f"{cap}: 已卸载至 plugins/_archive/{cap}")


def main():
    a = sys.argv[1:]
    if not a or a[0] in ("-h", "--help"):
        print(__doc__)
        return
    cmd = a[0]
    if cmd == "list":
        cmd_list()
    elif cmd == "info" and len(a) > 1:
        cmd_info(a[1])
    elif cmd == "enable" and len(a) > 1:
        _set_enabled(a[1], True)
    elif cmd == "disable" and len(a) > 1:
        _set_enabled(a[1], False)
    elif cmd == "set" and len(a) > 3:
        cmd_set(a[1], a[2], a[3:])
    elif cmd == "unset" and len(a) > 2:
        cmd_unset(a[1], a[2])
    elif cmd == "uninstall" and len(a) > 1:
        cmd_uninstall(a[1])
    else:
        print(__doc__)
        sys.exit(1)


if __name__ == "__main__":
    main()
