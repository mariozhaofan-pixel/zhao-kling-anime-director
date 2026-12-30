#!/usr/bin/env python3
"""Compose approved, independently produced images locally. Never generate or upload images."""

import argparse
import json
import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from chain_routing import bind, fields, file_json, need, verify
from dual_board import ROLES, description


def pillow():
    try:
        from PIL import Image, ImageDraw, ImageFont, ImageOps
    except ImportError as exc:
        raise ValueError("本地合板需要 Pillow 10.1 以上版本。未生成拼图") from exc
    return Image, ImageDraw, ImageFont, ImageOps


def raster(ref):
    Image, _, _, ops = pillow()
    with Image.open(verify(ref)) as source:
        need(getattr(source, "n_frames", 1) == 1, "请给单幅静态图")
        image = ops.exif_transpose(source).convert("RGBA")
    verify(ref)
    return image


def rect(box, bounds):
    need(isinstance(box, list) and len(box) == 4 and all(type(i) is int for i in box), "矩形用 x,y,宽,高")
    x, y, w, h = box
    l, t, width, height = bounds
    need(l <= x and t <= y and w > 0 and h > 0 and x + w <= l + width and y + h <= t + height,
         "分格、原图裁区或保护区越界")
    return x, y, x + w, y + h


def check_slot(slot, size):
    fields(slot, "panel role box", "label")
    need(description(slot["panel"]) and slot["role"] in ROLES, "首板只换场景、道具、参考，角色请用尾板")
    rect(slot["box"], [0, 0, *size])
    if "label" in slot:
        rect(slot["label"], slot["box"])
        need(slot["label"][2] * slot["label"][3] < slot["box"][2] * slot["box"][3], "保护区覆盖整格")


def place(canvas, source, box, crop=None, protect=None):
    Image, _, _, _ = pillow()
    x, y, w, h = box
    if crop is not None:
        source = source.crop(rect(crop, [0, 0, *source.size]))
    # Allow rounding at pixel boundaries. Never centre-crop a door, face or contact point.
    need(abs(source.width * h - source.height * w) <= max(source.width, source.height, w, h),
         "单图比例与目标格不符，请按格比例制作或明确指定裁区")
    before = canvas.crop(rect(protect, box)) if protect else None
    canvas.paste(source.resize((w, h), Image.Resampling.LANCZOS), (x, y))
    if before is not None:
        canvas.paste(before, tuple(protect[:2]))


def save(canvas, path):
    need(path.suffix.lower() == ".png", "请用 PNG 无损输出")
    with path.open("xb") as stream:
        canvas.save(stream, "PNG")
    return bind(path.parent, path.name)


def replace(first, patch, slot, path):
    canvas = raster(first)
    check_slot(slot, canvas.size)
    original = canvas.crop(rect(slot["box"], [0, 0, *canvas.size]))
    place(canvas, raster(patch), slot["box"], protect=slot.get("label"))
    need(original.tobytes() != canvas.crop(rect(slot["box"], [0, 0, *canvas.size])).tobytes(),
         "目标格像素未改变，请直接复用已有拼图")
    return save(canvas, path)


def arrange(rows, panels, sources, size):
    """Fit complete source images in user-selected rows, without cropping or stretching."""
    need(isinstance(rows, list) and rows and all(isinstance(row, list) and row for row in rows),
         "rows 应列出每行的格号")
    ids = [key for row in rows for key in row]
    need(all(isinstance(key, str) for key in ids) and sorted(ids) == sorted(panels),
         "每张单图须在 rows 出现一次")
    aspect = {}
    for key, source in sources.items():
        need("box" not in panels[key], "rows 自动排版与逐格 box 只选其一")
        w, h = raster(source).size
        if "crop" in panels[key]:
            rect(panels[key]["crop"], [0, 0, w, h])
            w, h = panels[key]["crop"][2:]
        aspect[key] = w / h
    width, height = size
    gap = max(2, round(min(size) / 280))
    heights = [(width - (len(row) - 1) * gap) / sum(aspect[key] for key in row) for row in rows]
    room = height - (len(rows) - 1) * gap
    need(min(heights) > 0 and room > 0, "分格太多，画布容不下")
    scale = min(1, room / sum(heights))
    y = round((room - scale * sum(heights)) / 2)
    for row, ideal in zip(rows, heights):
        h = int(ideal * scale)
        widths = [int(h * aspect[key]) for key in row]
        x = (width - sum(widths) - (len(row) - 1) * gap) // 2
        for key, w in zip(row, widths):
            panels[key]["box"] = [x, y, w, h]
            x += w + gap
        y += h + gap


def build(spec, path):
    Image, Draw, Font, _ = pillow()
    config = file_json(spec)
    fields(config, "size panels", "font rows")
    size, panels = config["size"], config["panels"]
    need(isinstance(size, list) and len(size) == 2 and all(type(n) is int and 0 < n <= 16384 for n in size)
         and size[0] * size[1] <= 64000000, "请给有效画布宽高")
    need(isinstance(panels, dict) and len(panels) >= 2, "至少提供两个独立分格")
    manifest = path.with_suffix(".png.json")
    need(not path.exists() and not manifest.exists(), "已有成品或分格记录，请用新版文件名")
    canvas = Image.new("RGBA", tuple(size), "#101010")
    slots, sources, roles, taken = {}, {}, {}, []
    for key, panel in panels.items():
        fields(panel, "role file use", "box crop")
        sources[key] = dict(bind(spec.parent, panel["file"]), crop=panel.get("crop"))
    if "rows" in config:
        arrange(config["rows"], panels, sources, size)
    for key, panel in panels.items():
        need("box" in panel, "请提供 rows 或各格 box")
        slot = dict(panel=key, role=panel["role"], box=panel["box"])
        check_slot(slot, size)
        need(description(panel["use"]), "请写清此格负责的可见信息")
        x, y, r, b = rect(slot["box"], [0, 0, *size])
        need(all(r <= a or b <= t or x >= c or y >= d for a, t, c, d in taken), f"{key} 与已有分格重叠")
        taken.append((x, y, r, b))
        source = sources[key]
        place(canvas, raster(source), slot["box"], panel.get("crop"))
        height = max(12, round(min(size) * 0.026))
        if "font" in config:
            font = Font.truetype(str(spec.parent / config["font"]), height)
        else:
            need(key.isascii() and key.isprintable(), "非拉丁格号请指定支持它的 font 文件")
            font = Font.load_default(size=height)
        draw = Draw.Draw(canvas)
        a, t, c, d = draw.textbbox((0, 0), key, font=font)
        pad = max(3, height // 4)
        label = [x, y, c - a + 2 * pad, d - t + 2 * pad]
        rect(label, slot["box"])
        draw.rectangle((x, y, x + label[2] - 1, y + label[3] - 1), fill="#161616")
        draw.text((x + pad - a, y + pad - t), key, fill="white", font=font)
        slots[key] = dict(slot, label=label)
        roles[key] = [panel["role"], panel["use"]]
    need(any(row[0] == "scene" for row in roles.values()), "首板须有场景位")
    for ref in sources.values():
        verify(ref)
    output = save(canvas, path)
    record = dict(output=output, size=size, first=roles, slots=slots, sources=sources)
    with manifest.open("x", encoding="utf-8") as stream:
        json.dump(record, stream, indent=2, ensure_ascii=False)
    return dict(first=roles, file=output["path"], manifest=str(manifest))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("spec", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(build(args.spec.resolve(), args.out.absolute()), ensure_ascii=False, indent=2))
    except (OSError, ValueError, TypeError, OverflowError, KeyError) as error:
        sys.exit("未合板：" + str(error))
