"""Screen inventories, per-control E2E records and independent second-pass comparison."""
from hashlib import sha256
from os.path import normcase
import re

from settings_e2e import CHECKS, img_kind, link
import gui_flows
import gui_media
import gallery
import tips

HEAD = ["页面编号", "页面与入口", "初查截图", "控件编号", "控件与位置", "初态及条件", "玩家操作", "预期及依据", "类型"]
REVIEW = ["页面编号", "复查控件编号", "复查截图", "复查结论", "复查记录", "复查场景编号"]
COMMON = (
    ("操作命中", "用真实玩家输入，核对命中、可用状态和边界", "可用时按约定响应，禁用时不执行被禁止动作，无误触"),
    ("实际功能", "从正常入口触发并追踪最终结果", "达到本作预期的目标页面、音画、剧情或数据变化"),
    ("后续与副作用", "验证返回、取消、继续或重入等适用路径", "后续可正常操作，没有误推进、残留热区或错误写入"),
)
EMPTY = ("无控件", "待核实")


def identifier(key):
    if not re.fullmatch(r"[\w-]+", key) or key in EMPTY:
        raise ValueError("GUI 编号为空、含分隔符或使用保留字 " + key)


def source_id(path):
    return sha256(normcase(str(path.resolve())).encode()).hexdigest()


def prepare(src, records):
    pages, controls, shots, rows = {}, {}, {}, []
    cache = {}
    for row in records:
        pid, entry, photo, cid, name, state, operation, expect, kind = [row[h] for h in HEAD]
        identifier(pid)
        if not entry or kind not in ("普通", "设置", *EMPTY):
            raise ValueError(pid + " 请填写页面与入口及有效类型")
        page = pages.get(pid)
        if page is None:
            image, digest, original = "", "", ""
            if photo:
                path = (src.parent / photo).resolve()
                original = source_id(path)
                if path not in cache:
                    data = path.read_bytes()
                    digest = sha256(data).hexdigest()
                    image = "screens/" + digest[:16] + "." + img_kind(data)
                    cache[path] = image, digest
                    shots[image] = data
                image, digest = cache[path]
            page = pages[pid] = dict(entry=entry, image=image, digest=digest, original=original,
                                     reason="", status="", ids=[], source=photo)
        elif (page["entry"], page["source"]) != (entry, photo):
            raise ValueError(pid + " 同一页面编号须对应同一入口与截图，不同状态请另编号")
        if page["status"] or (kind in EMPTY and (cid or page["ids"] or not expect)):
            raise ValueError(pid + " 无控件或待核实页只登记一行，控件编号留空，预期列写原因")
        if kind in EMPTY:
            page.update(status=kind, reason=expect)
            continue
        identifier(cid)
        key = pid + "." + cid
        if key in controls or not all((name, state, operation, expect)):
            raise ValueError(key + " 控件重复或缺少位置、初态、操作、预期")
        page["ids"].append(cid)
        checks = CHECKS if kind == "设置" else COMMON
        controls[key] = dict(page=pid, name=name, state=state, operation=operation, expect=expect,
                             kind=kind, count=len(checks))
        for n, (label, action, goal) in enumerate(checks, 1):
            rows.append([f"{key}/GUI-{n:02d}", name, entry + " · " + state, expect, label,
                         operation + "。"+ action, goal, "E2E"])
    if not pages:
        raise ValueError("GUI 表为空，请先截图并逐页登记")
    for page in pages.values():
        del page["source"]
    return dict(pages=pages, controls=controls), shots, rows


def recheck(source, read_csv):
    seen = {}
    if source:
        for record in read_csv(source, REVIEW, optional="复查场景编号"):
            pid, codes, shot, verdict, memo = (record[h] for h in REVIEW[:-1])
            text = record.get("复查场景编号", "")
            flows = [] if text in ("", "无场景") else re.split(r"[\s,，、]+", text)
            if len(set(flows)) != len(flows):
                raise ValueError(pid + " 复查场景编号重复")
            identifier(pid)
            if pid in seen or verdict not in ("一致", "有差异", "阻塞", "未复查"):
                raise ValueError(pid + " 复查页面重复或结论无效")
            ids = [] if codes in ("", "无控件") else re.split(r"[\s,，、]+", codes)
            for cid in ids:
                identifier(cid)
            if len(set(ids)) != len(ids):
                raise ValueError(pid + " 复查控件编号重复")
            path = (source.parent / shot).resolve() if shot else None
            if path:
                img_kind(path.read_bytes())
            if verdict == "一致" and not (memo and path and codes):
                raise ValueError(pid + " 复查一致须有控件清单、复查截图和复查记录")
            seen[pid] = dict(ids=set(ids), path=path, verdict=verdict, memo=memo,
                             flows=set(flows) if text else None)
    return seen


