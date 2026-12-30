"""Validate the director's choices. No writing model or external service is called."""

from __future__ import annotations

import re
from decimal import Decimal

from chain_routing import (
    MARKDOWN_LINE,
    PLAIN_LINE,
    fields,
    landmarks,
    loads,
    need,
    strings,
    words,
)


def pairs(rows, name):
    need(
        isinstance(rows, list)
        and all(isinstance(x, list) and len(x) == 2 and all(words(s) for s in x) for x in rows),
        f"{name} 需要两项一组的文字",
    )
    return rows


def number(value, label):
    need(type(value) in (int, float), f"{label} 必须是数值")
    n = Decimal(str(value))
    need(n.is_finite() and n >= 0, f"{label} 不能为负或无穷")
    return n


def alternatives(value):
    out = [value] if isinstance(value, str) else value
    need(strings(out, "落点") and out, "落点不可为空")
    return out


# Only unequivocal speaker cues are automatic. Ordinary quoted titles are not dialogue.
CUE = re.compile(r'(?<![\w·])([\w·-]{1,12})(?:[（(][^）)\n]*[）)])?[：:][ \t]*[“「『"]([^”」』"\n]+)[”」』"]')
SPEECH = re.compile(r'[“「『"]([^”」』"\n]+)[”」』"]')
NON_SPEAKERS = set(
    (
        "标题 标題 原文 台词 台詞 对白 對白 文字 字幕 招牌 片名 字样 字樣 画面 畫面 提示词 要求 禁项 例如 原句 "
        "地点 地點 时间 時間 场景 場景 人物 角色 镜头 鏡頭 声音 聲音 音效 配乐 配樂 动作 動作 备注 備註 说明 說明 "
        "集数 剧名 劇名 内景 外景 机位 機位 转场 轉場 灯光 燈光 道具 注 旁注"
    ).split()
)


def attributed(text, roles, screenplay=False):
    """Parse screenplay cues separately from shot prose and setting labels."""
    cues = []
    for m in CUE.finditer(text):
        who = m[1]
        if who not in roles:
            if who in NON_SPEAKERS:
                continue
            # E.g. “学徒的心声压得很低” still belongs to the apprentice.
            voice = re.fullmatch(r"(.+?)的(?:心声|心聲|内心独白|內心獨白|画外音|畫外音).*", who)
            if voice:
                who = voice[1]
        cues.append((m.start(), [who, m[2]]))
    for m in MARKDOWN_LINE.finditer(text):
        value = m[2].strip()
        quoted = SPEECH.fullmatch(value)
        cues.append((m.start(), [m[1].strip(), quoted[1] if quoted else value]))
    for m in PLAIN_LINE.finditer(text):
        if m[1] in roles or (screenplay and m[1] not in NON_SPEAKERS and m[2].strip()[-1] in "。！？!?…"):
            cues.append((m.start(), [m[1], m[2].strip()]))
    return [pair for _, pair in sorted(cues)]


