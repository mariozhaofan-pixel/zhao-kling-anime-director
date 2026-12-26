#!/usr/bin/env python3
"""Read one source segment of a Mario project. Never write, pick a take by age or claim to have viewed it."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
import uuid
from pathlib import Path, PureWindowsPath

MARKER = "00_导演项目.json"
INDEX = "00_总目录索引.md"
LEDGER = "制作台账/拍摄记录.jsonl"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def document(line):
    def unique(pairs):
        result = dict(pairs)
        require(len(result) == len(pairs), "记录里有重复的 JSON 字段")
        return result

    record = json.loads(line, object_pairs_hook=unique)
    require(isinstance(record, dict), "应为一条 JSON 对象记录")
    return record


def local(root, name):
    """Only resolve project-relative records. External media needs a human check."""
    require(
        isinstance(name, str)
        and name
        and not PureWindowsPath(name).anchor
        and ":" not in name
        and ".." not in PureWindowsPath(name).parts,
        "需要项目内的相对路径，外部文件请单独核实",
    )
    path = root
    for part in PureWindowsPath(name).parts:
        path = path / part
        require(not path.is_symlink() and path.resolve() == path, "链接路径请按原件核实")
        if path.is_dir():
            require(not (path / MARKER).exists() and not (path / INDEX).exists(), "路径进入了另一部作品的工程")
    require(path != root and root in path.parents, "路径越出项目根")
    return path


def digest(path):
    require(path.is_file() and path.stat().st_size, f"文件缺失或为空：{path.name}")
    h = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def script_info(index, episode, script):
    # Match only the managed block written by studio.py project open.
    start, stop = "<!-- director-entry/1 -->", "<!-- /director-entry/1 -->"
    require(
        index.count(start) == index.count(stop) <= 1 and index.find(start) <= index.find(stop),
        "剧本登记区不完整或重复",
    )
    block = index.partition(start)[2].partition(stop)[0]
    for scope in [f"第{episode:02d}集", "全片"] if episode else ["全片"]:
        rows = [row for row in block.splitlines() if row.startswith(f"- {scope} · 当前 · ")]
        if rows:
            match = re.search(r" · SHA256 ([0-9a-f]{64})( · 接续、分段与提示词待复核)?$", rows[0])
            require(len(rows) == 1 and match, "当前剧本登记不唯一或缺指纹")
            if script:
                require(digest(script) == match[1], f"{scope}剧本已变化，请核对当前采用稿")
            return {
                "scope": scope,
                "sha256": match[1],
                "checked": bool(script),
                "reviewContinuity": bool(match[2]),
            }
    require(not script, "未找到适用的当前稿登记，请按总索引人工核实")
    return {"checked": False, "scope": None}


def takes(path, episode, segment):
    """Replay only events for the requested episode/segment, in append order."""
    prefix = (f"E{episode:02d}-" if episode else "") + f"S{segment:02d}-v"
    shots = {}
    if not path.exists():
        return shots
    with path.open(encoding="utf-8-sig") as stream:
        for number, line in enumerate(stream, 1):
            if not line.strip():
                continue
            row = document(line)
            key, kind = row.get("id"), row.get("t")
            require(isinstance(key, str) and isinstance(kind, str), f"拍摄记录第 {number} 行缺事件或编号")
            if not key.startswith(prefix):
                continue
            if kind == "send":
                version = row.get("version")
                require(
                    key not in shots
                    and type(version) is int
                    and version > 0
                    and key == prefix + str(version)
                    and row.get("episode") == episode
                    and row.get("segment") == segment,
                    f"{key} 投稿重复或集段不符",
                )
                shots[key] = {"clip": None, "verdict": None}
            else:
                require(
                    key in shots and kind in ("clip", "review", "verdict"), f"{key} 缺投稿记录或事件类型未知"
                )
                shot = shots[key]
                if kind == "clip":
                    if not shot["clip"] or shot["clip"].get("sha") != row.get("sha"):
                        shot["verdict"] = None
                    shot["clip"] = row
                elif kind == "verdict":
                    shot["verdict"] = row
    return shots


def valid_number(value):
    return type(value) in (int, float) and math.isfinite(value)


def resolve(root, project_id, segment, episode=None, script=None, shot=None, use=None):
    root = Path(root).resolve(strict=True)
    require(segment > 0 and (episode is None or episode > 0), "集段号从 1 开始")
    data = document(local(root, MARKER).read_text(encoding="utf-8-sig"))
    require(
        data.get("schema") == "slate.director/1"
        and data.get("id") == project_id
        and str(uuid.UUID(project_id)) == project_id.lower(),
        "项目 ID 或清单格式不符",
    )
    index = local(root, INDEX).read_text(encoding="utf-8-sig")
    ids = re.findall(r"(?mi)^项目 ID[ \t　]+([0-9a-f-]+)\s*$", index)
    require(not ids or ids == [project_id], "总索引与项目清单 ID 不符")
    if script is not None:
        script = Path(script)
        if not script.is_absolute():
            script = local(root, str(script))
    info = script_info(index, episode, script)
    rows = takes(local(root, LEDGER), episode, segment)
    result = {
        "id": project_id,
        "episode": episode,
        "segment": segment,
        "script": info,
        "scope": "只定位台账中的画面。须核对用户决定、原片、剪辑次序和独立声音来源。",
    }
    choices = {}
    for key, row in rows.items():
        verdict = row["verdict"] or {}
        if row["clip"] and verdict.get("by") == "用户" and verdict.get("result") in ("采用", "部分采用"):
            choices[key] = row
    if shot:
        require(shot in choices, "该版本没有当前集段可用的用户采用记录")
    if not choices:
        require(not use, "没有可核对的采用区间")
        state = "pending" if any(r["clip"] or r["verdict"] for r in rows.values()) else "plan"
        return dict(result, state=state)
    if not shot and len(choices) > 1:
        return dict(result, state="choose_shot", choices=list(choices))
    key = shot or next(iter(choices))
    clip, verdict = choices[key]["clip"], choices[key]["verdict"]
    ranges, seconds = verdict.get("use"), clip.get("seconds")
    require(valid_number(seconds) and isinstance(ranges, list) and ranges, "缺少片长或采用区间")
    end = 0
    for span in ranges:
        require(
            isinstance(span, list)
            and len(span) == 2
            and all(map(valid_number, span))
            and end <= span[0] < span[1] <= seconds,
            "采用区间越界、倒序或重叠",
        )
        end = span[1]
    if not use and len(ranges) != 1:
        return dict(result, state="choose_range", shot=key, choices=ranges)
    chosen = list(use) if use else ranges[0]
    require(chosen in ranges, "所选区间未登记为采用")
    path = local(root, clip.get("video"))
    require(digest(path) == clip.get("sha"), "原片与配对时的指纹不符")
    return dict(
        result,
        state="inspect",
        shot=key,
        video=path.relative_to(root).as_posix(),
        use=chosen,
        out_exclusive=chosen[1],
    )


def main():
    parser = argparse.ArgumentParser(
        description="只读定位上一段的候选剪点。不会读画面或更新项目。", allow_abbrev=False
    )
    parser.add_argument("root", type=Path)
    parser.add_argument("--id", required=True, dest="project_id")
    parser.add_argument("--segment", type=int, required=True, help="作为来源的段号")
    parser.add_argument("--episode", type=int)
    parser.add_argument("--script", type=Path, help="待比对的当前采用稿")
    parser.add_argument("--shot", help="明确选定的完整版本号")
    parser.add_argument("--use", type=float, nargs=2, metavar=("IN", "OUT"))
    try:
        result = resolve(**vars(parser.parse_args()))
    except (ValueError, OSError, OverflowError, RuntimeError) as exc:
        result = {"state": "error", "reason": str(exc)}
    print(json.dumps(result, ensure_ascii=sys.stdout.encoding.lower() != "utf-8", indent=2))
    return int(result["state"] == "error")


if __name__ == "__main__":
    sys.exit(main())
