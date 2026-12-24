"""Per-title access rules, natural unlock and full-use checks for Extras."""
import csv
import re
from collections import Counter

HEAD = ["鉴赏编号", "分类", "层级", "对象", "上级编号", "开放方式", "条件与生效时点", "原版依据", "关联场景"]
REVIEW = ["鉴赏编号", "关联场景", "复查结论", "复查记录"]
KINDS = {"CG": 11, "剧情": 12, "音乐": 13, "影片": 14}
LEVELS = ("总入口", "分区", "条目", "差分")
MODES = ("初始开放", "条件解锁", "直达", "原版无此项", "待核实")


def identifiers(text):
    ids = re.split(r"[\s,，、]+", text) if text else []
    if len(ids) != len(set(ids)):
        raise ValueError("鉴赏关联场景重复 " + text)
    return ids


def prepare(gui, rows, records, cases):
    items = gui["gallery"] = {}
    children = Counter()
    for r in records:
        gid, kind, level, title, parent, mode, trigger, proof, scenes = [r[h] for h in HEAD]
        if not re.fullmatch(r"[\w-]+", gid) or gid in items or not all((title, trigger, proof)):
            raise ValueError("鉴赏编号无效、重复或缺少对象、条件及依据 " + gid)
        if level not in LEVELS or mode not in MODES:
            raise ValueError(gid + " 鉴赏层级或开放方式无效")
        if level == "总入口":
            if kind != "总览" or parent:
                raise ValueError(gid + " 总入口分类须为总览，上级留空")
        elif not parent or kind not in KINDS or (level == "差分" and kind != "CG"):
            raise ValueError(gid + " 鉴赏分类、上级或差分归属有误")
        if (mode == "原版无此项" and level != "分区") or (mode == "直达" and level not in LEVELS[:2]):
            raise ValueError(gid + " 缺项仅用于分区，直达仅用于入口或分区")
        fids = identifiers(scenes)
        unknown = set(fids) - set(gui["flows"])
        if unknown or (not fids and mode not in ("原版无此项", "待核实")):
            raise ValueError(gid + " 需关联已登记场景 " + "、".join(sorted(unknown)))
        if mode == "原版无此项":
            stages = [17]
        else:
            stages = [7] + ([8, 9] if mode in ("条件解锁", "待核实") else [])
            stages += [10 if level in LEVELS[:2] else KINDS[kind], 15, 16]
        codes = {}
        for n in stages:
            case = f"EXT-{n:02}"
            code = "G." + gid + "/" + case
            name, action, expect, minimum = cases[case]
            rows.append([code, kind + " · " + title, mode + " · " + trigger, proof,
                         name, action, expect, minimum])
            codes[case] = code
        items[gid] = dict(kind=kind, level=level, title=title, parent=parent, mode=mode,
                          trigger=trigger, proof=proof, fids=fids, codes=codes)
        children[parent] += 1
    if children[""] != 1:
        raise ValueError("鉴赏需要一个逻辑总入口，分散入口可列直达")
    sections = {v["kind"] for v in items.values() if v["level"] == "分区"}
    if sections != set(KINDS):
        raise ValueError("缺少鉴赏分区 " + "、".join(sorted(set(KINDS) - sections)))
    for kind in KINDS:
        modes = [v["mode"] for v in items.values() if v["level"] == "分区" and v["kind"] == kind]
        if "原版无此项" in modes and len(modes) != 1:
            raise ValueError(kind + " 同时登记了分区与缺项，请先核实版本")
    for gid, item in items.items():
        level = item["level"]
        if level == "总入口":
            continue
        parent = items.get(item["parent"])
        if (not parent or parent["level"] != LEVELS[LEVELS.index(level)-1]
                or (level != "分区" and parent["kind"] != item["kind"])
                or parent["mode"] == "原版无此项"):
            raise ValueError(gid + " 鉴赏层级或上级编号不符")
        if level == "分区" and not children[gid] and item["mode"] not in ("原版无此项", "待核实"):
            raise ValueError(gid + " 已确认存在的分区须逐条登记内容，未能盘点时标待核实")