def lock(job, doc):
    fields(doc, "roles events lines ban choice criteria", "battle acting arc")
    roles = strings(doc["roles"], "roles")
    need(len(roles) == len(set(roles)), "角色重复")
    need(words(doc["choice"]), "choice 缺导演决定")
    need(strings(doc["criteria"], "criteria"), "缺验收条件 criteria")
    ban = strings(doc["ban"], "ban")
    need(set(job["order"].get("forbidden", [])) <= set(ban), "原委托禁项有遗漏")
    lines = pairs(doc["lines"], "lines 台词")
    source = job["source"]
    # The brief may quote the very same line as the attached screenplay.
    # Repetition within either source still requires separate performances.
    brief = job["order"]["brief"]
    originals = []
    for is_script, origin in enumerate((brief, source[len(brief) + 1 :])):
        pos = 0
        original = attributed(origin, roles, screenplay=is_script)
        originals.append(original)
        for expected in original:
            need(expected in lines[pos:], f"遗漏或调换原台词 {expected[0]} {expected[1]}")
            pos = lines.index(expected, pos) + 1
    if job["order"].get("closed_lines"):
        need(lines == (originals[1] or originals[0]), "封闭台词表与原文不符，不可添词")
    if "sync" in job["order"]:
        need(len(lines) == len(job["order"]["sync"]), "原声窗和台词数量不符")
    for who, _ in lines:
        need(who in roles, f"台词说话人未登记 {who}")
    need(isinstance(doc["events"], list) and doc["events"], "缺关键事件 events")
    for event in doc["events"]:
        need(
            isinstance(event, list) and len(event) == 2 and words(event[0]) and event[0] in source,
            "事件须引用原委托或当前剧本的连续原文",
        )
        alternatives(event[1])
    required_actions(job, doc)
    if "arc" in job["focus"] or "arc" in doc:
        arc = doc.get("arc")
        need(isinstance(arc, dict), "缺少 arc 的铺垫、转折和落幅")
        fields(arc, "setup turn payoff free")
        need(type(arc["turn"]) is int and 1 <= arc["turn"] <= len(doc["events"]),
             "转折须指向本段已锁定的事件")
        alternatives(arc["setup"])
        alternatives(arc["payoff"])
        need(words(arc["free"]), "说明哪部分可以自由处理，全部指定时写明")
    if "performance" in job["focus"] or "acting" in doc:
        acting(doc)
    if "dense" in job["focus"] or job["order"].get("options", {}).get("deep_review"):
        need(words(doc.get("battle")), "战斗深查须在起稿时冻结 battle 依据")


def acting(doc):
    """One pivotal reaction, indexed to material already frozen for the scene."""
    a = doc.get("acting")
    need(isinstance(a, dict), "缺表演决策 acting")
    fields(a, "role intent cue response view", "follow")
    need(
        a["role"] in doc["roles"] and words(a["intent"]) and words(a["view"]), "表演人物、意图或可见落点未定"
    )
    n = a["response"]
    need(type(n) is int and 1 <= n <= len(doc["events"]), "表演反应需要已有事件")
    if "follow" in a:
        need(type(a["follow"]) is int and n < a["follow"] <= len(doc["events"]), "表演回接必须晚于反应")
    cue = a["cue"]
    need(isinstance(cue, dict), "表演触发需要原词或事件")
    if set(cue) == {"event"}:
        need(type(cue["event"]) is int and 1 <= cue["event"] < n, "表演触发必须先于反应")
    else:
        need(
            set(cue) == {"line", "word"}
            and type(cue["line"]) is int
            and 1 <= cue["line"] <= len(doc["lines"])
            and words(cue["word"])
            and cue["word"] in doc["lines"][cue["line"] - 1][1],
            "表演触发字不在原台词中",
        )


def performance_unit(doc, plan):
    a = doc["acting"]
    beats = plan["beats"]
    turn = next(i for i, b in enumerate(beats) if a["response"] in b["events"])
    cue = a["cue"]
    if "line" in cue:
        onset = next(i for i, b in enumerate(beats) if cue["line"] in b["lines"])
        need(onset <= turn, "表演反应早于触发台词")
    return beats[turn]["unit"]


def direction(job, doc, plan, scene):
    """Put decisions back in the writer's hands just before the first draft."""
    slate = {key: doc[key] for key in ("choice", "criteria", "events", "lines", "ban")}
    slate.update(beats=plan["beats"], scene=scene)
    if "arc" in doc:
        arc = doc["arc"]
        beat = next(b for b in plan["beats"] if arc["turn"] in b["events"])
        slate["arc"] = dict(arc, turn_unit=beat["unit"], change=doc["events"][arc["turn"] - 1][1])
    if "acting" in doc:
        slate["acting"] = dict(doc["acting"], unit=performance_unit(doc, plan))
    if job.get("bridge"):
        slate["bridge"] = job["bridge"]
    return slate


