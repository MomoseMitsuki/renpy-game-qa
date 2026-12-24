"""Align two recorded GUI inputs by presentation time, without dropping in-window frames."""
import argparse
import csv
import hashlib
import json
import os
import re
import sys
from bisect import bisect_right
from functools import lru_cache
from math import isfinite
from pathlib import Path

HEAD = ["序号", "相对毫秒", "原版帧", "原版毫秒", "移植版帧", "移植版毫秒", "逐帧结论", "说明"]


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest() if hasattr(hashlib, "file_digest") else slow_digest(f)


def slow_digest(f):
    value = hashlib.sha256()
    for block in iter(lambda: f.read(1024 * 1024), b""):
        value.update(block)
    return value.hexdigest()


def decode(path):
    try:
        import av
    except ImportError as exc:
        raise ValueError("读取录屏需要 PyAV。导出 PNG 还需 Pillow") from exc
    try:
        with av.open(str(path), mode="r", options={"protocol_whitelist": "file"}) as video:
            if not video.streams.video or not set(video.format.name.split(",")) & {
                "matroska", "webm", "mov", "mp4", "avi", "mpegts", "flv", "asf", "ogg"}:
                raise ValueError("请使用本地视频文件，如 MKV、MP4 或 WebM")
            first = prev = None
            for n, frame in enumerate(video.decode(video=0), 1):
                if frame.pts is None or frame.time_base is None or frame.is_corrupt:
                    raise ValueError(f"第 {n} 帧缺时间戳或损坏")
                pts = frame.pts * frame.time_base
                if first is None:
                    first = pts
                stamp = round((pts - first) * 1_000_000)
                if prev is not None and stamp <= prev:
                    raise ValueError(f"第 {n} 帧时间未递增，需排查录制或封装问题")
                prev = stamp
                yield n, stamp, frame
    except (OSError, ValueError, IndexError) as exc:
        raise ValueError(f"无法解码 {path.name}，{exc}") from exc


@lru_cache(maxsize=16)
def timeline(path):
    stamps = [pts for _, pts, _ in decode(path)]
    if len(stamps) < 3:
        raise ValueError("录屏不足以核对过程，需连续记录触发前后")
    return stamps, digest(path)


def align(paths, events, window):
    left, right = paths
    if left.samefile(right):
        raise ValueError("请分别录制原版和移植版")
    if len(events) != 2 or len(window) != 2 or not all(isfinite(v) for v in [*events, *window]):
        raise ValueError("触发时间或窗口无效")
    a, b = [[t - round(ms * 1000) for t in timeline(p)[0]] for p, ms in zip(paths, events)]
    start, end = [round(t * 1000) for t in window]
    if not (max(a[0], b[0]) <= start < 0 < end <= min(a[-1], b[-1])):
        raise ValueError("两段录屏均须覆盖所选窗口，且窗口要横跨触发点，留足前后稳定画面")
    for times in (a, b):
        if bisect_right(times, end) - bisect_right(times, start) < 2 or bisect_right(times, end) == bisect_right(times, 0):
            raise ValueError("窗口内有效帧过少，需补录或扩大窗口")
    points = sorted({start} | {t for stream in (a, b) for t in stream if start <= t <= end})
    rows = []
    for n, point in enumerate(points, 1):
        i, j = bisect_right(a, point), bisect_right(b, point)
        rows.append([str(n), f"{point/1000:.3f}", str(i), f"{a[i-1]/1000:.3f}", str(j), f"{b[j-1]/1000:.3f}"])
    return rows


def relative(path, folder):
    try:
        return Path(os.path.relpath(path, folder)).as_posix()
    except ValueError:
        return path.as_posix()


