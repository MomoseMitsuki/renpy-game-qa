"""Compare actual game sound captures and reconcile an independent second inventory."""
import csv
import wave
from collections import defaultdict
from functools import lru_cache

import compare_audio
from settings_e2e import link

AUDIO = ["场景编号", "声音事件", "原版预期", "原版录音", "移植版录音", "原版触发毫秒", "移植版触发毫秒",
         "起点毫秒", "终点毫秒", "条件相同", "采集校验", "内容与次数", "时序与混音", "听辨结论", "观察与依据"]
RECHECK = ["场景编号", "声音事件", "复查结论", "复查记录"]


def draft(gui, folder):
    for name, header in (("双版录音.csv", AUDIO), ("录音复查.csv", RECHECK)):
        with (folder / name).open("x", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(header)
            if header == AUDIO:
                for fid in gui["flows"]:
                    w.writerow([fid] + [""] * (len(header) - 1))


def collect(folder, name, header, read_csv, flows):
    records = defaultdict(dict)
    path = folder / name
    if path.is_file():
        for r in read_csv(path, header):
            fid, item = r["场景编号"], r["声音事件"]
            if fid not in flows or item in records[fid]:
                raise ValueError(f"{name} 声音事件重复或场景未登记 {fid} {item}，新场景请补入计划")
            records[fid][item] = r
    return records


def present(s):
    return s not in ("", "未知", "待核实", "未测", "不适用", "—")


def assess(flows, folder, base, read_csv, table):
    recordings = collect(folder, "双版录音.csv", AUDIO, read_csv, flows)
    reviews = collect(folder, "录音复查.csv", RECHECK, read_csv, flows)
    inspect = lru_cache(maxsize=1024)(compare_audio.inspect)
    signed, differences, rows = set(), set(), []
    total = 0
    for fid in flows:
        items = list(dict.fromkeys([*recordings[fid], *reviews[fid]])) or [""]
        verified = True
        for item in items:
            r = recordings[fid].get(item, dict.fromkeys(AUDIO, ""))
            review = reviews[fid].get(item, dict.fromkeys(RECHECK, ""))
            expected = r["原版预期"]
            notes, media, paths = [], [], []
            if not present(item) or item not in recordings[fid]:
                notes.append("初查缺声音事件")
            if expected not in ("有声", "无新增声", "静音"):
                notes.append("原版声音待核实")
            if r["条件相同"] != "是" or r["采集校验"] != "有效":
                notes.append("条件或采集未确认")
            for key in ("内容与次数", "时序与混音", "听辨结论"):
                if r[key] != "一致":
                    notes.append(key + (r[key] or "未核"))
                if r[key] == "有差异":
                    differences.add(fid)
            if not present(r["观察与依据"]):
                notes.append("缺听辨与测量记录")
            if review["复查结论"] != "一致" or not present(review["复查记录"]):
                notes.append("声音复查未对齐")
            if review["复查结论"] == "有差异":
                differences.add(fid)
            start, end = r["起点毫秒"], r["终点毫秒"]
            for label in ("原版", "移植版"):
                name, anchor = r[label + "录音"], r[label + "触发毫秒"]
                path = (folder / name).resolve()
                if not name or not path.is_file():
                    notes.append("缺" + label + "录音")
                    media.append("—")
                    continue
                paths.append(path)
                display = link(label, path, base) + f" · {anchor} ms"
                try:
                    active, fmt = inspect(path, float(anchor), float(start), float(end))
                    display += " · " + fmt
                    if not active and expected == "有声":
                        notes.append(label + "触发后全为数字静音")
                    if active and expected == "静音":
                        notes.append(label + "触发后存在非零样本，请核实底噪或残留")
                except (ValueError, OSError, EOFError, wave.Error, OverflowError) as exc:
                    notes.append(label + "录音或时间窗无效 " + (str(exc) or "无法解析"))
                media.append(display)
            if len(paths) == 2 and paths[0].samefile(paths[1]):
                notes.append("两侧共用同一录音文件")
            verified &= not notes
            total += int(not notes)
            rows.append([fid, item or "待登记", expected, *media, f"{start} 至 {end}" if start and end else "—",
                         r["观察与依据"], review["复查记录"], "，".join(notes) or "一致"])
        if verified:
            signed.add(fid)
    lines = ["### 双版录音与独立复查", "",
             f"已核对一致 **{total} / {len(rows)}** 项。录音链接旁为触发位置，窗口相对共同事件计时。声音内容、听感和混音由执行者判定。", "",
             *table(["场景", "声音事件", "原版预期", "原版录音", "移植版录音", "区间 ms",
                     "观察与依据", "独立复查", "声音判定"], rows), ""]
    return signed, differences, lines