def required_actions(job, doc):
    # Only user-specified literal locks have this stronger constraint. The rest
    # can use different, shot-specific phrasing chosen by the director.
    cursor = 0
    bound = set()
    for term in job["order"].get("required", []):
        indices = [
            i
            for i, (src, proof) in enumerate(doc["events"])
            if term in src and all(term in item for item in alternatives(proof))
        ]
        need(indices, f"未锁定关键动作 {term} 及其成稿落点")
        need(indices[-1] >= cursor, f"关键动作 {term} 顺序不符")
        cursor = next(i for i in indices if i >= cursor) + 1
        bound.add(cursor)
    return bound


def budget(job, contract, doc):
    fields(doc, "beats")
    beats = doc["beats"]
    need(isinstance(beats, list) and beats, "缺时间预算 beats")
    physical = required_actions(job, contract)
    units, events, lines = [], [], []
    start = Decimal(0)
    for i, b in enumerate(beats, 1):
        fields(b, "unit end events lines serial speech pause tail", "overlap")
        unit = b["unit"]
        need(type(unit) is int and 1 <= unit <= len(units) + 1 and unit >= len(units), "分镜编号应从 1 连续")
        end = number(b["end"], "end")
        need(end > start, "时间终点必须向后")
        for key in ("lines", "events"):
            need(isinstance(b[key], list) and all(type(n) is int for n in b[key]), f"{key} 需用序号")
        need(isinstance(b["serial"], list) and isinstance(b["speech"], list), "串行动作及对白预算须列出秒数")
        need(len(b["speech"]) == len(b["lines"]), "对白条数与预算不符")
        actions = [number(v, "serial") for v in b["serial"]]
        dialogue = [number(v, "speech") for v in b["speech"]]
        if sync := job["order"].get("sync"):
            for n, duration in zip(b["lines"], dialogue):
                need(1 <= n <= len(sync), "声窗序号越界")
                first, last = (number(v, "声窗") for v in sync[n - 1])
                need(
                    start <= first < last <= end and last - first == duration,
                    f"原声窗 {n} 的起止或时长与该拍不符",
                )
        need(all(n > 0 for n in actions + dialogue), "动作与对白不能占零秒")
        pause, tail = number(b["pause"], "pause"), number(b["tail"], "tail")
        if b["events"] and not actions:
            # The result may be an intentionally held image, e.g. a person left
            # alone after the train has departed. A required action still costs time.
            need(
                len(b["events"]) == 1 and b["events"][0] not in physical and pause + tail == end - start,
                "动作须有预算，纯静止落幅才可整拍停留",
            )
        overlap = number(b.get("overlap", 0), "overlap")
        need(overlap <= min(sum(actions), sum(dialogue)), "overlap 超过可同时发生的时长")
        total = sum(actions) + sum(dialogue) - overlap + pause + tail
        need(0 < total <= end - start, f"第 {i} 拍预算为空或超过时段")
        if unit > len(units):
            units.append([float(start), float(end)])
        else:
            units[-1][1] = float(end)
        events.extend(b["events"])
        lines.extend(b["lines"])
        start = end
    need(start == job["order"]["duration"], "时间未覆盖目标时长")
    if lead := job["order"].get("lead_in"):
        need(
            units[0][1] == lead and all(not (b["events"] or b["lines"]) for b in beats if b["unit"] == 1),
            "留头须独占第一时段，不能借用正戏或原台词",
        )
    for name, by_shot in job["order"].get("watch", {}).items():
        need(all(int(i) <= len(units) for i in by_shot), f"{name} 未安排追踪镜次")
    need(events == list(range(1, len(contract["events"]) + 1)), "事件缺漏、重复或顺序不符")
    need(lines == list(range(1, len(contract["lines"]) + 1)), "对白缺漏、重复或顺序不符")
    if "acting" in contract:
        performance_unit(contract, doc)
    return units


