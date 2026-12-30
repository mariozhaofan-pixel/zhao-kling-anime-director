#!/usr/bin/env python3
"""One approved selection -> one frame -> ImageGen -> one bound Kling opening.

Never invokes a model, chooses a timestamp, or infers an approval. The host must
show the proposal and obtain the user's reply. Files are created exclusively.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import secrets
import subprocess
import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain_routing import (
    bind,
    fields,
    file_json,
    loads,
    need,
    sha,
    strings,
    verify,
    words,
)


def media(cmd, *arguments, binary=False):
    result = subprocess.run([cmd, "-v", "error", *map(str, arguments)], capture_output=True, timeout=180)
    need(not result.returncode and result.stdout, f"{cmd} 未完成，不能把未解码的图片作为依据")
    return result.stdout if binary else loads(result.stdout.decode("utf8"))


def probe(path):
    # One video stream only, with no thumbnails, seeks or stills exported.
    args = ["-protocol_whitelist", "file,pipe", "-select_streams", "V:0", "-of", "json"]
    info = media(
        "ffprobe",
        *args,
        "-show_entries",
        "stream=width,height,duration:stream_side_data=rotation:format=duration",
        path,
    )
    need(info.get("streams"), "缺少可读视频流")
    stream = info["streams"][0]
    w, h = stream["width"], stream["height"]
    for item in stream.get("side_data_list", []):
        if abs(item.get("rotation", 0)) % 180 == 90:
            w, h = h, w
    return [w, h], float(stream.get("duration") or info.get("format", {}).get("duration", 0))


def token(data):
    return sha(json.dumps(data, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":")))


def save(folder, kind, item):
    record = {**item, "kind": kind}
    record["ticket"] = token(record)
    with (folder / (kind + ".json")).open("x", encoding="utf8") as out:
        json.dump(record, out, indent=2, ensure_ascii=False, allow_nan=False)
    return record["ticket"]


def get(folder, kind, prior=None):
    row = file_json(folder / (kind + ".json"))
    ticket = row.pop("ticket")
    need(
        row["kind"] == kind and ticket == token(row) and row.get("previous") == prior, "方案或交接顺序已改变"
    )
    return dict(row, ticket=ticket)


def stamp(t):
    value = round(t * 1000)
    minutes, ms = divmod(value, 60000)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02}:{minutes:02}:{ms // 1000:02}.{ms % 1000:03}"


def number(t):
    return type(t) in (int, float) and math.isfinite(t)


def dims(value, n):
    return (
        isinstance(value, list)
        and len(value) == n
        and all(type(s) is int and s >= 0 for s in value)
        and min(value[-2:]) > 0
    )


def propose(folder, path):
    need(not folder.exists(), "此方案已存在。新的时码、范围或再次处理请另提方案")
    spec = file_json(path)
    fields(
        spec,
        "source_unit unit video use at observed reason carry opening keep change layout refs min_size",
        "crop replace previous source_lead",
    )
    for key in ("source_unit", "unit", "observed", "reason", "carry", "opening", "change"):
        need(words(spec[key]), f"方案缺 {key}")
    need(spec["source_unit"] != spec["unit"], "方案应注明上一段与下一段")
    need(strings(spec["keep"], "keep"), "方案缺少画风、角色或动作的保留依据")
    need(dims(spec["min_size"], 2), "方案需列目标最低宽高")
    video = bind(path.absolute().parent, spec["video"])
    size, duration = probe(verify(video))
    use, at = spec["use"], spec["at"]
    need(
        isinstance(use, list)
        and len(use) == 2
        and all(number(v) for v in [*use, at])
        and 0 <= use[0] <= at < use[1] <= duration,
        "方案时码须在已采用区间内，出点不算",
    )
    crop = spec.get("crop")
    scope = "整幅"
    if crop is not None:
        need(
            dims(crop, 4) and all(crop[i] + crop[i + 2] <= size[i] for i in range(2)), "方案局部范围越出画面"
        )
        scope = f"左上 ({crop[0]}, {crop[1]})，宽高 {crop[2]}×{crop[3]} 像素"
    refs = []
    need(isinstance(spec["refs"], dict), "方案参考资料须按用途命名")
    for name, pair in spec["refs"].items():
        need(
            words(name) and isinstance(pair, list) and len(pair) == 2 and all(words(x) for x in pair),
            "方案缺参考职责",
        )
        refs.append({"name": name, "file": bind(path.absolute().parent, pair[0]), "use": pair[1]})
    board = spec["layout"] == "board"
    dual = spec["layout"] == "dual-board"
    need(spec["layout"] in ("single", "board", "dual-board") and (not board or refs),
         "拼图方案至少有开场和一份独立参考")
    need(dual or not ({"replace", "previous", "source_lead"} & set(spec)), "仅双板接续使用独立换格")
    purpose = (
        "修复一张完整单图" if not board else f"先修复一张高清开场图，再合成一张 {1 + len(refs)} 格编号拼图"
    )
    bridge = {}
    if dual:
        from board import check_slot, raster
        from dual_board import ROLES

        need("replace" in spec and {"first", "last"} <= set(spec["refs"]), "双板接续缺首板、角色板或目标格")
        lead = spec.get("source_lead", 1)
        need(number(lead) and 0 <= lead <= at, "只取正片，避开原片的资料板")
        base = {r["name"]: r["file"] for r in refs}
        need(base["first"]["sha"] != base["last"]["sha"], "首板与角色板须分开")
        slot = spec["replace"]
        manifest = Path(str(verify(base["first"])) + ".json")
        if manifest.exists():
            layout = bind(manifest.parent, manifest.name)
            data = file_json(verify(layout))
            need(data["output"]["sha"] == base["first"]["sha"], "首板和分格记录不符")
            key = slot if isinstance(slot, str) else slot["panel"]
            need(key in data["slots"], "分格记录中不存在目标格")
            actual = data["slots"][key]
            need(actual["panel"] == key and (isinstance(slot, str) or slot == actual),
                 "换格范围与首板分格记录不一致")
            slot = spec["replace"] = actual
            bridge["layout_file"] = layout
        need(isinstance(slot, dict), "无本地分格记录，请先核实格号与实际矩形")
        check_slot(slot, raster(base["first"]).size)
        if "previous" in spec:
            need(words(spec["previous"]), "请提供上一格已验收的方案目录")
            previous = (path.absolute().parent / spec["previous"]).resolve()
            prior, result = approved_board(previous)
            need(prior["spec"]["unit"] == spec["unit"] and prior["video"]["sha"] == video["sha"],
                 "不能串用其他段或其他返片的换格方案")
            need(result["image"]["sha"] == base["first"]["sha"] and
                 board_ref(prior, "last")["sha"] == base["last"]["sha"], "上次拼图或角色板不符")
            bridge.update(parent=str(previous), parent_ticket=result["ticket"])
        purpose = (f"一次，仅制首板 {slot['panel']} 的{ROLES[slot['role']]}单图，"
                   f"本地替换矩形 {slot['box']}，保护角标 {slot.get('label', '无')}、其余格及尾帧角色板")
    msg = (
        f"{spec['source_unit']} → {spec['unit']}，{Path(spec['video']).name}，"
        f"采用 {stamp(use[0])}–{stamp(use[1])}。拟取 {stamp(at)} 的{scope}。\n"
        f"选这帧因为{spec['reason']}。实际出点为{spec['observed']}。下一拍要{spec['opening']}。\n"
        f"用 ImageGen {purpose}，保留{'、'.join(spec['keep'])}。改动范围为{spec['change']}。"
        f"成图至少 {spec['min_size'][0]}×{spec['min_size'][1]} 像素。"
    )
    for ref in refs:
        msg += f"\n{ref['name']}（{Path(ref['file']['path']).name}）只用于{ref['use']}。"
    msg += "\n是否同意本次取图和以上 ImageGen 处理？"
    folder.mkdir()
    ticket = save(
        folder, "proposal", dict(run=secrets.token_hex(16), spec=spec, video=video, refs=refs, message=msg, **bridge)
    )
    return dict(state="await_user", ticket=ticket, message=msg)


def request(folder):
    plan = get(folder, "proposal")
    verify(plan["video"])
    for ref in plan["refs"]:
        verify(ref["file"])
    if "layout_file" in plan:
        verify(plan["layout_file"])
    if "parent" in plan:
        _, result = approved_board(Path(plan["parent"]))
        need(result["ticket"] == plan["parent_ticket"], "上次已验收拼图已改变")
    return plan


def extract(plan, folder):
    # Select the displayed frame using its real presentation timestamp, including VFR.
    spec = plan["spec"]
    source = verify(plan["video"])
    data = media(
        "ffprobe",
        "-protocol_whitelist",
        "file,pipe",
        "-select_streams",
        "V:0",
        "-of",
        "json",
        "-show_frames",
        "-show_entries",
        "frame=best_effort_timestamp_time",
        source,
    )
    times = [float(frame["best_effort_timestamp_time"]) for frame in data.get("frames", [])]
    need(times and all(map(number, times)) and times == sorted(times), "无法确定实际帧时码")
    times = [round(t - times[0], 6) for t in times]
    index = max(i for i, t in enumerate(times) if t <= spec["at"])
    pts = times[index]
    if spec["layout"] == "dual-board":
        need(pts >= spec.get("source_lead", 1), "该帧始于正片之前，请重新选择")
    need(spec["use"][0] <= pts < spec["use"][1], "该帧开始于采用区间外，须重新提议")
    filters = f"select=eq(n\\,{index}),format=rgb24"
    if crop := spec.get("crop"):
        x, y, w, h = crop
        filters += f",crop={w}:{h}:{x}:{y}:exact=1"
    png = media(
        "ffmpeg",
        "-nostdin",
        "-protocol_whitelist",
        "file,pipe",
        "-i",
        source,
        "-map",
        "0:V:0",
        "-vf",
        filters,
        "-an",
        "-frames:v",
        "1",
        "-threads",
        "1",
        "-c:v",
        "png",
        "-f",
        "image2pipe",
        "pipe:1",
        binary=True,
    )
    verify(plan["video"])
    path = folder / "selected.png"
    with path.open("xb") as f:
        f.write(png)
    size, _ = probe(path)
    if crop:
        need(size == crop[2:], "实际裁取范围不符")
    return dict(image=bind(folder, "selected.png"), size=size, pts=pts, index=index)


def instruction(plan, frame, board=False):
    spec = plan["spec"]
    refs = plan["refs"]
    if spec["layout"] == "dual-board":
        # The whole boards are local templates. They are not inputs to the single-image edit.
        refs = [r for r in refs if r["name"] not in ("first", "last")]
    paths = [str(verify(frame))] + [str(verify(r["file"])) for r in refs]
    if spec["layout"] == "dual-board":
        from dual_board import ROLES

        slot = spec["replace"]
        w, h = slot["box"][2:]
        prompt = (
            f"图一为已采用正片。只输出一幅 {w}:{h} 的高清{ROLES[slot['role']]}素材，供首板 {slot['panel']} 使用。"
            f"按原画保留{'、'.join(spec['keep'])}，严格延续构图、线宽、光向、透视、色块和表面笔触。"
            f"只允许{spec['change']}。不搬入定妆板的人物，不擅自补剧情、改变物件状态或重构机位。"
            "画面铺满，禁止拼图、格号、边框、文字及水印。"
        )
    elif board:
        prompt = (
            f"按顺序将 {len(paths)} 张已核实素材排成一张动画首帧参考拼图。"
            "第1格为完整开场主图，面积最大，不裁关键接触点。其余各格各用一张原图。"
            "逐格用阿拉伯数字在角落编号，不混脸、不融合场景、不重画姿态。除编号外没有文字。"
        )
    else:
        source = (
            "局部只作细节依据，画外部分以已核实的母图和出点为准"
            if spec.get("crop")
            else "图一作为本次取景依据"
        )
        prompt = (
            f"{source}。按原动画笔触恢复干净的高清单幅开场画面，无文字、分格或水印。"
            f"剪点状态为{spec['observed']}。下一拍才要{spec['opening']}，别提前演完。"
            f"保持{'、'.join(spec['keep'])}。只允许{spec['change']}。保留原有线宽、色块层次和光源，"
            "不要改成照片、立体渲染或磨皮锐化风格。"
        )
    prompt += "".join(f"图{i}用于{r['name']}，仅负责{r['use']}。" for i, r in enumerate(refs, 2))
    prompt += f"成图目标至少为 {spec['min_size'][0]}×{spec['min_size'][1]} 像素。"
    return dict(prompt=prompt, images=paths, state="need_board" if board else "need_hd")


def take(folder, expect, reply):
    plan = request(folder)
    need(not (folder / "approval.json").exists(), "该方案已使用，不能重复取图")
    need(expect == plan["ticket"], "方案已变更，请向用户重新确认")
    # A literal user response is required. The host owns the authenticity of that response.
    need(
        reply.strip().rstrip("。.!！")
        in {"同意", "確認同意", "确认同意", "同意取圖和用 ImageGen", "同意取图和用 ImageGen"},
        "只接受用户对本次取图和 ImageGen 方案的明确同意",
    )
    agreed = save(folder, "approval", dict(previous=expect, reply=reply))
    details = extract(plan, folder)
    need(request(folder) == plan, "方案或依据已改变")
    ticket = save(folder, "selection", dict(previous=agreed, **details))
    return {**instruction(plan, details["image"]), **details, "ticket": ticket}


def opened(folder):
    plan = request(folder)
    consent = get(folder, "approval", plan["ticket"])
    s = get(folder, "selection", consent["ticket"])
    verify(s["image"])
    return plan, s


def board_ref(plan, name):
    return next(r["file"] for r in plan["refs"] if r["name"] == name)


def approved_board(folder):
    plan, selected = opened(folder)
    need(plan["spec"]["layout"] == "dual-board", "需要已验收的双板方案")
    hd = get(folder, "hd", selected["ticket"])
    verify(hd["image"])
    if "layout_file" in hd:
        verify(hd["layout_file"])
    ready = get(folder, "ready", hd["ticket"])
    need(hd["composite"] == ready["image"], "拼图不是本轮本地合成结果")
    verify(ready["image"])
    return plan, ready


def finish(folder, image, report, expect):
    plan, selected = opened(folder)
    spec = plan["spec"]
    need(not (folder / "ready.json").exists(), "已经完成，不得覆盖已核实的图")
    board = (folder / "hd.json").exists()
    dual = spec["layout"] == "dual-board"
    prior = get(folder, "hd", selected["ticket"]) if board else selected
    need(prior["ticket"] == expect and (not board or dual or spec["layout"] == "board"), "方案阶段或凭据不符")
    review = file_json(report)
    fields(review, "verdict style identity pose space", "panels")
    need(
        review["verdict"] == "pass" and all(words(review[k]) for k in ("style", "identity", "pose", "space")),
        "没有完成画风、身份、姿态、空间复核",
    )
    if board:
        count = len(strings(review.get("panels", []), "逐格"))
        need(count >= 2 if dual else count == len(plan["refs"]) + 1, "缺逐格复核")
    verify(prior["image"])
    submitted = bind(Path.cwd(), str(image))
    if board and dual:
        need(submitted == prior["composite"], "只能复核本次本地合成的拼图")
        if "layout_file" in prior:
            verify(prior["layout_file"])
    need(
        submitted["sha"]
        not in {selected["image"]["sha"], prior["image"]["sha"], *(r["file"]["sha"] for r in plan["refs"])},
        "不能拿原图冒充处理结果",
    )
    from check_kling45_anime_prompt import parse_image_header

    with image.open("rb") as f:
        size, err = parse_image_header(f.read(4194304))
    need(
        size and not err and ((board and dual) or all(a >= b for a, b in zip(size, spec["min_size"]))),
        "成图格式或尺寸未达到本次方案",
    )
    # Reject images with a plausible header but no complete decodable raster.
    media(
        "ffmpeg",
        "-nostdin",
        "-xerror",
        "-protocol_whitelist",
        "file,pipe",
        "-i",
        image.resolve(),
        "-frames:v",
        "1",
        "-threads",
        "1",
        "-f",
        "framehash",
        "pipe:1",
        binary=True,
    )
    verify(submitted)
    need(opened(folder) == (plan, selected), "依据已改变")
    details = dict(previous=expect, review=review, image=submitted, size=size)
    if dual and not board:
        from board import replace

        composite = replace(board_ref(plan, "first"), submitted, spec["replace"], folder / "first.png")
        details["composite"] = composite
        if "layout_file" in plan:
            updated = file_json(verify(plan["layout_file"]))
            updated["output"] = composite
            updated.setdefault("sources", {})[spec["replace"]["panel"]] = dict(submitted, crop=None)
            with (folder / "first.png.json").open("x", encoding="utf-8") as stream:
                json.dump(updated, stream, indent=2, ensure_ascii=False)
            details["layout_file"] = bind(folder, "first.png.json")
        ticket = save(folder, "hd", details)
        return dict(state="need_board_review", ticket=ticket, board_path=composite["path"],
                    panel=spec["replace"]["panel"], last=board_ref(plan, "last")["path"])
    if not board and spec["layout"] == "board":
        ticket = save(folder, "hd", details)
        return dict(**instruction(plan, submitted, True), ticket=ticket)
    ticket = save(folder, "ready", details)
    return dict(
        state="ready",
        ticket=ticket,
        first=submitted["path"],
        **({"last": board_ref(plan, "last")["path"]} if dual else {}),
        after=plan["video"]["path"],
        handoff=str(folder),
        unit=spec["unit"],
        visual_review="director_attested",
        footage="unverified",
    )


def handoff(folder, order, assets):
    """Re-open the exact consent, clip, crop, references, reviewed HD and final asset."""
    dual = get(folder, "proposal")["spec"]["layout"] == "dual-board"
    need(dual == (order["input"] == "dual-board"), "双板与普通首帧接续不能混用")
    updates = {}
    if dual:
        plan, ready = approved_board(folder)
        need(assets.get("last", {}).get("sha") == board_ref(plan, "last")["sha"], "接续角色板不符")
        current = plan
        while True:
            slot = current["spec"]["replace"]
            updates.setdefault(slot["panel"], slot["role"])
            if "parent" not in current:
                break
            current = get(Path(current["parent"]), "proposal")
    else:
        plan, selected = opened(folder)
    spec = plan["spec"]
    board = spec["layout"] == "board"
    if board:
        need(
            order["mode"] != "one-take" and not order.get("options", {}).get("continuous"),
            "拼图不可配严格一镜到底",
        )
        selected = get(folder, "hd", selected["ticket"])
        verify(selected["image"])
    if not dual:
        ready = get(folder, "ready", selected["ticket"])
    verify(ready["image"])
    need(spec["unit"] == order["unit"], "下一段段号不符")
    need(assets.get("after", {}).get("sha") == plan["video"]["sha"], "上段原片不符")
    need(assets.get("first", {}).get("sha") == ready["image"]["sha"], "接续首帧不符")
    return dict(
        path=str(folder),
        ticket=ready["ticket"],
        carry=spec["carry"],
        opening=spec["opening"],
        observed=spec["observed"],
        slots=len(plan["refs"]) + 1 if board else 0,
        **({"updates": [[key, value] for key, value in updates.items()]} if dual else {}),
    )


def compare(bridge, initial, shots, lead):
    start = int(bool(lead))
    need(
        len(shots) > start
        and bridge["carry"] in initial + "\n" + shots[start]
        and bridge["opening"] in shots[start],
        "接续出点或首拍没有落在正戏开场",
    )
    if slots := bridge["slots"]:
        labels = initial + shots[0]
        nums = {int(n) for n in re.findall(r"(?:第\s*)?(\d+)\s*(?:号|號)?格", labels)}
        need(set(range(1, slots + 1)) <= nums and re.search("拼[图圖]", labels), "拼图须说明每格职责")
        opening = "\n".join(shots[: start + 1])
        need(
            re.search(r"硬切|瞬切", opening)
            and re.search(r"全[屏幅畫画].{0,16}?(?:第\s*)?1\s*(?:号|號)?格", opening),
            "拼图须硬切进第1格的全屏正戏",
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    subs = parser.add_subparsers(dest="action", required=True)
    for name in ("propose", "take", "finish"):
        p = subs.add_parser(name, allow_abbrev=False)
        p.add_argument("folder", type=Path)
        if name == "propose":
            p.add_argument("spec", type=Path)
        else:
            p.add_argument("--expect", required=True)
            if name == "take":
                p.add_argument("--reply", required=True)
            else:
                p.add_argument("image", type=Path)
                p.add_argument("review", type=Path)
    args = parser.parse_args()
    folder = args.folder.resolve()
    if args.action == "propose":
        result = propose(folder, args.spec)
    elif args.action == "take":
        result = take(folder, args.expect, args.reply)
    else:
        result = finish(folder, args.image, args.review, args.expect)
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf8", errors="strict")
    try:
        main()
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        IndexError,
        OverflowError,
        RuntimeError,
        subprocess.SubprocessError,
    ) as exc:
        print("未放行：" + str(exc), file=sys.stderr)
        sys.exit(1)
