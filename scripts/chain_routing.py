"""Resolve only the resources required for this Kling assignment, before drafting."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAGE_SIZE = 2600
MODES = {
    "timed": "nine-sections",
    "story": "story-flow",
    "json": "prompt-templates-and-examples",
    "bomb": "format-composition",
    "causal": "action-and-state-continuity",
    "audio-driven": "acting-and-sound",
    "one-take": "staging-and-animation",
}
SPECIAL = {
    "arc": ("scene-direction",),
    "performance": ("acting-and-sound", "mario-rehearsal"),
    "opening": ("next-frame", "production-continuity"),
    "drama": ("acting-and-sound", "mario-rehearsal"),
    "group": ("staging-and-animation", "character-motion"),
    "action": ("action-readability", "action-and-state-continuity"),
    "combat": ("combat-workflow", "combat-camera", "combat-lint"),
    "dense": ("feature-combat", "pressure-points", "object-review"),
    "reference": ("input-and-delivery",),
    "continuation": ("action-and-state-continuity", "mario-rehearsal"),
    "project": ("mario-project",),
    "production": ("production-continuity",),
    "cover": ("song-timing", "acting-and-sound"),
    "fx": ("2d-effects-direction",),
    "sound": ("acting-and-sound",),
    "style": ("visual-style",),
    "expansion": ("long-form-expansion",),
}
SIGNALS = {
    "performance": r"表演决策|表演決策|表演设计|表演設計|排表演|对手戏|對手戲|潜台词|潛台詞|欲言又止|微表情|听者反应|聽者反應|眼神戏|眼神戲|无声表演|無聲表演",
    "drama": r'对白|對白|台词|台詞|文戏|文戲|微表情|掩饰|对话|[：:]\s*[“「『"]',
    "group": r"群戏|群戲|群像|多人|[三四五六七八九十3-9](?:人|[個个位隻只](?:角色|人物|人|都要演|都得演))|人群|群衆|群眾|群众|ensemble",
    "action": r"追逐|追赶|坠落|墜落|追击|追擊|急转|翻越|腾空|換手|换手|大动作|穿越|撲救|扑救|chase",
    "combat": r"战斗|戰鬥|打戏|打戲|交锋|交鋒|近战|近戰|格斗|格鬥|武戏|武戲|攻防|决斗|決鬥|combat",
    "dense": r"高密度(?:战斗|戰鬥|交锋|交鋒|攻防|打戏)|极限战斗|極限戰鬥|持续攻防|持續攻防",
    "reference": r"首帧|首幀|尾帧|尾幀|参考图|參考圖|首尾图|拼图|拼圖|双板|雙板|角色板|资产预制|資產預製",
    "continuation": r"上一段|前一段|接续|接戲|接戏|接續|精確續寫|精确续写|延长上一|沿用尾|延續|续拍|續拍",
    "production": r"母图|母圖|拼图|拼圖|资料板|背影|重抽|留头|留頭|关键物件|關鍵物件|换视角|換視角|接戏|接戲|串脸|串臉|穿帮|穿幫",
    "cover": r"翻唱|对口型|對口型|演唱|口型同步|唱段|lip[- ]?sync",
    "fx": r"特效|粒子|烟尘|爆炸|形变|變身|变身",
    "sound": r"声驱|声音驱动|聲音驅動|拟音|聲畫|声画",
    "style": r"跨媒介|跨画风|跨畫風|混合画风",
    "expansion": r"扩写|擴寫|扩成长|擴成長",
}
CODE = (
    "check_kling45_anime_prompt",
    "brief_review",
    "story_events",
    "combat_lint",
    "object_review",
    "fx_study",
    "fx_library",
    "check_mj_first_frame",
    "kling_chain",
    "chain_contract",
    "chain_routing",
)
FLAGS = {
    "continuous",
    "locked_frame",
    "sound_driven",
    "allow_bgm",
    "opening_hold",
    "no_ending_standoff",
    "deep_review",
}
OPTIONS = FLAGS | {
    "artist",
    "avoid_name",
    "aspect",
    "mj_style",
    "shared_pair",
    "trace",
    "trace_order",
    "body_at",
    "curve_at",
}


def need(condition, message):
    if not condition:
        raise ValueError(message)


def unique(items):
    result = dict(items)
    need(len(result) == len(items), "JSON 中有重复字段")
    return result


def invalid_constant(value):
    raise ValueError("非有限数字 " + value)


def loads(text):
    return json.loads(text, object_pairs_hook=unique, parse_constant=invalid_constant)


def file_json(path):
    return loads(Path(path).read_text(encoding="utf-8-sig"))


def words(s):
    return isinstance(s, str) and s.strip() and s.strip().lower() not in {"...", "…", "待填", "tbd", "todo"}


def strings(items, name):
    need(isinstance(items, list) and all(words(v) for v in items), f"{name} 需要文字列表")
    return items


def fields(row, required, optional=""):
    need(isinstance(row, dict), "需要 JSON 对象")
    for name in required.split():
        need(name in row, f"缺少 {name}")
    extra = set(row) - set((required + " " + optional).split())
    need(not extra, "无法识别的字段 " + "、".join(sorted(extra)))


def sha(data):
    return hashlib.sha256(data if isinstance(data, bytes) else data.encode("utf-8")).hexdigest()


def fingerprint(path):
    need(path.is_file() and path.stat().st_size, f"缺少或空文件 {path.name}")
    digest = hashlib.sha256()
    with path.open("rb") as src:
        for chunk in iter(lambda: src.read(1048576), b""):
            digest.update(chunk)
    return digest.hexdigest()


def bind(base, raw):
    need(words(raw), "缺少输入文件路径")
    path = (base / raw).absolute()
    return {"path": str(path), "sha": fingerprint(path)}


def verify(ref, label=""):
    path = Path(ref["path"])
    need(fingerprint(path) == ref["sha"], f"{label}{path.name} 内容已改变，请另开当前版本")
    return path


def scope(script, section, bounds):
    """Pin the whole screenplay, while allowing production cuts inside scenes."""
    need(script or (section is None and bounds is None), "剧本范围缺少原件")
    if not script:
        return ""
    text = verify(script).read_text(encoding="utf-8-sig")
    if bounds is not None:
        lines = text.splitlines(keepends=True)
        need(
            section is None
            and isinstance(bounds, list)
            and len(bounds) == 2
            and all(type(n) is int for n in bounds)
            and 1 <= bounds[0] <= bounds[1] <= len(lines),
            "剧本范围请用原件首尾行号，不与场次标题混用",
        )
        text = "".join(lines[bounds[0] - 1 : bounds[1]])
    if section is not None:
        marks = list(re.finditer(r"(?m)^(#{1,6})[ \t　]+[^\n]+$", text))
        names = [section] if isinstance(section, str) else section
        need(strings(names, "剧本范围"), "剧本范围为空")
        fragments = []
        stop = 0
        for name in names:
            matches = [m for m in marks if m[0].strip() == name]
            need(len(matches) == 1, "剧本范围须是唯一完整的 Markdown 标题")
            mark = matches[0]
            need(mark.start() >= stop, "剧本范围重复或倒序")
            stop = next(
                (m.start() for m in marks if m.start() > mark.start() and len(m[1]) <= len(mark[1])),
                len(text),
            )
            need(text[mark.end() : stop].strip(), "剧本范围为空")
            fragments.append(text[mark.start() : stop])
        text = "\n".join(fragments)
    need(text.strip(), "剧本为空")
    return "\n" + text


MARKDOWN_LINE = re.compile(
    r"(?m)^[ \t]*\*\*([^*：:\n]+)\*\*(?:[（(][^）)\n]*[）)])?(?:[：:][ \t]*|[ \t　]+)([^\n]+)$"
)
PLAIN_LINE = re.compile(
    r"(?m)^[ \t]*([\w·-]{1,12})(?:[（(][^）)\n]*[）)])?[：:][ \t]*"
    r'([^\s“「『"][^\n]*)$'
)


def landmarks(marker):
    items = [marker]
    if isinstance(marker, dict):
        fields(marker, "all")
        items = marker["all"]
        need(isinstance(items, list) and items, "缺少共同辨识依据")
    for item in items:
        need(words(item) or strings(item, "watch"), "watch 须用正文依据")
    return items


def route(path):
    order = file_json(path)
    need(isinstance(order, dict), "委托须是 JSON 对象")
    if order.get("kind") in ("consult", "local", "mj"):
        return {"scope": "light", "kind": order["kind"], "workflow": "not_run"}
    fields(
        order,
        "unit brief mode duration input",
        "kind focus script section script_lines rules assets required forbidden options closed_lines watch lead_in sync handoff max_chars",
    )
    need(
        order.get("kind", "full") == "full" and words(order["unit"]) and words(order["brief"]),
        "委托或段号无效",
    )
    dual = order["input"] == "dual-board"
    if dual:
        need(type(order["duration"]) is int and 2 <= order["duration"] <= 44, "双板正片 2–44 秒，另加 1 秒")
    else:
        need(type(order["duration"]) is int and 3 <= order["duration"] <= 45, "单条范围为 3–45 秒")
    mode = order["mode"]
    need(mode in MODES, "新稿先确定七种写法之一")
    need(dual or order["input"] in ("text", "first", "pair", "design"), "输入用 text、first、pair、dual-board 或 design")
    for key in ("required", "forbidden", "focus", "rules"):
        strings(order.get(key, []), key)
    need(type(order.get("closed_lines", False)) is bool, "closed_lines 要用布尔值")
    if "max_chars" in order:
        need(type(order["max_chars"]) is int and order["max_chars"] > 0, "max_chars 应为正整数")
    if "sync" in order:
        need(isinstance(order["sync"], list) and order["sync"], "请提供原声窗")
        for span in order["sync"]:
            need(
                isinstance(span, list)
                and len(span) == 2
                and all(type(n) in (float, int) for n in span)
                and 0 <= span[0] < span[1] <= order["duration"],
                "声窗须为范围内的起止秒数",
            )
    if "lead_in" in order:
        n = order["lead_in"]
        need(
            order["input"] in ("first", "pair", "design")
            and type(n) in (float, int)
            and 0 < n < order["duration"],
            "留头需有首帧，且不能占满正片",
        )
    if "watch" in order:
        watch = order["watch"]
        need(isinstance(watch, dict) and watch, "watch 请指定物件和逐镜辨识依据")
        for name, by_shot in watch.items():
            need(words(name) and isinstance(by_shot, dict) and by_shot, "缺追踪对象或分镜")
            for key, anchor in by_shot.items():
                need(re.fullmatch("[1-9][0-9]*", key) and landmarks(anchor), "watch 须用镜号和正文依据")
    options = order.get("options", {})
    need(
        isinstance(options, dict) and not set(options) - OPTIONS, "检查选项无效，不允许覆盖本轮模式或降为预检"
    )
    for key in options:
        if key in FLAGS:
            need(type(options[key]) is bool, f"{key} 需要布尔值")
    base = path.absolute().parent
    attached = order.get("assets", {})
    need(isinstance(attached, dict) and all(words(k) for k in attached), "assets 请用素材名和路径")
    assets = {name: bind(base, value) for name, value in attached.items()}
    need(
        ("first" in assets) == (order["input"] in ("first", "pair", "dual-board"))
        and ("last" in assets) == (order["input"] in ("pair", "dual-board")),
        "首尾帧原件和输入方式不符",
    )
    if dual:
        need(mode in ("timed", "story") and not any(options.get(k) for k in
             ("continuous", "locked_frame", "opening_hold")), "双板须允许切镜，使用九段或标时故事流")
        need(assets["first"]["sha"] != assets["last"]["sha"], "双板须用不同的场景道具参考板和角色板")
    if "design" in assets:
        need(
            order["input"] == "design" and words(verify(assets["design"]).read_text(encoding="utf-8-sig")),
            "自定义配套词用 design 并提供实际文字",
        )
    rules = [bind(base, f) for f in order.get("rules", [])]
    script = bind(base, order["script"]) if "script" in order else None
    source = order["brief"] + scope(script, order.get("section"), order.get("script_lines"))
    focus = set(order.get("focus", []))
    need(focus <= set(SPECIAL), "未知专项 " + str(focus - set(SPECIAL)))
    bridge = None
    if "handoff" in order:
        from next_frame import handoff

        need(words(order["handoff"]), "缺接续资料")
        bridge = handoff((base / order["handoff"]).resolve(), order, assets)
        focus.update(("continuation", "opening"))
    positive = re.sub(
        r"(?:禁止|不准|无需|不要|不加|不许|没有|沒有|無需|不許|无|無)"
        r"(?:任何|出现|出現|加入)?(?:打戏|打戲|战斗|戰鬥|攻防|特效|配乐|配樂|对白|對白|台词|台詞)",
        "",
        source,
    )
    focus.update(k for k, p in SIGNALS.items() if re.search(p, positive, re.I))
    if "performance" in focus:
        focus.add("drama")
    if options.get("deep_review") or "dense" in focus:
        focus.add("combat")
    if assets or order["input"] != "text":
        focus.add("reference")
    if "after" in assets:
        focus.add("continuation")
    if "lead_in" in order or "watch" in order or "continuation" in focus:
        focus.add("production")
    if rules:
        focus.add("project")
    if order.get("closed_lines") or MARKDOWN_LINE.search(source) or (script and PLAIN_LINE.search(source)):
        focus.add("drama")
    if order.get("sync"):
        focus.add("sound")
    names = ["chain", "review-workflow", MODES[mode]]
    if dual:
        names.append("dual-board")
        focus.add("production")
    if order["input"] == "design" and "design" not in assets:
        names.append("mj-style-lock")
    if options.get("deep_review"):
        names.append("object-review")
    for tag in sorted(focus):
        names.extend(SPECIAL[tag])
    docs = ["SKILL.md", *dict.fromkeys(f"references/{n}.md" for n in names)]
    request = bind(base, path.absolute().name)
    need(order == file_json(verify(request)), "委托在读取时已改变")
    return {
        "bridge": bridge,
        "order": order,
        "request": request,
        "script": script,
        "assets": assets,
        "rules": rules,
        "focus": sorted(focus),
        "docs": docs,
        "source": source,
    }


def normalized(path):
    return path.read_bytes().replace(b"\r\n", b"\n")


def resources(job):
    """Re-read the allowed files on every transition, including after a session restart."""
    verify(job["request"], "委托")
    if job["script"]:
        verify(job["script"])
    for ref in job["assets"].values():
        verify(ref)
    manifest = file_json(ROOT / "scripts/chain_manifest.json")
    pages = []

    def add(label, text):
        need(text.strip(), f"规则为空 {label}")
        for offset in range(0, len(text), PAGE_SIZE):
            pages.append((label, text[offset : offset + PAGE_SIZE]))

    extra = ["scripts/next_frame.py"] if job.get("bridge") else []
    if job["order"]["input"] == "dual-board":
        extra.extend(["scripts/dual_board.py", "scripts/board.py"])
    for name in job["docs"] + [f"scripts/{key}.py" for key in CODE] + extra:
        content = normalized(ROOT / name)
        need(sha(content) == manifest["files"].get(name), f"{name} 版本不一致或不完整")
        if name in job["docs"]:
            add(name, content.decode("utf-8"))
    for idx, ref in enumerate(job["rules"], 1):
        p = verify(ref)
        add(f"项目规则 {idx} {p.name}", p.read_text(encoding="utf-8-sig"))
    if bridge := job.get("bridge"):
        from next_frame import handoff

        need(bridge == handoff(Path(bridge["path"]), job["order"], job["assets"]), "接续依据已改变")
    need(
        manifest["version"] == job["version"]
        and sha(normalized(ROOT / "scripts/chain_manifest.json")) == job["catalog"],
        "规则或工具版本已变化，当前分页凭据失效",
    )
    return pages
