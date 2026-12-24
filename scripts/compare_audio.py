"""Inspect two PCM captures on a common event clock and build a local listening page."""
import argparse
import base64
import io
import json
import math
import sys
import wave
from array import array
from pathlib import Path


def bounds(source, event, start, end):
    if not all(math.isfinite(n) for n in (event, start, end)) or not (start < 0 < end):
        raise ValueError("请用有限毫秒数指定跨越共同事件的录音区间")
    rate, channels, width = source.getframerate(), source.getnchannels(), source.getsampwidth()
    if not rate or not channels or source.getcomptype() != "NONE" or width not in (1, 2, 3, 4):
        raise ValueError("需要未压缩的整数 PCM WAV")
    first, pivot, last = [round(value * rate / 1000) for value in (event + start, event, event + end)]
    if not (0 <= first < pivot < last <= source.getnframes()):
        raise ValueError("录音未覆盖触发前后的完整窗口")
    source.setpos(first)
    return first, pivot, last, rate, channels, width


def inspect(path, event, start, end):
    """Validate the whole window and flag digital silence after the trigger."""
    with wave.open(str(path), "rb") as src:
        first, pivot, last, rate, channels, width = bounds(src, event, start, end)
        silence = b"\x80" if width == 1 else b"\0"
        active = False
        while first < last:
            count = min(65536, last - first)
            chunk = src.readframes(count)
            if len(chunk) != count * channels * width:
                raise ValueError("WAV 数据截断")
            post = chunk[max(0, pivot - first) * channels * width:]
            active |= post.count(silence) != len(post)
            first += count
    return active, f"{rate} Hz · {channels} 声道 · {width * 8} bit"


def pcm_values(data, width):
    if width == 1:
        return array("h", (x - 128 for x in data))
    if width == 3:
        return array("i", (int.from_bytes(data[i:i+3], "little", signed=True)
                           for i in range(0, len(data), 3)))
    samples = array("h" if width == 2 else "i")
    samples.frombytes(data)
    if sys.byteorder != "little":
        samples.byteswap()
    return samples


def excerpt(path, label, event, start, end, bins):
    with wave.open(str(path), "rb") as src:
        first, _, last, rate, channels, width = bounds(src, event, start, end)
        count = last - first
        data = src.readframes(count)
        if len(data) != count * channels * width:
            raise ValueError("WAV 数据截断")
    out = io.BytesIO()
    with wave.open(out, "wb") as dst:
        dst.setparams((channels, width, rate, 0, "NONE", ""))
        dst.writeframes(data)
    levels = []
    full = 1 << (8 * width - 1)

    def db(value):
        return round(20 * math.log10(max(value / full, 1e-6)), 2)

    for i in range(bins):
        p = (i * count // bins) * width * channels
        q = ((i + 1) * count // bins) * width * channels
        x = pcm_values(data[p:q], width)
        levels.append([db(math.sqrt(sum(a * a for a in x) / len(x))), db(max(map(abs, x)))])
    return dict(label=label, rate=rate, channels=channels, peak=max(v[1] for v in levels),
                levels=levels, url="data:audio/wav;base64," + base64.b64encode(out.getvalue()).decode("ascii"))


def build(paths, events, window, title, note, output):
    if paths[0].samefile(paths[1]):
        raise ValueError("两版需独立采集")
    start, end = window
    counts = []
    for path, event in zip(paths, events):
        with wave.open(str(path), "rb") as src:
            first, _, last, *_ = bounds(src, event, start, end)
            counts.append(last - first)
    bins = min(*counts, max(1, min(2000, math.ceil((end - start) / 3))))
    tracks = [excerpt(p, label, t, start, end, bins)
              for p, label, t in zip(paths, ("原版", "移植版"), events)]
    spec = dict(title=title, note=note, start=start, end=end, tracks=tracks)
    html = (Path(__file__).resolve().parents[1] / "assets" / "audio-viewer.html").read_text(encoding="utf-8")
    if html.count("__QA_AUDIO__") != 1:
        raise ValueError("缺少录音对照模板")
    with output.open("x", encoding="utf-8") as dest:
        dest.write(html.replace("__QA_AUDIO__", json.dumps(spec, ensure_ascii=False).replace("<", "\\u003c")))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="把两版 PCM WAV 按共同触发点对齐，生成无增益调整的离线 A/B 试听页。")
    ap.add_argument("--original", type=Path, required=True)
    ap.add_argument("--port", type=Path, required=True)
    ap.add_argument("--at", nargs=2, type=float, required=True, help="事件在原版、移植版录音中的毫秒位置")
    ap.add_argument("--window", nargs=2, type=float, required=True, help="相对触发点的起止毫秒，如 -300 1800")
    ap.add_argument("--title", default="双版录音对照")
    ap.add_argument("--note", default="以共同输入为零点。交替听两侧原声，检查声音内容、次数、时序与混音。")
    ap.add_argument("--out", type=Path, required=True, help="新的 HTML 文件")
    args = ap.parse_args()
    try:
        build([args.original, args.port], args.at, args.window, args.title, args.note, args.out)
    except (ValueError, EOFError, OSError, OverflowError, wave.Error) as exc:
        sys.exit("录音对照未完成 " + (str(exc) or "请检查录音文件"))
    print(f"已生成 {args.out}。请实际试听，不自动判定一致。")