def impact(sound, count=None):
    need(isinstance(sound, dict), "高密度交锋须为一处关键接触决定受力与声音")
    fields(sound, "unit hit result hear", "source silence through")
    first = sound["unit"]
    last = sound.get("through", first)
    need(
        type(first) is int and type(last) is int and 1 <= first <= last and (count is None or last <= count),
        "接触镜号超出本段预算",
    )
    need(all(words(sound[k]) for k in ("hit", "result", "hear")), "接触点、受力结果和听觉决定不可空")
    if "silence" in sound:
        need("source" not in sound and words(sound["silence"]), "有意省略接触声请说明原因")
    else:
        s = sound.get("source")
        need(
            words(s) and (s in sound["hit"] or s in sound["result"]) and s in sound["hear"],
            "接触或结果与听到的声音需要一个共用的具体声源",
        )


def match_impact(sound, shots, track, timed):
    impact(sound, len(shots))
    first = sound["unit"] - 1 if timed else 0
    last = sound.get("through", sound["unit"]) - 1 if timed else 0
    hit = locate(visible(shots[first]), sound["hit"])
    need(hit, "关键接触不在指定镜次")
    offset = hit[0] + len(hit[1]) if first == last else 0
    need(locate(visible(shots[last]), sound["result"], offset), "接触后未找到指定受力结果")
    places = [track, *shots[first : last + 1]]
    need(any(sound["hear"] in visible(area) for area in places), "接触声音决定未出现在声音段或相应镜次")


def scene(job, contract, doc, plan=None):
    fields(doc, "space camera roles props assets light sound")
    if "dense" in job["focus"] or isinstance(doc["sound"], dict):
        impact(doc["sound"], plan["beats"][-1]["unit"] if plan else None)
    else:
        alternatives(doc["sound"])
    for name in ("space", "camera", "light"):
        need(doc[name], f"缺 {name} 落点")
        alternatives(doc[name])
    for name in ("roles", "props"):
        states = doc[name]
        need(isinstance(states, dict), f"{name} 须按对象记录首尾状态")
        for who, pair in states.items():
            need(words(who) and isinstance(pair, list) and len(pair) == 2, f"{name} {who} 缺起止状态")
            for anchor in pair:
                alternatives(anchor)
    need(set(doc["roles"]) == set(contract["roles"]), "roles 与冻结角色不符")
    for name in job["order"].get("watch", {}):
        need(name in doc["roles"] or name in doc["props"], f"{name} 缺起止状态")
    assets = doc["assets"]
    if job["order"]["input"] == "dual-board":
        from dual_board import validate_assets

        validate_assets(job, assets)
        return
    need(
        isinstance(assets, dict) and set(assets) == set(job["assets"]) and all(map(words, assets.values())),
        "assets 每件素材都要说明职责",
    )


def clock(t):
    return f"{int(t):02d}" + (str(t)[str(t).index(".") :] if not float(t).is_integer() else "")


def assemble(mode, parts, spans):
    """Write only the chosen envelope. Director-authored prose is never paraphrased."""
    if mode == "timed":
        from check_kling45_anime_prompt import NINE_HEADERS

        fields(parts, "sections shots")
        sections, shots = strings(parts["sections"], "sections"), strings(parts["shots"], "shots")
        need(
            len(sections) == 8 and len(shots) == len(spans), "九段需要 01–06、08、09 和计划中的每个 CUT 正文"
        )
        axis = "\n\n".join(
            f"CUT {i:02d}｜{clock(a)}–{clock(b)}s\n{text}"
            for i, ((a, b), text) in enumerate(zip(spans, shots), 1)
        )
        return "\n".join(
            f"【{title}】\n{body}" for title, body in zip(NINE_HEADERS, sections[:6] + [axis] + sections[6:])
        )
    need(mode == "story", "只有九段与标时故事流需要 --parts，其余可直接交原文")
    fields(parts, "events", "lead")
    events = pairs(parts["events"], "events")
    need(len(events) == len(spans), "故事流事件数量与时间预算不符")
    lead = parts.get("lead", "")
    need(isinstance(lead, str), "lead 请用文字")
    return (
        (lead.strip() + "\n" if lead.strip() else "")
        + "【剧情】\n"
        + "\n\n".join(
            f"00:{clock(a)}—00:{clock(b)}｜{title}\n{text}" for (a, b), (title, text) in zip(spans, events)
        )
    )


