"""Evidence for port fidelity. Missing material keeps the functional E2E results visible."""
import csv
from collections import defaultdict
from pathlib import Path

import compare_frames
import gui_sound
from settings_e2e import img_kind, link

SHOTS = ["对象", "状态与时点", "原版截图", "移植版截图", "条件相同", "并排结论", "外观与反馈"]
MOVIES = ["场景编号", "逐帧目录", "转场结论", "时序与输入观察"]


def targets(gui):
    return {**{"页/" + k: v["entry"] for k, v in gui["pages"].items()},
            **{"场景/" + k: v["条件与输入"] for k, v in gui["flows"].items()}}


def draft(gui, folder):
    if gui["native"]:
        return
    gui_sound.draft(gui, folder)
    for name, header, rows in (
        ("双版截图.csv", SHOTS, [[k, v] + [""] * 5 for k, v in targets(gui).items()]),
        ("转场录屏.csv", MOVIES, [[fid, "", "", ""] for fid in gui["flows"]]),
    ):
        with (folder / name).open("x", encoding="utf-8-sig", newline="") as f:
            out = csv.writer(f)
            out.writerow(header)
            out.writerows(rows)


def need_movie(flow, observed):
    for row in (flow, observed):
        if row["目标页"] != flow["来源页"] or row["转场类型"] != "无切页":
            return True
    return False


def present(text):
    return text not in ("", "—", "待核实", "未知", "未测", "不适用")


def assess(gui, folder, base, actual, read_csv, table):
    if "flows" not in gui or gui.get("native"):
        return set(gui["pages"]), set(gui.get("flows", {})), set(), []
    expected = targets(gui)
    photos = defaultdict(list)
    movies = {}
    rows, clips = [], []
    seen = set()
    valid = set()
    verified_images = set()
    failed = set()
    shotfile = folder / "双版截图.csv"
    if shotfile.exists():
        for r in read_csv(shotfile, SHOTS):
            key, moment, original, port, same, verdict, memo = [r[h] for h in SHOTS]
            if key not in expected or (key, moment) in seen:
                raise ValueError("截图对象未登记或观察时点重复 " + key + " " + moment)
            seen.add((key, moment))
            photos[key].append((moment, original, port, same, verdict, memo))
    for key, title in expected.items():
        ready = True
        for moment, original, port, same, verdict, memo in photos[key] or [(title, "", "", "", "", "")]:
            paths, views, gaps = [], [], []
            for name, s in (("原版", original), ("移植版", port)):
                path = (folder / s).resolve()
                try:
                    if not s or not path.is_file():
                        raise ValueError("缺图")
                    if path not in verified_images:
                        img_kind(path.read_bytes())
                        verified_images.add(path)
                    paths.append(path)
                    views.append("!" + link(name, path, base))
                except (OSError, ValueError):
                    views.append("缺有效截图")
                    gaps.append(name + "缺图或格式错误")
            if len(paths) == 2 and paths[0].samefile(paths[1]):
                gaps.append("同一文件不能代替双版截图")
            if same != "是":
                gaps.append("未确认同条件")
            if not present(moment) or not present(memo):
                gaps.append("缺时点或观察")
            if verdict != "一致":
                gaps.append(verdict or "未比对")
            if verdict == "有差异":
                failed.add(key)
            ready = ready and not gaps
            rows.append([key, moment, *views, memo, "，".join(gaps) or "一致"])
        if ready:
            valid.add(key)
    moviefile = folder / "转场录屏.csv"
    if moviefile.exists():
        for r in read_csv(moviefile, MOVIES):
            fid = r["场景编号"]
            if fid not in gui["flows"] or fid in movies:
                raise ValueError("录屏场景未登记或重复 " + fid)
            movies[fid] = [r[h] for h in MOVIES[1:]]
    for fid, flow in gui["flows"].items():
        path, verdict, memo = movies.get(fid, ("", "", ""))
        if not need_movie(flow, actual[fid]) and not any((path, verdict, memo)):
            continue
        src = "场景/" + fid
        videos = ["—", "—"]
        report, coverage, check = "—", "缺双版录屏和逐帧记录", "待核实"
        if path:
            directory = (folder / path).resolve()
            try:
                files, check, coverage = compare_frames.verify(directory, fid)
                videos = [link(label, f, base) for label, f in zip(("原版", "移植版"), files)]
                report = (link("并排", directory / "index.html", base) + " · " +
                          link("逐帧记录", directory / "frames.csv", base))
            except (OSError, ValueError, KeyError, TypeError, csv.Error) as exc:
                coverage = "记录无效 " + str(exc)
        if verdict == "有差异" or check == "有差异":
            failed.add(src)
        matched = verdict == check == "一致" and present(memo)
        if not matched:
            valid.discard(src)
        label = "一致" if matched else ("有差异" if "有差异" in (verdict, check) else "待核实")
        clips.append([fid, *videos, report, coverage, memo, label])
    notes = ["### 同条件截图对照", "", "同一行左侧为原版，右侧为移植版。图像与录屏需由执行者实际核对。", "",
             *table(["对象", "状态与时点", "原版", "移植版", "外观与反馈", "并排复核"], rows), ""]
    if clips:
        notes += ["### 转场逐帧复核", "", *table(
            ["场景", "原版录屏", "移植版录屏", "查看与复核", "覆盖", "时序与输入", "判定"], clips), ""]
    done_pages = {p for p in gui["pages"] if "页/" + p in valid}
    done_flows = {f for f in gui["flows"] if "场景/" + f in valid}
    differing = {f for f, flow in gui["flows"].items() if any(k in failed for k in (
        "场景/" + f, "页/" + flow["来源页"], "页/" + flow["目标页"]))}
    heard, audio_diffs, sound_table = gui_sound.assess(gui["flows"], folder, base, read_csv, table)
    return done_pages, done_flows & heard, differing | audio_diffs, notes + sound_table
