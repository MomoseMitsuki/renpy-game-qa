"""Build a per-game checklist and validate recorded results. No game access."""
import argparse
import csv
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
import settings_e2e as settings
import gui_e2e
import gui_flows
import gallery
import tips

ROOT = Path(__file__).resolve().parents[1]
ITEM = ["功能编号", "对象", "入口与条件", "依据", "用例", "本作操作", "本作预期"]
FIXED = ["编号", "对象", "入口与条件", "依据", "检查项", "实际操作", "通过判据", "最低要求"]
RESULT = ["状态", "方式", "实测或原因", "证据文件", "缺陷与复验"]
STATES = ["通过", "失败", "部分", "阻塞", "未测", "不适用"]
MODES = ["核对", "单测", "实跑", "E2E"]


def require(ok, message):
    if not ok:
        raise ValueError(message)


def catalog():
    cases = {}
    src = ROOT / "references" / "cases.md"
    for line in src.read_text(encoding="utf-8-sig").splitlines():
        if not line.startswith("|") or line.startswith(("| 编号 ", "|---")):
            continue
        fields = [s.strip() for s in line.strip("|").split("|")]
        require(len(fields) == 4 and all(fields), "用例库有无效行 " + line)
        code, name, step, expect = fields
        key = code.rstrip("*")
        require(re.fullmatch("[A-Z]+-[0-9]+", key) and key not in cases, "错误或重复用例 " + code)
        cases[key] = (name, step, expect, "核对" if code.endswith("*") else "E2E")
    require(cases, "用例库为空")
    return cases


def read_csv(path, headers, optional=None):
    with path.open(encoding="utf-8-sig", newline="") as src:
        reader = csv.DictReader(src)
        if optional and optional not in (reader.fieldnames or []):
            headers = [h for h in headers if h != optional]
        require(reader.fieldnames and sorted(reader.fieldnames) == sorted(headers),
                f"{path} 需保留列 " + " / ".join(headers))
        for n, row in enumerate(reader, 2):
            require(None not in row and None not in row.values(), f"{path} 第 {n} 行列数错误")
            yield {k: v.strip() for k, v in row.items()}


def select(spec, cases):
    selected = {}
    for part in re.split(r"[\s,，、]+", spec.strip().upper()):
        keys = [k for k in cases if k == part or k.split("-")[0] == part]
        require(keys, "未知用例或组 " + part)
        selected.update(dict.fromkeys(keys))
    return selected


def expand(args, cases):
    if not args.inventory:
        keys = select(args.groups, cases) if args.groups is not None else cases
        return [[k, "", "", "", *cases[k]] for k in keys]
    rows, used = [], set()
    for row in read_csv(args.inventory, ITEM):
        ident, obj, entry, source, spec, step, exp = [row[h] for h in ITEM]
        require(re.fullmatch(r"[\w.-]+", ident) and ident not in used, "无效或重复的功能编号 " + ident)
        used.add(ident)
        require(obj and entry and source, ident + " 缺对象、入口与条件或依据")
        if not spec:
            require(step and exp, ident + " 自定义项须写操作和预期")
            rows.append([ident + "/CUSTOM", obj, entry, source, "自定义", step, exp, "E2E"])
        else:
            for key in select(spec, cases):
                name, action, expected, mode = cases[key]
                title = obj if step and exp else name
                rows.append([ident + "/" + key, obj, entry, source, title,
                             step or action, exp or expected, mode])
    require(rows, "功能表为空，请先完成本作盘点")
    return rows


