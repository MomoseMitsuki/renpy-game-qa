"""Per-control plans and derived E2E sign-off. File checks do not replace reviewing evidence."""
from hashlib import sha256
from pathlib import Path
from urllib.parse import quote
import os
import re

HEAD = ["设置编号", "页面与入口", "设置项", "控件与取值", "初始值", "设置截图", "预期与依据"]
CHECKS = (
    ("操作边界", "从真实入口操作。按钮测触发、可用状态和返回，调节项测各档、两端及反向", "操作产生对应动作或取值，不多触发、不误触"),
    ("实际效果", "记录基线，执行本项动作，按设计观察即时反馈和返回后的场景", "与基线对照，玩家可观察到预期效果"),
    ("关联影响", "切换关联条件，再对照一个不应受影响的对象或流程", "联动项正确，未错误改变其他对象、进度或模式"),
    ("撤销恢复", "试取消、返回或反向操作及本作支持的重置，再回实际场景", "应撤销的生效值已恢复，其他项不被误重置"),
    ("重进重启", "重新进入页面，再退出进程并从同一隔离目录冷启，重查控件与实际效果", "按本作设定保持或复原，界面与真实行为相符"),
    ("读旧档", "先准备变更前的可信档副本，修改后通过玩家入口读回并推进", "按全局或档内作用域恢复，后续流程正常"),
)
REQUIRED = 3


def img_kind(data):
    if data.startswith(b"\x89PNG\r\n\x1a\n") and data[12:16] == b"IHDR" and b"IEND" in data[-20:]:
        return "png"
    if data.startswith(b"\xff\xd8\xff") and data.endswith(b"\xff\xd9"):
        return "jpg"
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP" and len(data) > 24:
        return "webp"
    raise ValueError("设置截图应为有效的 PNG、JPEG 或 WebP 文件")


def prepare(src, records):
    controls, shots, rows = {}, {}, []
    for row in records:
        key, page, obj, values, initial, image, basis = [row[h] for h in HEAD]
        if not re.fullmatch(r"[\w.-]+", key) or key in controls:
            raise ValueError("设置编号无效或重复 " + key)
        if not all((page, obj, values, initial, basis)):
            raise ValueError(key + " 缺页面、设置项、取值、初始值或预期依据，未知请注明")
        digest, file = "", ""
        if image:
            data = (src.parent / image).read_bytes()
            digest = sha256(data).hexdigest()
            file = "screens/" + digest[:16] + "." + img_kind(data)
            shots[file] = data
        controls[key] = dict(page=page, name=obj, values=values, initial=initial,
                             basis=basis, screenshot=file, digest=digest)
        for n, (label, action, expected) in enumerate(CHECKS, 1):
            rows.append([f"{key}/E2E-{n:02d}", obj, page, basis, label,
                         action + "。本项范围为" + values, expected, "E2E"])
    if not controls:
        raise ValueError("设置表为空，请先按页面截图盘点可调功能")
    return controls, shots, rows


def link(name, path, base):
    target = path.resolve()
    try:
        url = quote(Path(os.path.relpath(target, base.resolve())).as_posix())
    except ValueError:
        url = target.as_uri()
    return f"[{name}]({url})"


def matrix(controls, results, folder, base, table):
    lines, census, signed = [], [], 0
    photo_hashes = {x["digest"] for x in controls.values() if x["digest"]}
    photo_sizes = {(folder / x["screenshot"]).stat().st_size for x in controls.values() if x["screenshot"]}
    checked = set()
    for key, info in controls.items():
        screenshot, digest = info["screenshot"], info["digest"]
        if screenshot:
            if sha256((folder / screenshot).read_bytes()).hexdigest() != digest:
                raise ValueError(key + " 的盘点截图与原计划不符")
            shot = link("查看", folder / screenshot, base)
        else:
            shot = "缺图"
        states = []
        for n in range(1, len(CHECKS) + 1):
            code = f"{key}/E2E-{n:02d}"
            state, mode, evidence = results.get(code, ("未测", "", ""))
            if state == "不适用" and n <= REQUIRED:
                raise ValueError(code + " 为必要验证，无法操作请注明阻塞或缺失")
            if state == "通过":
                if not screenshot or mode != "E2E" or not evidence:
                    raise ValueError(code + " 需要设置盘点截图及 E2E 效果证据")
                path = folder / evidence
                if path not in checked and path.stat().st_size in photo_sizes and sha256(path.read_bytes()).hexdigest() in photo_hashes:
                    raise ValueError(code + " 不能用初始截图代替操作后的 E2E 证据")
                checked.add(path)
            states.append(state)
        complete = bool(screenshot) and all(s in ("通过", "不适用") for s in states)
        signed += int(complete)
        lines.append([key, info["page"], info["name"], shot, *states, "√" if complete else ""])
        census.append([key, info["name"], info["values"], info["initial"], info["basis"]])
    return ["## 设置逐项验收", "",
            f"已通过 **{signed} / {len(controls)}** 项设置。分母按本次盘点的控件与独立入口计算。", "",
            *table(["编号", "页面与入口", "设置项", "截图", *[x[0] for x in CHECKS], "通过"], lines),
            "", "## 设置盘点与预期", "",
            *table(["编号", "设置项", "控件与取值", "初始值", "预期与依据"], census), ""]