def matrix(gui, results, folder, base, table, review, read_csv, observations):
    pages, controls = gui["pages"], gui["controls"]
    follow = recheck(review, read_csv)
    actual = gui_flows.read_actual(gui, folder, read_csv)
    media = gui_media.assess(gui, folder, base, actual, read_csv, table)
    cleared, photo_sizes, photo_hashes = set(), set(), set()
    comparisons, marks = [], []
    missing = 0
    by_page = dict.fromkeys(pages, 0)
    sources = {p["original"] for p in pages.values() if p["original"]}
    initial = {folder / p["image"]: p["digest"] for p in pages.values() if p["image"]}
    for path, digest in initial.items():
        if sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError("GUI 初查截图已改变 " + str(path))
        photo_sizes.add(path.stat().st_size)
        photo_hashes.add(digest)
    first_links = {}
    for pid in [*pages, *(key for key in follow if key not in pages)]:
        page, check = pages.get(pid), follow.get(pid)
        notes = []
        shot_a, shot_b = "缺图", "缺图"
        if page is None:
            notes.append("复查新增页面")
        elif page["image"]:
            shot_a = link("初查", folder / page["image"], base)
        else:
            notes.append("初查缺图")
        first_links[pid] = shot_a
        if page and page["status"] == "待核实":
            notes.append("初查待核实")
        if page and pid not in media[0]:
            notes.append("本页双版截图未核对一致")
        if check is None:
            notes.append("未复查")
        else:
            if check["path"]:
                if check["path"] in initial or source_id(check["path"]) in sources:
                    raise ValueError(pid + " 请提供重新遍历时的截图")
                shot_b = link("复查", check["path"], base)
            if check["verdict"] != "一致":
                notes.append(check["verdict"])
            notes.extend(gui_flows.compare(gui, pid, check))
            previous = set(page["ids"]) if page else set()
            missing += len(check["ids"] - previous)
            for diff, label in ((check["ids"] - previous, "初查漏列"), (previous - check["ids"], "复查未找到")):
                if diff:
                    notes.append(label + " " + "、".join(sorted(diff)))
        if not notes:
            cleared.add(pid)
        memo = " · ".join(filter(None, (page and page["reason"], check and check["memo"])))
        comparisons.append([pid, page["entry"] if page else "待补录", shot_a, shot_b,
                            len(page["ids"]) if page else "—", len(check["ids"]) if check else "—",
                            "，".join(notes) or "一致", memo])
    all_flows, ready_keys, failed_keys, flow_table, ready_flows = gui_flows.summary(
        gui, results, observations, cleared, folder, base, table, link, photo_sizes, photo_hashes,
        actual, media)
    e2e_keys = {key for key in ready_keys if all(
        results[f"{key}/GUI-{n:02d}"][0] in ("通过", "不适用")
        for n in range(1, controls[key]["count"] + 1))}
    extras_ok, withheld, gallery_table = gallery.assess(
        gui, results, folder, table, read_csv, ready_flows, e2e_keys)
    tips_ok, pending_tips, tips_table = tips.assess(
        gui, results, folder, base, table, read_csv, ready_flows, e2e_keys)
    checked = set()
    passed = 0
    for key, item in controls.items():
        pid = item["page"]
        states = []
        for n in range(1, item["count"] + 1):
            code = f"{key}/GUI-{n:02d}"
            state, mode, evidence = results[code]
            if state == "不适用" and n <= 3:
                raise ValueError(code + " 核心检查不可跳过，无法操作请说明阻塞或缺失")
            if state == "通过":
                if not pages[pid]["image"] or mode != "E2E" or not evidence:
                    raise ValueError(code + " 缺初查截图或 E2E 证据")
                proof = folder / evidence
                if proof not in checked and proof.stat().st_size in photo_sizes and sha256(proof.read_bytes()).hexdigest() in photo_hashes:
                    raise ValueError(code + " 初查原图不能单独作为 E2E 证据")
                checked.add(proof)
            states.append(state)
        extras = "、".join(label+" "+state for (label, _, _), state in zip(CHECKS[3:], states[3:])) or "—"
        pending = [name for name, keys in (("鉴赏", withheld), ("TIPS", pending_tips)) if key in keys]
        signed = pid in cleared and key in e2e_keys and not pending
        passed += int(signed)
        by_page[pid] += int(signed)
        marks.append([key, first_links[pid], item["name"], item["state"], item["operation"],
                      item["expect"], *states[:3], extras, "有差异" if key in failed_keys else ("已核实" if key in ready_keys else "待核实"),
                      "、".join(pending) + "待核" if pending else ("已对齐" if pid in cleared else "待复核"), "√" if signed else ""])
    covered = len(cleared) == len(comparisons)
    for row in comparisons:
        pid = row[0]
        found = set(pages.get(pid, {}).get("ids", [])) | follow.get(pid, {}).get("ids", set())
        row.insert(6, f"{by_page.get(pid, 0)} / {len(found)}" if found else "—")
    complete = (covered and all_flows and extras_ok and tips_ok and passed == len(controls)
                and bool(controls or gui.get("tips")))
    return complete, ["## GUI 逐控件验收", "",
            f"控件通过 **{passed} / {len(controls) + missing}**，两轮清单对齐 **{len(cleared)} / {len(comparisons)}** 个页面或状态。分母为两轮候选编号的并集，含待核实项。", "",
            f"初查登记 {len(controls)} 个控件，复查另发现 {missing} 个待补录控件。" if review else "尚未提交独立复查表，通过栏暂留空。", "",
            ("两轮已登记的页面和控件编号一致。仍需核对实测证据与未发现的入口。" if covered else
             "查漏未完成。请补录差异、补测并重新遍历，不能据此宣称全界面通过。"), "",
            "## 二次查漏", "",
            *table(["页面", "入口与状态", "初查图", "复查图", "初查数", "复查数", "通过 / 发现", "差异", "复查记录"], comparisons), "",
            "## 控件明细", "",
            *table(["控件编号", "原图", "控件与位置", "初态", "操作", "预期", "命中与边界", "实际功能", "后续与关联", "设置补测", "状态、转场与声音", "查漏", "通过"], marks), "",
            *tips_table, *gallery_table, *flow_table]