def plan(args):
    require(args.build.strip() and args.platform.strip(), "请填写构建和平台")
    require(not args.flows or args.gui, "--flows 必须与 --gui 同时使用")
    require(not args.gallery or args.flows, "--gallery 必须与 --gui 及 --flows 一起使用")
    require(not args.tips or args.flows, "--tips 必须与 --gui 及 --flows 一起使用")
    require(not (args.native or args.original) or args.flows, "--original 或 --native 用于 --flows 对照表")
    if args.gui:
        gui, shots, rows = gui_e2e.prepare(args.gui, read_csv(args.gui, gui_e2e.HEAD))
        if args.flows:
            gui_flows.add(gui, rows, read_csv(args.flows, gui_flows.HEAD), args.flows, args.original, args.native)
            if args.gallery:
                gallery.prepare(gui, rows, read_csv(args.gallery, gallery.HEAD), catalog())
            if args.tips:
                tips.prepare(gui, rows, read_csv(args.tips, tips.HEAD), catalog())
    elif args.settings:
        controls, shots, rows = settings.prepare(args.settings, read_csv(args.settings, settings.HEAD))
    else:
        rows = expand(args, catalog())
    args.folder.mkdir(parents=True, exist_ok=False)
    meta = {"build": args.build, "platform": args.platform,
            "source": "本作功能表" if args.inventory else "通用候选", "rows": rows}
    if args.gui:
        meta.update(source="GUI 控件 E2E", gui=gui)
        if args.flows:
            gui_flows.write_actual(gui, args.folder)
            if args.gallery:
                gallery.draft(args.folder)
            if args.tips:
                tips.draft(gui, args.folder)
        else:
            gui_flows.draft(gui, args.folder / "待补状态与转场.csv")
            print("当前是盘点草稿。补齐待补状态与转场.csv 后使用 --flows 在新目录生成正式计划。")
    elif args.settings:
        meta.update(source="设置 E2E", settings=controls)
    if args.settings or args.gui:
        (args.folder / "screens").mkdir()
        for name, data in shots.items():
            (args.folder / name).write_bytes(data)
    with (args.folder / "plan.json").open("x", encoding="utf-8") as out:
        json.dump(meta, out, ensure_ascii=False, indent=2)
    path = args.folder / "checks.csv"
    with path.open("x", encoding="utf-8-sig", newline="") as out:
        writer = csv.writer(out)
        writer.writerow(FIXED + RESULT)
        for row in rows:
            writer.writerow(row + ["未测", "", "", "", ""])
    print(f"已生成 {len(rows)} 项，均未测。{path}")
    if args.settings or args.gui:
        title = "GUI待测表.md" if args.gui else "设置待测表.md"
        report(argparse.Namespace(folder=args.folder, out=args.folder / title, review=None))


def escape(s):
    return str(s).replace("|", "｜").replace("\r", " ").replace("\n", " ")


def report(args):
    meta = json.loads((args.folder / "plan.json").read_text(encoding="utf-8"))
    require(not args.review or "gui" in meta, "--review 仅用于 --gui 生成的计划")
    strict = getattr(args, "require_complete", False)
    require(not strict or "gui" in meta, "--require-complete 仅用于 GUI 计划")
    original = {r[0]: r for r in meta["rows"]}
    base = args.out.parent if args.out else Path.cwd()
    results, observations = {}, {}
    seen, counts, errors, details = set(), defaultdict(Counter), [], []
    for row in read_csv(args.folder / "checks.csv", FIXED + RESULT):
        code = row["编号"]
        if code not in original or code in seen:
            errors.append("未知或重复编号 " + code)
            continue
        seen.add(code)
        if [row[h] for h in FIXED] != original[code]:
            errors.append(code + " 与原计划不同，请保留固定列")
        state, mode, actual, evidence, issue = [row[h] for h in RESULT]
        if state not in STATES or (mode and mode not in MODES):
            errors.append(code + " 状态或方式无效")
        if state != "未测" and not actual:
            errors.append(code + " 缺实测或原因")
        if state in ("通过", "失败", "部分"):
            if not mode or not evidence:
                errors.append(code + " 缺方式或证据文件")
        if state == "通过" and row["最低要求"] != "核对" and mode != "E2E":
            errors.append(code + " 通过需要 E2E，单测、资料核对或普通实跑均不足")
        results[code] = (state, mode, evidence)
        observations[code] = actual
        if evidence:
            proof = args.folder / evidence
            if not proof.is_file() or not proof.stat().st_size:
                errors.append(code + " 找不到非空证据文件 " + evidence)
            else:
                evidence = settings.link("查看证据", proof, base)
        group = code.split("/")[-1].split("-")[0]
        counts[group][state] += 1
        label = " · ".join(dict.fromkeys(x for x in (row["对象"], row["检查项"]) if x))
        details.append([state, code, label, mode, actual, evidence, issue])
    missing = sorted(set(original) - seen)
    if missing:
        errors.append("遗漏编号 " + ", ".join(missing))
    require(not errors, "\n".join(errors))
    total = sum(counts.values(), Counter())
    def table(header, rows):
        def line(values):
            return "| " + " | ".join(map(escape, values)) + " |"
        return [line(header), line(["---"] * len(header)), *(line(r) for r in rows)]
    summary = [[k] + [c[s] for s in STATES] for k, c in counts.items()]
    summary.append(["合计"] + [total[s] for s in STATES])
    order = ["失败", "阻塞", "部分", "未测", "通过", "不适用"]
    details.sort(key=lambda r: order.index(r[0]))
    steps = [[r[0], r[1] or r[4], r[2], r[5], r[6], r[3]] for r in meta["rows"]]
    matrix = settings.matrix(meta["settings"], results, args.folder, base, table) if "settings" in meta else []
    scope = f"{len(meta['settings'])} 项设置 · {len(seen)} 条检查记录" if matrix else f"共 {len(seen)} 项"
    if "gui" in meta:
        complete, matrix = gui_e2e.matrix(meta["gui"], results, args.folder, base, table, args.review, read_csv, observations)
        scope = f"{len(meta['gui']['controls'])} 个控件 · {len(seen)} 条检查记录"
    md = "\n".join([
        "# Ren'Py 测试记录", "",
        f"**{meta['build']}** · {meta['platform']} · {meta['source']} · {scope}", "",
        "仅汇总本轮清单。请另核对功能、路线和平台覆盖范围，以及每份证据的实际内容。", "",
        *matrix, "## 检查明细统计", "", *table(["组", *STATES], summary), "", "## 逐项记录", "",
        *table(["状态", "编号", "对象与检查项", *RESULT[1:]], details), "",
        "## 操作与通过判据", "",
        *table(["编号", "对象", "入口与条件", "实际操作", "通过判据", "依据"], steps), ""
    ])
    if args.out:
        with args.out.open("x", encoding="utf-8") as out:
            out.write(md)
        print(f"已汇总 {len(seen)} 项。{args.out}")
    else:
        print(md)
    if strict and not complete:
        raise ValueError("GUI 仍有未对齐页面、未通过控件、状态、转场、声音、鉴赏或 TIPS 缺口，或缺少可验收对象，请查阅报告")


