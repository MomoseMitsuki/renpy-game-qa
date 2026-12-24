"""Connect each TIPS rule to the original, live GUI scenarios and independent recheck."""
import csv
import re
from collections import defaultdict
from functools import lru_cache

from gui_flows import file_digest
from settings_e2e import link

HEAD = ["规则编号", "TIPS编号", "触发条件与时点", "原版内容", "原版素材与依据",
        "进场场景", "离场场景", "反例场景", "反例与预期"]
OBS = ["规则编号", "实测TIPS编号", "内容核对", "反例核对", "实际观察"]
PART = ["规则编号", "部件", "原版文件", "移植文件", "来源结论", "加载与转换记录", "证据"]
REVIEW = ["规则编号", "TIPS编号", "进场场景", "离场场景", "反例场景", "复查结论", "复查记录"]


def known(value):
    return value not in ("", "待核实", "未知", "—", "未测", "不适用")


def prepare(gui, rows, records, cases):
    tips = gui["tips"] = {}
    for record in records:
        values = [record[h] for h in HEAD]
        rid, tip, condition, content, source, on, off, other, negative = values
        if not re.fullmatch(r"[\w-]+", rid) or rid in tips or not all(values):
            raise ValueError("TIPS 规则编号无效、重复或缺列值 " + rid)
        if len({on, off, other}) != 3 or not {on, off, other} <= gui["flows"].keys():
            raise ValueError(rid + " 进场、离场和反例须关联三个分别登记的场景")
        for fid in (on, off):
            if gui["flows"][fid]["转场类型"] == "无切页":
                raise ValueError(rid + " 同页出现或消失也须录屏。请填实际转场类型，瞬间切换填直切")
        keys = []
        for n in range(1, 8):
            case = f"TIP-{n:02d}"
            code = f"T.{rid}/{case}"
            name, action, expect, method = cases[case]
            rows.append([code, tip, condition if n != 2 else negative, source, name, action,
                         expect + ("。原版内容 " + content if n == 1 else ""), method])
            keys.append(code)
        tips[rid] = dict(tip=tip, condition=condition, content=content, source=source,
                         scenes=[on, off, other], negative=negative, checks=keys)
    if not tips:
        raise ValueError("TIPS 清单为空。确认本版无提示时省略 --tips 并记录范围依据")