def locate(area, anchor, offset=0):
    from brief_review import _first

    while hit := _first(alternatives(anchor), area, offset):
        if not re.search(r"(?:没|没能|无|無|未|未有|並無|並沒|沒有|勿|别|別|禁止出现)\s*$", area[: hit[0]]):
            return hit
        offset = hit[0] + 1
    return None


def visible(text):
    # A character saying "I put it down" is not visual evidence of an action.
    return SPEECH.sub(lambda m: " " * len(m[0]), text)


def _spoken(text, speaker, phrase, begin=0):
    pattern = re.compile(
        re.escape(speaker) + r'(?:[（(][^）)\n]*[）)])?(?:[^\n。！？：:，,；;“”「」『』"]{0,18})'
        r'[：:,， ]*[“「『"]' + re.escape(phrase) + r'[”」』"]'
    )
    return pattern.search(text, begin)


def voice_text(item):
    """Support named JSON dialogue without changing the actual JSON payload."""
    if isinstance(item, dict):
        if words(item.get("speaker")) and words(item.get("line")):
            return f"{item['speaker']}：“{item['line']}”"
        return "\n".join(voice_text(v) for v in item.values())
    if isinstance(item, list):
        return "\n".join(map(voice_text, item))
    return item if isinstance(item, str) else ""


def check_lines(contract, plan, shots, track, timed):
    offsets = {}
    for beat in plan["beats"]:
        unit = beat["unit"] - 1 if timed else 0
        for i in beat["lines"]:
            speaker, line = contract["lines"][i - 1]
            # A shared audio track is an alternative only for lines not
            # performed in-shot. It cannot repair a line in the wrong CUT.
            key = unit if any(_spoken(s, speaker, line) for s in shots) else -1
            text = shots[unit] if key == unit else track
            hit = _spoken(text, speaker, line, offsets.get(key, 0))
            need(hit, f"原台词缺失、改字、错人、错镜或顺序改变 {speaker} {line}")
            offsets[key] = hit.end()


def check_arc(arc, shots, first, turn, offset, length):
    """Check the two ends around the actual matched action, even in a single shot."""
    opening, closing = visible(shots[first]), visible(shots[-1])
    if first == turn:
        opening = opening[:offset]
    if turn == len(shots) - 1:
        closing = closing[offset + length:]
    need(locate(opening, arc["setup"]), "铺垫须在正片开场、转折动作之前出现")
    need(locate(closing, arc["payoff"]), "落幅须在转折之后的正片末镜中出现")