def main():
    parser = argparse.ArgumentParser(description="按本作功能生成清单，检查并汇总人工或自动化实测记录")
    commands = parser.add_subparsers(dest="action", required=True)
    p = commands.add_parser("plan", help="创建新的测试目录")
    p.add_argument("folder", type=Path)
    p.add_argument("--build", required=True)
    p.add_argument("--platform", required=True)
    source = p.add_mutually_exclusive_group()
    source.add_argument("--inventory", type=Path, help="本作功能表 CSV")
    source.add_argument("--settings", type=Path, help="按页面截图建立的设置表 CSV，生成逐项 E2E 验收表")
    source.add_argument("--gui", type=Path, help="按截图列出的全 GUI 控件 CSV，包含设置页")
    p.add_argument("--flows", type=Path, help="配合 --gui 登记按钮状态、去向和有向转场。省略时生成盘点草稿")
    p.add_argument("--gallery", type=Path, help="配合 --gui 和 --flows 登记鉴赏入口、分区、条目及差分")
    p.add_argument("--tips", type=Path, help="配合 --gui 和 --flows 登记 TIPS 触发条件、素材与进出场")
    baseline = p.add_mutually_exclusive_group()
    baseline.add_argument("--original", help="待对照的原作、发行版本、补丁及平台")
    baseline.add_argument("--native", action="store_true", help="仅限无移植原版的原生项目，按本作设计验收")
    source.add_argument("--groups", help="逗号分隔的组或编号，默认列出整个用例库")
    r = commands.add_parser("report", help="校验记录并输出 Markdown")
    r.add_argument("folder", type=Path)
    r.add_argument("--out", type=Path, help="另存为新文件，默认打印")
    r.add_argument("--review", type=Path, help="测试结束后独立遍历得到的 GUI 复查 CSV")
    r.add_argument("--require-complete", action="store_true", help="GUI 仍有差异或未通过控件时保留报告并以非零状态退出")
    args = parser.parse_args()
    try:
        (plan if args.action == "plan" else report)(args)
    except (OSError, ValueError, KeyError, csv.Error) as exc:
        sys.exit("未完成 " + str(exc))


if __name__ == "__main__":
    main()