def draft(folder):
    with (folder / "鉴赏复查.csv").open("x", encoding="utf-8-sig", newline="") as f:
        csv.writer(f).writerow(REVIEW)


def assess(gui, results, folder, table, read_csv, ready_flows, ready_keys):
    if "gallery" not in gui:
        return True, set(), ["本轮未附鉴赏清单，GUI 汇总不含四类鉴赏的解锁和完整使用结论。", ""]
    items = gui["gallery"]
    second = {}
    path = folder / "鉴赏复查.csv"
    if path.is_file():
        for r in read_csv(path, REVIEW):
            gid, scenes, verdict, memo = [r[h] for h in REVIEW]
            if not gid or gid in second:
                raise ValueError("鉴赏复查编号为空或重复 " + gid)
            second[gid] = (set(identifiers(scenes)), verdict, memo)
    ok, blocked, rows = {}, set(), []
    totals, done = Counter(), Counter()
    excluded = 0
    for gid in sorted(items, key=lambda g: LEVELS.index(items[g]["level"])):
        item = items[gid]
        kind, level, mode = item["kind"], item["level"], item["mode"]
        miss = []
        if mode == "待核实" or any(item[h] in ("待核实", "未知", "—") for h in ("trigger", "proof")):
            miss.append("条件或依据待核实")
        if item["parent"] and not ok[item["parent"]]:
            miss.append("上级未通过")
        ids, verdict, note = second.get(gid, (set(), "", ""))
        if ids != set(item["fids"]) or verdict != "一致" or note in ("", "未知", "待核实", "—"):
            miss.append("复查缺失或有差异")
        linked = set()
        for fid in item["fids"]:
            flow = gui["flows"][fid]
            key = flow["来源页"] + "." + flow["控件编号"]
            automatic = flow["控件编号"] == "@自动"
            if not automatic:
                linked.add(key)
            if fid not in ready_flows or (not automatic and key not in ready_keys):
                miss.append("场景未通过 " + fid)
        stages = []
        for case, code in item["codes"].items():
            state, method, evidence = results[code]
            if state != "通过" or method != "E2E" or not evidence:
                miss.append(case + " " + state)
            elif str((folder / evidence).resolve()) in gui["refs"]:
                miss.append(case + " 不能只用原版依据")
            elif (folder / evidence).suffix.lower() in (".png", ".jpg", ".jpeg", ".bmp", ".webp"):
                miss.append(case + " 单张截图不足以验证全程，请附实测索引")
            stages.append(case[-2:] + " " + state)
        ok[gid] = not miss
        if miss:
            blocked.update(linked)
        absent = mode == "原版无此项" and not miss
        if absent:
            excluded += 1
        else:
            category = kind + "·" + level
            totals[category] += 1
            done[category] += int(not miss)
        rows.append([gid, kind, level, item["title"], item["parent"] or "—", mode,
                     item["trigger"], item["proof"], " ".join(item["fids"]),
                     "、".join(stages), note, "，".join(miss) or ("已核实无此项" if absent else "通过"),
                     "√" if not miss and not absent else ""])
    extras = sorted(set(second) - set(items))
    lines = ["## 四类鉴赏与开放条件", "",
             "各层分别统计，分区入口与内容不合并计数。检查序号对应 EXT 用例，实测与文件见逐项记录。", "",
             *table(["分类与层级", "通过", "登记"], [[k, done[k], n] for k, n in totals.items()]), "",
             f"核实原版无此项的分区 {excluded} 个。复查新增待补录 {len(extras)} 项。", ""]
    if extras:
        lines.extend(["初查漏项 " + "、".join(extras) + "。须补录、补测并重查。", ""])
        for gid in extras:
            for fid in second[gid][0]:
                flow = gui["flows"].get(fid)
                if flow:
                    blocked.add(flow["来源页"] + "." + flow["控件编号"])
    lines.extend([*table(["编号", "分类", "层级", "对象", "上级", "开放方式", "条件与时点", "依据",
                          "关联场景", "检查序号及结果", "独立复查", "结论", "通过"], rows), ""])
    return all(ok.values()) and not extras, blocked, lines
