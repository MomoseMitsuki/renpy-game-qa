"""Compare per-condition button behaviour and directed GUI transitions against pinned evidence."""
import csv
import re
from collections import defaultdict
from hashlib import sha256
from pathlib import Path
import gui_media

HEAD = ["场景编号", "来源页", "控件编号", "条件与输入", "可见", "sensitive", "active",
        "激活与解除", "外观与触发", "目标页", "转场类型", "转场与输入时机", "对照类型", "依据"]
ACTUAL = ["场景编号", "条件相同", "可见", "sensitive", "active", "目标页", "转场类型"]
AUTO = "@自动"
SPECIAL = {"@退出", "@外部", "@待核实"}
BASES = {"原版", "约定适配", "本作设计", "待核实"}


def file_digest(path):
    h = sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def add(gui, rows, records, source, original, native):
    flows = gui["flows"] = {}
    gui["original"] = original.strip() if original else ""
    gui["native"] = native
    refs = gui["refs"] = {}
    for r in records:
        parts = [r[h] for h in HEAD]
        fid, src, cid, trigger, visible, sensitive, active, change, reaction, dst, transition, effect, basis, proof = parts
        if not all(parts) or not re.fullmatch(r"[\w-]+", fid) or fid in flows or fid == "无场景":
            raise ValueError("场景编号重复、无效或字段为空，未知请填待核实 " + fid)
        key = src + "." + cid
        if src not in gui["pages"] or (cid != AUTO and key not in gui["controls"]):
            raise ValueError(fid + " 来源页或控件未登记 " + key)
        if dst not in gui["pages"] and dst not in SPECIAL:
            raise ValueError(fid + " 目标页未登记 " + dst)
        if basis not in BASES or any(v not in ("是", "否", "待核实", "不适用") for v in (visible, sensitive)):
            raise ValueError(fid + " 对照类型、可见或 sensitive 值无效")
        if any((cid == AUTO) != (v == "不适用") for v in (visible, sensitive, active)):
            raise ValueError(fid + " 只有 @自动 的可见、sensitive、active 均填不适用。按钮无激活态请填无此态")
        if basis != "待核实":
            if native != (basis == "本作设计"):
                raise ValueError(fid + " 移植版不能用原生设计代替原版依据，请检查对照类型")
            if not native and gui["original"] in ("", "未知", "待核实"):
                raise ValueError("请用 --original 标明原作及版本，暂无对应依据时将对照类型填待核实")
            ref_path = (source.parent / proof.split("#", 1)[0]).resolve()
            if not ref_path.is_file() or not ref_path.stat().st_size:
                raise ValueError(fid + " 缺少对照依据文件 " + proof)
            if str(ref_path) not in refs:
                refs[str(ref_path)] = file_digest(ref_path)
            r["ref_path"] = str(ref_path)
        flows[fid] = r
        gui["pages"][src].setdefault("scenarios", []).append(fid)
        ref = basis + " · " + proof
        if cid != AUTO:
            rows.append([fid + "/STATE", key, trigger, ref, "可用与激活状态",
                         "分别进入、离开该条件，逐状态截图，移植版与原版并排核对，再验证触发和执行结果",
                         f"可见={visible}，sensitive={sensitive}，active={active}。{change}。{reaction}", "E2E"])
        rows.append([fid + "/NAV", key + " → " + dst, trigger, ref, "页面路径与转场",
                     "核对页面去向、可输入时刻和后续操作。移植版转场双录屏，按时间戳逐帧复核全程", transition + "。" + effect, "E2E"])