def compare(job, contract, plan, staging, body):
    """Compare frozen choices in actual shot bodies, not in a title or negative list."""
    import check_kling45_anime_prompt as kling
    from brief_review import _values

    mode = job["order"]["mode"]
    units = list(kling.combat_units(body, mode))
    need(units, "未找到实际动作正文")
    spans = budget(job, contract, plan)
    timed = any(span is not None for _, _, span in units)
    if job["order"].get("lead_in") or job["order"].get("watch"):
        need(timed, "有留头或逐镜追踪时需要有标时的镜头或事件")
    if job["order"]["input"] == "dual-board":
        from dual_board import story_units

        units = story_units(units, spans, staging["assets"])
    elif timed:
        need([list(span) if span else None for _, _, span in units] == spans, "镜头或事件时间与预算不符")
    areas = kling.nine_sections(body) if mode == "timed" else {}
    raw = loads(body) if mode == "json" else None
    actions = [part for _, part, _ in units]
    all_action = "\n".join(actions)
    if not timed:
        actions = [all_action] * len(spans)
    if mode == "timed":
        if job["order"]["input"] == "dual-board":
            areas["07"] = all_action
        main = "\n".join(areas.get(f"{i:02d}", "") for i in range(1, 9))
        sound = areas["08"]
        space = areas["03"] + "\n" + all_action
        light = areas["01"] + "\n" + areas["04"] + "\n" + all_action
        camera = space
        initial = areas["02"] + "\n" + areas["03"]
    elif mode == "json":
        sound = voice_text(raw.get("audio"))
        main = _values({k: v for k, v in raw.items() if k != "constraints"})
        space = light = main
        camera = _values(raw["shots"])
        initial = _values([raw.get("characters"), raw.get("world"), raw.get("meta")])
    elif mode == "story":
        front, _, _, _ = kling.story_parts(body, [])
        if job["order"]["input"] == "dual-board":
            front["07"] = all_action
        main = "\n".join(v for k, v in front.items() if k not in ("09", "prohibitions", "intent")) or all_action
        sound = front.get("08", "")
        space = light = camera = main
        initial = front.get("02", "") + "\n" + front.get("03", "")
    else:
        space = light = camera = main = body
        sound = body
        initial = ""
    for term in contract["ban"]:
        need(not locate(main, term), f"出现禁项 {term}")
    if bridge := job.get("bridge"):
        from next_frame import compare as match_opening

        match_opening(bridge, visible(initial), [visible(s) for s in actions], job["order"].get("lead_in"))
    if act := contract.get("acting"):
        reaction = visible(actions[performance_unit(contract, plan) - 1])
        need(locate(reaction, act["view"]), "表演关键反应在指定镜头中不可见")
    scene(job, contract, staging, plan)
    positions, evidence = {}, []
    for beat in plan["beats"]:
        n = beat["unit"] - 1
        group = n if timed else 0
        area = visible(actions[n])
        for event in beat["events"]:
            anchor = contract["events"][event - 1][1]
            hit = locate(area, anchor, positions.get(group, 0))
            need(hit, f"事件 {event} 缺失、否定、错镜或倒序 {anchor}")
            if event == contract.get("arc", {}).get("turn"):
                first = int(bool(job["order"].get("lead_in")))
                check_arc(contract["arc"], actions if timed else actions[:1], first, group, hit[0], len(hit[1]))
            positions[group] = hit[0] + len(hit[1])
            evidence.append([event, n + 1, hit[1]])
    voices = [voice_text(shot) for shot in raw["shots"]] if raw else actions
    check_lines(contract, plan, voices, sound if sound != body else "", timed)
    if job["order"].get("closed_lines"):
        actual = attributed("\n".join(voices[: len(units)] if timed else voices[:1]), contract["roles"])
        track = attributed(sound, contract["roles"]) if sound != body else []
        need(
            (actual or track) == contract["lines"] and not (actual and track),
            "出现未授权、重复或错位的台词",
        )
    for name, by_shot in job["order"].get("watch", {}).items():
        for unit, marker in by_shot.items():
            for item in landmarks(marker):
                need(
                    locate(visible(actions[int(unit) - 1]), item), f"第 {unit} 镜丢失 {name} 辨识依据 {item}"
                )
    if isinstance(staging["sound"], dict):
        match_impact(staging["sound"], actions, sound if sound != body else "", timed)
    else:
        need(locate(sound + "\n" + all_action, staging["sound"]), "缺少 sound 已冻结的落点")
    for name, area in {
        "space": space,
        "camera": camera,
        "light": light,
    }.items():
        need(locate(area, staging[name]), f"缺少 {name} 已冻结的落点")
    for name in ("roles", "props"):
        for who, (first, last) in staging[name].items():
            need(who in main, f"缺少 {name} 对象 {who}")
            sequence = visible(initial + "\n" + all_action)
            hit = locate(sequence, first)
            need(hit and locate(sequence, last, hit[0]), f"缺少 {who} 已冻结的起止状态")
    return evidence