def capture(paths, events, window, scene, folder):
    if not re.fullmatch(r"[\w-]+", scene):
        raise ValueError("请输入计划内的场景编号")
    rows = align(paths, events, window)
    spec = dict(scene=scene, heads=HEAD, frames=rows)
    info = dict(scene=scene, sources=[relative(p, folder) for p in paths],
                sha256=[timeline(p)[1] for p in paths], events=events, window=window, images={})
    template = (Path(__file__).resolve().parents[1] / "assets" / "frame-viewer.html").read_text(encoding="utf-8")
    if template.count("__QA_DATA__") != 1:
        raise ValueError("缺少逐帧查看器模板")
    folder.mkdir(parents=True, exist_ok=False)
    for path, field, col in zip(paths, ("left", "right"), (2, 4)):
        (folder / field).mkdir()
        names = [f"{field}/{int(row[col]):07d}.png" for row in rows]
        spec[field] = names
        first, last = int(rows[0][col]), int(rows[-1][col])
        for n, _, frame in decode(path):
            if n < first:
                continue
            name = f"{field}/{n:07d}.png"
            target = folder / name
            frame.to_image().save(target, compress_level=2)
            info["images"][name] = digest(target)
            if n == last:
                break
        if not set(names).issubset(info["images"]):
            raise ValueError("录屏帧导出不完整")
    viewer = template.replace("__QA_DATA__", json.dumps(spec, ensure_ascii=False))
    (folder / "index.html").write_text(viewer, encoding="utf-8")
    info["viewer"] = digest(folder / "index.html")
    (folder / "info.json").write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
    with (folder / "frames.csv").open("x", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(HEAD)
        writer.writerows(row + ["", ""] for row in rows)
    return len(rows)


def verify(folder, scene):
    """Check recording identity, frame coverage and decisions, never infer visual parity."""
    info = json.loads((folder / "info.json").read_text(encoding="utf-8"))
    if info["scene"] != scene:
        raise ValueError("逐帧记录的场景编号不符")
    paths = [(folder / item).resolve() for item in info["sources"]]
    if len(paths) != 2 or [timeline(p)[1] for p in paths] != info["sha256"]:
        raise ValueError("录屏文件已改变，请重新逐帧复核")
    rows = align(paths, info["events"], info["window"])
    if digest(folder / "index.html") != info["viewer"]:
        raise ValueError("逐帧查看器已改变")
    for field, col in (("left", 2), ("right", 4)):
        for n in range(int(rows[0][col]), int(rows[-1][col]) + 1):
            name = f"{field}/{n:07d}.png"
            if digest(folder / name) != info["images"].get(name):
                raise ValueError("导出帧已改变 " + name)
    with (folder / "frames.csv").open(encoding="utf-8-sig", newline="") as f:
        records = list(csv.reader(f))
    if not records or records.pop(0) != HEAD or len(records) != len(rows):
        raise ValueError("逐帧记录遗漏或表头有误")
    pending, diffs = [], []
    for expected, record in zip(rows, records):
        if len(record) != len(HEAD) or record[:6] != expected:
            raise ValueError("逐帧记录与视频时间轴不符，检查行 " + expected[0])
        if record[6] == "有差异":
            diffs.append(expected[0])
        elif record[6] != "一致":
            pending.append(expected[0])
    verdict = "有差异" if diffs else ("待核实" if pending else "一致")
    summary = f"共 {len(rows)} 行，未核 {len(pending)} 行，差异 {len(diffs)} 行"
    if diffs:
        summary += "，首处在行 " + diffs[0]
    return paths, verdict, summary


def main():
    ap = argparse.ArgumentParser(description="按实际 PTS 对齐两版录屏，生成逐帧并排查看器和空白复核表。时间单位为毫秒。")
    ap.add_argument("--scene", required=True, help="对照场景编号")
    ap.add_argument("--original", type=Path, required=True, help="原版录屏")
    ap.add_argument("--port", type=Path, required=True, help="移植版录屏")
    ap.add_argument("--at", type=float, nargs=2, required=True, help="共同事件相对两段视频首帧的时间，依次原版、移植版")
    ap.add_argument("--window", type=float, nargs=2, required=True, help="相对事件的起止时间，含前后余量，如 -300 1400")
    ap.add_argument("--out", type=Path, required=True, help="新的逐帧目录")
    a = ap.parse_args()
    try:
        count = capture([a.original.resolve(), a.port.resolve()], a.at, a.window, a.scene, a.out.resolve())
    except (ValueError, OSError, ImportError) as exc:
        sys.exit("逐帧导出未完成 " + str(exc))
    print(f"生成 {count} 行。请打开 index.html 逐行核对，将导出的 CSV 保存为同目录的 frames.csv。")


if __name__ == "__main__":
    main()