def draft(gui, path):
    with path.open("x", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(HEAD)
        for i, key in enumerate(gui["controls"], 1):
            pid, cid = key.split(".")
            writer.writerow([f"F{i:04}", pid, cid] + [""] * (len(HEAD) - 3))


def write_actual(gui, folder):
    gui_media.draft(gui, folder)
    with (folder / "状态与转场实测.csv").open("x", encoding="utf-8-sig", newline="") as f:
        out = csv.writer(f)
        out.writerow(ACTUAL)
        for fid in gui["flows"]:
            out.writerow([fid] + [""] * (len(ACTUAL) - 1))


def read_actual(gui, folder, read_csv):
    if "flows" not in gui:
        return {}
    for path, digest in gui["refs"].items():
        if file_digest(Path(path)) != digest:
            raise ValueError("对照依据已改变，请按当前版本重新核实 " + path)
    actual = {}
    for r in read_csv(folder / "状态与转场实测.csv", ACTUAL):
        fid = r["场景编号"]
        if fid not in gui["flows"] or fid in actual:
            raise ValueError("未知或重复实测场景 " + fid)
        actual[fid] = r
    missing = sorted(set(gui["flows"]) - actual.keys())
    if missing:
        raise ValueError("遗漏实测场景 " + "、".join(missing))
    return actual


def compare(gui, pid, record):
    actual = record["flows"]
    expected = set(gui["pages"].get(pid, {}).get("scenarios", []))
    if actual is None:
        return ["缺复查场景编号"] if expected else []
    return [label + " " + "、".join(sorted(diff)) for label, diff in (
        ("初查漏列场景", actual - expected), ("复查未找到场景", expected - actual)) if diff]


def summary(gui, results, observations, cleared, folder, base, table, link, sizes, hashes, actual, media):
    paired_pages, paired_flows, differences, media_table = media
    states, routes, status = [], [], defaultdict(list)
    checked, failed_keys = set(), set()
    ok_count = 0
    ready_flows = set()
    for fid, r in gui.get("flows", {}).items():
        _, src, cid, trigger, visible, sensitive, active, change, reaction, dst, transition, effect, basis, proof = [r[h] for h in HEAD]
        key = src + "." + cid
        a = actual[fid]
        ref = basis + " · " + proof
        if "ref_path" in r:
            ref = basis + " · " + link(proof, Path(r["ref_path"]), base)
        ready = fid in paired_flows and src in cleared and (dst in cleared or dst in ("@退出", "@外部"))
        failed = fid in differences
        unknown = any(r[h] in ("待核实", "@待核实", "未知") for h in HEAD[3:])
        for kind in (("NAV",) if cid == AUTO else ("STATE", "NAV")):
            code = fid + "/" + kind
            state, mode, evidence = results[code]
            fields = ACTUAL[2:5] if kind == "STATE" else ACTUAL[5:]
            diffs = [h for h in fields if r[h] != a[h]]
            if a["条件相同"] != "是":
                diffs.insert(0, "前置条件")
            failed |= state == "失败" or (
                a["条件相同"] == "是" and not unknown and any(
                    a[h] not in ("", "待核实", "未知") and a[h] != r[h] for h in fields))
            if state == "不适用":
                raise ValueError(code + " 不可跳过，原地或直切也要观察")
            if state == "通过":
                if unknown or mode != "E2E" or not evidence:
                    raise ValueError(code + " 缺明确依据、实际 E2E 或证据，已验证部分请标部分")
                if diffs:
                    raise ValueError(code + " 条件、状态或转场不符或缺测，不能标通过。请记录差异 " + "、".join(diffs))
                path = folder / evidence
                if path not in checked:
                    if path.stat().st_size in sizes and sha256(path.read_bytes()).hexdigest() in hashes:
                        raise ValueError(code + " 初查截图不能单独证明状态或转场")
                    if str(path.resolve()) in gui.get("refs", {}):
                        raise ValueError(code + " 不能用基准文件代替移植版实测证据")
                    checked.add(path)
            ready = ready and state == "通过" and basis in ("原版", "本作设计")
            tail = [ref, observations[code], link("实测", folder / evidence, base) if evidence else "—", state]
            context = [fid, key, trigger, a["条件相同"] or "未测"]
            if kind == "STATE":
                states.append([*context, " / ".join((visible, sensitive, active)),
                               " / ".join(a[h] or "—" for h in fields), change, reaction, *tail])
            else:
                result = "待核实"
                if failed:
                    result = "有差异"
                elif basis == "约定适配":
                    result = "适配差异"
                elif ready:
                    result = "符合设计" if gui.get("native") else "原版一致"
                routes.append([*context, dst, a["目标页"], transition, a["转场类型"], effect, *tail, result])
        if cid != AUTO:
            status[key].append(ready)
            if failed:
                failed_keys.add(key)
        ok_count += int(ready)
        if ready:
            ready_flows.add(fid)
    missing = set(gui["controls"]) - status.keys()
    ready_keys = {key for key, values in status.items() if all(values)}
    complete = not missing and ok_count == len(routes) and len(paired_pages) == len(gui["pages"])
    title = "本作设计（原生项目）" if gui.get("native") else ("原版 " + (gui.get("original") or "待核实"))
    notes = ["## 状态与转场对照及声音复核", "", "对照基准为 " + title, "",
             f"已核实场景 **{ok_count} / {len(routes)}**。约定适配单列，不能作为原版一致。", ""]
    if missing:
        notes.extend(["尚未登记场景的控件有 " + "、".join(sorted(missing)) + "。这些控件保留空勾。", ""])
    prefix = ["场景", "控件", "条件与输入", "同条件"]
    if states:
        notes += ["### 按钮状态", "", "状态三项依次为可见、sensitive、active。", "",
                  *table([*prefix, "基准状态", "实测状态", "激活与解除", "外观与触发",
                          "对照依据", "实际观察", "证据", "状态结果"], states), ""]
    if routes:
        notes += ["### 界面去向与转场", "",
                  *table([*prefix, "基准去向", "实测去向", "基准转场", "实测转场", "转场与输入时机",
                          "对照依据", "实际观察", "证据", "转场结果", "场景复核"], routes), ""]
    return complete, ready_keys, failed_keys, notes + media_table, ready_flows