def review(report, compiled, contract):
    fields(report, "verdict viewer continuity criteria warnings", "acting")
    need(report["verdict"] == "pass", "导演复读仍有问题，需要修订")
    need(
        isinstance(report["criteria"], list) and len(report["criteria"]) == len(contract["criteria"]),
        "验收条件须逐条复读",
    )
    need(report["viewer"] != report["continuity"], "观众与接戏两次复读不能照抄")
    from check_kling45_anime_prompt import SECTION_IDS, SECTION_LINE

    body = compiled.get("review_body", compiled["body"])
    for heading in SECTION_LINE.finditer(body):
        if SECTION_IDS.get(heading[1]) == "09":
            body = body[:heading.start()]
            break
    if arc := contract.get("arc"):
        quote, _ = pairs([report["viewer"]], "观众复读")[0]
        turn = compiled["evidence"][arc["turn"] - 1][2]
        cause, ending = compiled["arc_view"]
        need((quote in cause and turn in visible(quote)) or
             (quote in ending and locate(visible(quote), arc["payoff"])),
             "观众复读要引用正片转折或落幅，不能只引用前置说明")
    if act := contract.get("acting"):
        row = report.get("acting")
        need(isinstance(row, list) and len(row) == 2 and all(map(words, row)), "缺表演复读引文或判断")
        hit = compiled["evidence"][act["response"] - 1]
        need(hit[2] in row[0] and row[0] in compiled["reaction"], "表演复读必须取自该镜的实际反应")
    else:
        need("acting" not in report, "表演决定应在起稿前锁定")
    extra = [report["acting"]] if "acting" in report else []
    for quote, reason in pairs(
        [report["viewer"], report["continuity"], *report["criteria"], *extra], "语义复读"
    ):
        need(quote in body, f"复读引文不在交付画面或声音中 {quote}")
        need(
            reason.strip().casefold() not in {"pass", "ok", "通过", "已读", quote.strip().casefold()},
            "复读应给出具体判断",
        )
    warnings = strings(report["warnings"], "warnings")
    need(len(warnings) == len(compiled["warnings"]), "检查器的提醒需要逐条复核")


def changed_sections(base, revised):
    """Protect the adopted structure. Do not re-grade untouched legacy prose."""
    import check_kling45_anime_prompt as kling

    before, after = [s.lstrip("\ufeff").replace("\r\n", "\n") for s in (base, revised)]
    if before.lstrip().startswith("{"):
        a, b = loads(before), loads(after)
        need(isinstance(a, dict) and isinstance(b, dict) and a.keys() == b.keys(), "JSON 结构变化")
        changed = [k for k in a if a[k] != b[k]]
        if "shots" not in changed:
            return changed
        mode = "json"
    else:

        def headings(s):
            return [m[1] for m in kling.SECTION_LINE.finditer(s)]

        need(headings(before) == headings(after), "授权局改不能改变栏目结构")
        a, b = kling.nine_sections(before), kling.nine_sections(after)
        changed = [k for k in a if a[k] != b[k]] if a else ["正文"]
        need(all(b[k] for k in changed if k in b), "改动后栏目为空")
        if a and "07" not in changed:
            return changed
        if a:

            def labels(section):
                return [
                    m[1] for line in section.splitlines() if (m := kling.CUT_HEADING.fullmatch(line.strip()))
                ]

            need(labels(a["07"]) == labels(b["07"]), "局改不能改变 CUT 结构")
        mode = "story" if "【剧情】" in before and not a else "timed"
    old, new = [list(kling.combat_units(s, mode)) for s in (before, after)]
    if any(row[2] is not None for row in old):
        need(len(old) == len(new) and all(r[2] and r[1] for r in new), "时间段或镜头结构缺失")
        spans = [r[2] for r in new]
        for i, (a, b) in enumerate(zip(old, new)):
            if a[2] == b[2]:
                continue
            start, end = b[2]
            need(
                start < end
                and start == (spans[i - 1][1] if i else old[0][2][0])
                and end == (spans[i + 1][0] if i + 1 < len(spans) else old[-1][2][1]),
                "局改后的时间边界与相邻镜或原片长不合",
            )
    return changed