def draft(gui, folder):
    for name, header in (("TIPS实测.csv", OBS), ("TIPS素材.csv", PART), ("TIPS复查.csv", REVIEW)):
        with (folder / name).open("x", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(header)
            if header == OBS:
                for rid in gui["tips"]:
                    writer.writerow([rid, "", "", "", ""])


def collect(folder, name, head, read_csv):
    path = folder / name
    records = {}
    if path.is_file():
        for r in read_csv(path, head):
            rid = r["规则编号"]
            key = (rid, r["部件"]) if head == PART else rid
            if not rid or key in records:
                raise ValueError(name + " 编号或部件重复或缺失 " + rid)
            fields = head[2:] if head == PART else head[1:]
            records[key] = [r[h] for h in fields]
    return records


def material(gui, folder, base, records):
    digest = lru_cache(maxsize=1024)(file_digest)
    verified, lines = defaultdict(list), []
    for (rid, part), values in records.items():
        a, b, claim, trace, evidence = values
        if rid not in gui["tips"]:
            raise ValueError("TIPS 素材规则未登记 " + rid)
        gaps, refs, files = [], [], []
        if not known(part) or not known(trace):
            gaps.append("缺部件或实际加载记录")
        for src, label in ((a, "原版"), (b, "移植版"), (evidence, "证据")):
            path = (folder / src).resolve()
            if src and path.is_file() and path.stat().st_size:
                refs.append(link(label, path, base))
                files.append(path)
            else:
                refs.append("—")
                files.append(None)
                if src or label == "证据":
                    gaps.append("缺有效" + label + "文件")
        if gui["native"]:
            if claim != "本作设计":
                gaps.append("原生项目按本作设计核对")
        elif claim in ("原文件一致", "原素材转换"):
            if not all(files[:2]):
                gaps.append("缺两侧源文件")
            else:
                for i in (0, 1):
                    refs[i] += " · " + digest(files[i])[:12]
                if files[0].samefile(files[1]):
                    gaps.append("两侧须分别取证")
                if claim == "原文件一致" and digest(files[0]) != digest(files[1]):
                    gaps.append("文件 SHA-256 不同")
        elif claim != "原版动态绘制":
            gaps.append("未证实原版来源")
        verified[rid].append(not gaps)
        lines.append([rid, part, refs[0], refs[1], claim, trace, refs[2], "，".join(gaps) or "记录完整"])
    return verified, lines


def assess(gui, results, folder, base, table, read_csv, ready_flows, ready_keys):
    if "tips" not in gui:
        return True, set(), []
    tips = gui["tips"]
    observed = collect(folder, "TIPS实测.csv", OBS, read_csv)
    reviews = collect(folder, "TIPS复查.csv", REVIEW, read_csv)
    parts, sources = material(gui, folder, base, collect(folder, "TIPS素材.csv", PART, read_csv))
    blocked, summary = set(), []
    passed = 0
    for rid, rule in tips.items():
        item, text, neg, note = observed.get(rid, [""] * 4)
        rv = reviews.get(rid, [""] * 6)
        issues, linked = [], set()
        if not all(known(rule[h]) for h in ("tip", "condition", "content", "source", "negative")):
            issues.append("原版条件或依据不全")
        if item != rule["tip"] or text != "一致" or not known(note):
            issues.append("提示编号、内容或观察未核实")
        if neg != "一致":
            issues.append("反例未通过")
        if not parts[rid] or not all(parts[rid]):
            issues.append("素材未核实")
        if rv[:4] != [rule["tip"], *rule["scenes"]] or rv[4] != "一致" or not known(rv[5]):
            issues.append("复查缺失或不一致")
        for fid in rule["scenes"]:
            flow = gui["flows"][fid]
            key = flow["来源页"] + "." + flow["控件编号"]
            automatic = flow["控件编号"] == "@自动"
            if not automatic:
                linked.add(key)
            if fid not in ready_flows or (not automatic and key not in ready_keys):
                issues.append("场景未通过 " + fid)
        for code in rule["checks"]:
            state, method, evidence = results[code]
            if state != "通过" or method != "E2E" or not evidence:
                issues.append(code.split("/")[1] + " " + state)
            elif str((folder / evidence).resolve()) in gui["refs"]:
                issues.append("只提供了原版依据")
            elif (folder / evidence).suffix.lower() in (".png", ".jpg", ".jpeg", ".bmp", ".webp"):
                issues.append("单张图不能证明操作全程")
        if issues:
            blocked.update(linked)
        else:
            passed += 1
        summary.append([rid, rule["condition"], rule["tip"], rule["content"], item, rule["negative"],
                        *rule["scenes"], note, rv[5], "，".join(dict.fromkeys(issues)) or "一致",
                        "" if issues else "√"])
    extra = (set(reviews) | set(observed)) - set(tips)
    for rid in extra:
        for fid in reviews.get(rid, [])[1:4]:
            f = gui["flows"].get(fid)
            if f:
                blocked.add(f["来源页"] + "." + f["控件编号"])
    count = len(tips) + len(extra)
    notes = ["## TIPS 触发与显示", "", f"按条件核实 **{passed} / {count}** 条规则。进场、离场和反例对应下方同编号场景。", ""]
    if extra:
        notes += ["复查或实测新增待补录 " + "、".join(sorted(extra)), ""]
    notes += [*table(["规则", "条件与时点", "预期编号", "原版内容", "实测编号", "反例与预期",
                      "进场", "离场", "反例", "观察", "复查", "结论", "通过"], summary), "",
              "### TIPS 素材来源", "", "表中摘要为 SHA-256 前 12 位，原文件一致按完整摘要比较。转换、绘制与运行中实际使用情况须另核对证据。", "",
              *table(["规则", "部件", "原版", "移植版", "来源", "加载与转换", "证据", "记录检查"], sources), ""]
    return passed == count, blocked, notes
