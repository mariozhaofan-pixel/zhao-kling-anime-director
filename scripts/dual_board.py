"""Keep the story clock, asset roles and the two delivery inputs separate."""

from decimal import Decimal
import re

from chain_routing import fields, need, verify, words

ROLES = {"scene": "场景", "prop": "道具", "reference": "参考"}
OPEN = "硬切全屏单幅正片，直到片尾只演剧情，不再出现拼图、格号或角色板。"


def description(value):
    return words(value) and not re.search(r'[\r\n【】“”「」"]|://|[\\/]|(?:^|\s)CUT\s*\d', value)


def validate_assets(job, assets):
    need(isinstance(assets, dict) and set(assets) == set(job["assets"]), "双板须说明每件素材的职责")
    first, last = assets["first"], assets["last"]
    need(isinstance(first, dict) and len(first) >= 2, "首板需要逐一说明分格职责")
    for key, pair in first.items():
        need(description(key) and isinstance(pair, list) and len(pair) == 2
             and pair[0] in ROLES and description(pair[1]), "首板每格仅作场景、道具或参考，角色归尾板")
    need(any(pair[0] == "scene" for pair in first.values()), "首板至少保留一个场景位")
    fields(last, "portrait front back")
    need(all(map(description, last.values())), "尾帧专用角色板须说明肖像、正面、背面")
    for name in set(assets) - {"first", "last"}:
        need(words(assets[name]), "缺少额外素材职责")
    for change in (job.get("bridge") or {}).get("updates", []):
        key, role = change
        need(key in first and first[key][0] == role, f"接续拼图 {key} 与核准的分格职责不符")


def intro(assets):
    panels = "，".join(f"{label} {ROLES[role]}取{use}" for label, (role, use) in assets["first"].items())
    last = assets["last"]
    return [
        f"首帧A，场景道具拼图静置半秒，静音。{panels}。",
        f"硬切到尾帧B，角色板静置半秒，静音。左侧肖像认{last['portrait']}，"
        f"中间正身认{last['front']}，右侧背身认{last['back']}。只取人物设定，不继承底色和遮面。",
    ]


def timeline(spans):
    return [[0, 0.5], [0.5, 1]] + [[float(Decimal(str(t)) + 1) for t in span] for span in spans]


def assemble(mode, parts, spans, assets):
    from chain_contract import assemble as write

    clean = write(mode, parts, spans)
    a, b = intro(assets)
    if mode == "timed":
        lead, *rest = parts["shots"]
        furnished = dict(parts, shots=[a, b, OPEN + lead, *rest])
    else:
        (title, lead), *rest = parts["events"]
        furnished = dict(parts, events=[["环境与物件", a], ["人物设定", b], [title, OPEN + lead], *rest])
    return write(mode, furnished, timeline(spans)), clean


def story_units(units, spans, assets):
    need([list(span) if span else None for _, _, span in units] == timeline(spans), "双板与正片时间不符")
    need([part for _, part, _ in units[:2]] == intro(assets) and units[2][1].startswith(OPEN),
         "双板职责或全屏开场已改变")
    # Only the director's own writing can satisfy the action, speech and opening checks.
    first, text, span = units[2]
    return [(first, text[len(OPEN):], span), *units[3:]]


def submission(job, body):
    media = []
    for key, role in (("first", "start_image"), ("last", "end_image")):
        ref = job["assets"][key]
        media.append({"role": role, "path": str(verify(ref)), "sha256": ref["sha"]})
    return dict(duration=job["order"]["duration"] + 1, prompt=body, medias=media,
                delivery="original", auto_trim=False)
