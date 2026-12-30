#!/usr/bin/env python3
"""Kling formal handoff. Each database is one immutable order and one segment."""

from __future__ import annotations

import argparse
import json
import os
import secrets
import sqlite3
import subprocess
import sys
import tempfile
import time
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import chain_contract as contract
from chain_routing import (
    FLAGS,
    ROOT,
    bind,
    fields,
    file_json,
    loads,
    need,
    normalized,
    resources,
    route,
    sha,
    verify,
    words,
)

ACTIONS = ("lock", "plan", "stage", "compile", "review")
CATALOG = ROOT / "scripts/chain_manifest.json"
CHECK = ROOT / "scripts/check_kling45_anime_prompt.py"
PAGE_LIFETIME = 24 * 60 * 60


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def token(value):
    return sha(encode(value))


def init(dbfile, path):
    job = route(path)
    if job.get("scope") == "light":
        return job
    manifest = file_json(CATALOG)
    job.update(run=secrets.token_hex(16), version=manifest["version"], catalog=sha(normalized(CATALOG)))
    pages = resources(job)
    # Reserve the filename before opening SQLite. Never truncate an old run.
    try:
        fd = os.open(dbfile, os.O_CREAT | os.O_EXCL | os.O_RDWR, 0o600)
    except FileExistsError:
        raise ValueError("任务已存在，请 resume 或给下一段换文件")
    os.close(fd)
    with closing(sqlite3.connect(dbfile)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE session (id INTEGER PRIMARY KEY CHECK(id=1), body TEXT, digest TEXT)")
        db.execute("CREATE TABLE pages (page INTEGER PRIMARY KEY, receipt TEXT NOT NULL)")
        data = {"job": job, "steps": [], "revision": 0}
        db.execute("INSERT INTO session VALUES (1,?,?)", (encode(data), token(data)))
        return summary(data, pages, 0)


def head(data):
    return token(data)


def summary(data, pages, covered):
    job, steps = data["job"], data["steps"]
    order = job["order"]
    n = len(steps) if covered == len(pages) else -1
    result = {
        "unit": order["unit"],
        "run": job["run"],
        "version": job["version"],
        "head": head(data),
        "focus": job["focus"],
        "mode": order["mode"],
        "docs": list(dict.fromkeys(name for name, _ in pages)),
        "pages": len(pages),
        "covered": covered,
        "completed": n,
        "story_seconds": order["duration"] - order.get("lead_in", 0),
        "next": "read" if covered < len(pages) else (ACTIONS[n] if n < 5 else "deliver"),
        "format": "passed" if n >= 4 else "pending",
        "workflow": "passed" if n == 5 else "pending",
        "source_check": "matched" if n >= 4 else "pending",
        "semantic": "director_attested" if n == 5 else "pending",
        "footage": "unverified",
    }
    if order["input"] == "dual-board":
        result.update(generation_seconds=order["duration"] + 1, delivery="original", auto_trim=False)
    if "max_chars" in order:
        result["max_chars"] = order["max_chars"]
    if n == 3:
        result["direction"] = contract.direction(job, *steps)
    if n >= 4:
        result.update(
            characters=len(steps[3]["body"]),
            warnings=steps[3]["warnings"],
            evidence=steps[3]["evidence"],
            review_against={k: steps[0][k] for k in ("choice", "criteria", "ban", "lines")},
            body_sha256=sha(steps[3]["body"]),
        )
        if order["input"] == "design":
            result["frame"] = "mj_text_checked" if "mj" in steps[3]["files"] else "design_unbound"
    return result


def receipt(job, page, label, text, issued):
    return (
        str(issued)
        + ":"
        + token([job["run"], job["catalog"], job["request"]["sha"], page, label, text, issued])
    )


def coverage(db, job, pages):
    seen = set()
    now = int(time.time())
    for i, mark in db.execute("SELECT page,receipt FROM pages"):
        stamp, _, _ = mark.partition(":")
        need(
            stamp.isdigit()
            and len(stamp) <= 12
            and 1 <= i <= len(pages)
            and mark == receipt(job, i, *pages[i - 1], int(stamp)),
            "分页凭据失效",
        )
        if 0 <= now - int(stamp) < PAGE_LIFETIME:
            seen.add(i)
    return seen


def ledger(pages, seen):
    by_file = {}
    for i, (name, _) in enumerate(pages, 1):
        by_file.setdefault(name, []).append(i)
    return {
        name: {
            "sha256": sha("".join(pages[i - 1][1] for i in indices)),
            "pages": indices,
            "seen": [i for i in indices if i in seen],
        }
        for name, indices in by_file.items()
    }


def provide(db, job, pages, seen, args):
    if args.all:
        chosen = range(1, len(pages) + 1)
    elif args.page:
        chosen = args.page
    else:
        chosen = [next((i for i in range(1, len(pages) + 1) if i not in seen), 0)]
    for i in chosen:
        need(1 <= i <= len(pages), "请指定有效页号，已齐时可 resume")
        name, text = pages[i - 1]
        missing = next((v for v in range(1, len(pages) + 1) if v != i and v not in seen), None)
        footer = f"MORE --page {missing}" if missing else "END"
        block = f"[{i}/{len(pages)}] {name} {sha(text)}\n{text}\n[{footer}]\n"
        # A failed/partial write cannot commit a receipt. The host may still
        # truncate later. This measures tool output, never human/model cognition.
        need(sys.stdout.write(block) == len(block), "未完整输出，不能登记")
        sys.stdout.flush()
        db.execute(
            "INSERT OR REPLACE INTO pages VALUES (?,?)", (i, receipt(job, i, name, text, int(time.time())))
        )
        seen.add(i)


def checker_args(job, docs):
    o = job["order"]
    mode = o["mode"]
    focus = set(job["focus"])
    args = [
        "--mode",
        mode,
        "--duration",
        str(o["duration"] + int(o["input"] == "dual-board")),
        "--input-mode",
        {"design": "first", "dual-board": "pair"}.get(o["input"], o["input"]),
    ]
    if mode == "timed":
        args.append("--directed")
    if mode == "json" or "mj" in docs:
        args.append("--strict")
    if "combat" in focus:
        args.append("--combat")
    elif "drama" in focus:
        args.extend(["--scene-type", "drama"])
    if "dense" in focus:
        args.append("--high-density")
    for name, flag in (("first", "--image"), ("last", "--last-image")):
        if name in job["assets"]:
            args.extend([flag, str(verify(job["assets"][name]))])
    for name, flag in (("battle", "--brief"), ("objects", "--object-review"), ("mj", "--mj-prompt")):
        if name in docs:
            args.extend([flag, str(verify(docs[name]))])
    if "takes" in docs:
        args.extend(
            ["--fx-study", str(verify(docs["hits"])) if "hits" in docs else "-", str(verify(docs["takes"]))]
        )
    for key, value in o.get("options", {}).items():
        flag = "--" + key.replace("_", "-")
        if key in FLAGS:
            if value:
                args.append(flag)
        elif key == "shared_pair":
            for pair in contract.pairs(value, key):
                args.extend([flag, *pair])
        else:
            for v in value if isinstance(value, list) else [value]:
                need(isinstance(v, (str, float, int)) and not str(v).startswith("--"), f"选项 {key} 无效")
                args.append(flag + "=" + str(v))
    return args


def mechanical(job, docs, text):
    """Use the original entry point, including its existing optional specialist checks."""
    from check_kling45_anime_prompt import extract_prompt_body

    mode = job["order"]["mode"]
    need(text and text == extract_prompt_body(text, mode), "请单独提供净稿，去掉围栏或设置")
    if limit := job["order"].get("max_chars"):
        need(len(text) <= limit, f"正文 {len(text)} 个字符，上限 {limit}，超出 {len(text) - limit}。请精简后重编")
    with tempfile.TemporaryDirectory(prefix="kling-check-") as tmp:
        path = Path(tmp) / "video.txt"
        path.write_bytes(text.encode("utf-8"))
        p = subprocess.run(
            [sys.executable, "-X", "utf8", "-IB", str(CHECK), str(path), *checker_args(job, docs)],
            cwd=tmp,
            capture_output=True,
            encoding="utf-8",
            timeout=90,
        )
    need(p.returncode in (0, 1) and p.stdout, "原检查器未正常执行 " + p.stderr[-600:])
    r = loads(p.stdout)
    need(
        p.returncode == 0 and r["ok"] is True and not r["errors"],
        "格式或专项检查失败 " + " ".join(r["errors"]),
    )
    need(r["lint"]["body_sha256"] == sha(text) and r["lint"]["status"] != "仅诊断", "未核对实际交付版")
    return r["warnings"]


def compiled(job, steps, args):
    locked, plan, scene = steps
    spans = contract.budget(job, locked, plan)
    dual = job["order"]["input"] == "dual-board"
    if dual:
        from dual_board import assemble

        need(args.parts, "双板使用 --parts 只交正片，工具分配两个半秒")
        body, clean = assemble(job["order"]["mode"], file_json(args.file), spans, scene["assets"])
    elif args.parts:
        body = contract.assemble(job["order"]["mode"], file_json(args.file), spans)
    else:
        body = args.file.read_text(encoding="utf-8-sig").strip()
        if job["order"]["mode"] == "timed":
            from check_kling45_anime_prompt import unnumber_headings

            body = unnumber_headings(body)
    docs = {}
    if "battle" in locked:
        docs["battle"] = locked["battle"]
    for name in ("objects", "mj"):
        if value := getattr(args, name):
            docs[name] = bind(Path.cwd(), value)
    if args.fx:
        if args.fx[0] != "-":
            docs["hits"] = bind(Path.cwd(), args.fx[0])
        docs["takes"] = bind(Path.cwd(), args.fx[1])
    need(
        ("mj" in docs) == (job["order"]["input"] == "design" and "design" not in job["assets"]),
        "配套首帧设计用 design 与 --mj，自定义首帧词用 assets.design",
    )
    warnings = mechanical(job, docs, body)
    evidence = contract.compare(job, locked, plan, scene, body)
    result = {"body": body, "warnings": warnings, "evidence": evidence, "files": docs}
    if dual:
        result["review_body"] = clean
    if "acting" in locked or "arc" in locked:
        from check_kling45_anime_prompt import combat_units

        units = list(combat_units(result.get("review_body", body), job["order"]["mode"]))
        shots = [u[1] for u in units]
        timed = any(u[2] for u in units)
        if "acting" in locked:
            n = contract.performance_unit(locked, plan)
            result["reaction"] = shots[n - 1] if timed else "\n".join(shots)
        if "arc" in locked:
            n = evidence[locked["arc"]["turn"] - 1][1]
            result["arc_view"] = [shots[n - 1], shots[-1]] if timed else ["\n".join(shots)] * 2
    return result


def advance(job, steps, args):
    if args.action == "compile":
        return compiled(job, steps, args)
    doc = file_json(args.file)
    if args.action == "lock":
        contract.lock(job, doc)
        if "battle" in doc:
            doc["battle"] = bind(args.file.absolute().parent, doc["battle"])
            from brief_review import _load

            _load(verify(doc["battle"]))
    elif args.action == "plan":
        contract.budget(job, steps[0], doc)
    elif args.action == "stage":
        contract.scene(job, steps[0], doc, steps[1])
    else:
        contract.review(doc, steps[3], steps[0])
    return doc


def checked_files(steps):
    if steps and "battle" in steps[0]:
        verify(steps[0]["battle"])
    if len(steps) >= 4:
        for ref in steps[3]["files"].values():
            verify(ref)


def transact(db, args):
    db.execute("BEGIN IMMEDIATE")
    text, digest = db.execute("SELECT body,digest FROM session WHERE id=1").fetchone()
    data = loads(text)
    need(token(data) == digest, "任务记录有改动")
    job, steps = data["job"], data["steps"]
    pages = resources(job)
    seen = coverage(db, job, pages)
    if args.action == "read":
        provide(db, job, pages, seen, args)
        return
    if args.action == "resume":
        checked_files(steps)
        info = summary(data, pages, len(seen))
        info.update(
            missing=[i for i in range(1, len(pages) + 1) if i not in seen],
            coverage=ledger(pages, seen),
            sources={
                "request": job["request"],
                "script": job["script"],
                "rules": job["rules"],
                "assets": job["assets"],
            },
            catalog=job["catalog"],
        )
        if args.context:
            info.update(order=job["order"], source=job["source"], artifacts=steps, bridge=job.get("bridge"))
        return info
    need(args.expect == head(data), "任务或阶段已变更，请 resume 核实本段")
    if args.action == "deliver":
        need(len(steps) == 5, "阶段未完成，禁止交付")
    need(len(seen) == len(pages), "必读内容缺页，请先 read")
    if args.action == "rewind":
        target = ACTIONS.index(args.to)
        need(target < len(steps), "只能退回已完成的阶段")
        del steps[target:]
        data["revision"] += 1
    elif args.action == "deliver":
        checked_files(steps)
        frozen = steps[3]
        need(
            mechanical(job, frozen["files"], frozen["body"]) == frozen["warnings"], "复检结果不同，请重新编译"
        )
        need(contract.compare(job, *steps[:3], frozen["body"]) == frozen["evidence"], "依据与成稿不一致")
        contract.review(steps[4], frozen, steps[0])
        resources(job)
        checked_files(steps)
        need(len(coverage(db, job, pages)) == len(pages), "分页凭据过期，请重读缺页")
        if args.part == "submission":
            need(job["order"]["input"] == "dual-board", "仅双板提供本地提交清单")
            from dual_board import submission

            return json.dumps(submission(job, frozen["body"]), ensure_ascii=False, indent=2)
        if args.part == "frame" and "design" in job["assets"]:
            return verify(job["assets"]["design"]).read_text(encoding="utf-8-sig").strip()
        if args.part in ("mj", "frame"):
            need("mj" in frozen["files"], "本段无配套首帧")
            return verify(frozen["files"]["mj"]).read_text(encoding="utf-8-sig").strip()
        return frozen["body"]
    else:
        need(len(steps) < 5 and ACTIONS[len(steps)] == args.action, "阶段不符，不能跳步或覆盖冻结产物")
        checked_files(steps)
        steps.append(advance(job, steps, args))
    resources(job)
    checked_files(steps)
    db.execute("UPDATE session SET body=?,digest=? WHERE id=1", (encode(data), token(data)))
    return summary(data, pages, len(seen))


def patch(args):
    """Compare exact edits to approved bytes. No promotion to full review."""
    permission = file_json(args.permit)
    fields(permission, "sha256 changes reason")
    need(words(permission["reason"]) and permission["changes"], "缺授权范围")
    original = args.base.read_bytes()
    need(sha(original) == permission["sha256"], "已验收底稿指纹不符")
    text = base = original.decode("utf-8")
    spans = []
    need(isinstance(permission["changes"], list), "授权须逐项记录")
    for pair in permission["changes"]:
        need(
            isinstance(pair, list) and len(pair) == 2 and words(pair[0]) and isinstance(pair[1], str),
            "授权须记录唯一原句及替换内容，删除用空字符串",
        )
        old, new = pair
        need(old != new and text.count(old) == 1, "授权原句不唯一或没有变化，请连同上下文指定")
        start = text.index(old)
        spans.append((start, start + len(old), new))
    bound = len(text)
    for a, b, new in sorted(spans, reverse=True):
        need(b <= bound, "授权区间重叠")
        text = text[:a] + new + text[b:]
        bound = a
    need(args.candidate.read_bytes() == text.encode("utf-8"), "有超出授权的改动或指定修改未落实")
    checked = contract.changed_sections(base, text)
    return {
        "scope": "local",
        "changes": len(spans),
        "byte_match": True,
        "checked": checked,
        "workflow": "not_run",
        "semantic": "pending",
        "footage": "unverified",
    }


def parser():
    top = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    subs = top.add_subparsers(dest="action", required=True)
    for action in ("start", "read", "resume", *ACTIONS, "deliver", "rewind", "patch"):
        p = subs.add_parser(action, allow_abbrev=False)
        if action == "patch":
            for name in ("base", "permit", "candidate"):
                p.add_argument(name, type=Path)
            continue
        p.add_argument("run", type=Path)
        if action == "start" or action in ACTIONS:
            p.add_argument("file", type=Path)
        if action in (*ACTIONS, "deliver", "rewind"):
            p.add_argument("--expect", required=True, help="本段上一步返回的 head")
        if action == "read":
            which = p.add_mutually_exclusive_group()
            which.add_argument("--page", type=int, action="append")
            which.add_argument("--all", action="store_true")
        if action == "resume":
            p.add_argument("--context", action="store_true")
        if action == "compile":
            p.add_argument("--parts", action="store_true")
            p.add_argument("--objects")
            p.add_argument("--mj")
            p.add_argument("--fx", nargs=2, metavar=("HITS", "TAKES"))
        if action == "rewind":
            p.add_argument("--to", choices=ACTIONS, required=True)
        if action == "deliver":
            p.add_argument("--out", type=Path)
            p.add_argument("--part", choices=["video", "mj", "frame", "submission"], default="video")
    return top


def main():
    args = parser().parse_args()
    if args.action == "start":
        result = init(args.run, args.file)
    elif args.action == "patch":
        result = patch(args)
    else:
        uri = args.run.resolve(strict=True).as_uri() + "?mode=rw"
        with closing(sqlite3.connect(uri, uri=True, timeout=15)) as db, db:
            result = transact(db, args)
    if args.action == "deliver":
        if args.out:
            with args.out.open("xb") as stream:
                stream.write(result.encode("utf-8"))
        else:
            print(result)
    elif result is not None:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="strict")
    try:
        sys.exit(main())
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        RuntimeError,
        IndexError,
        ImportError,
        OverflowError,
        sqlite3.Error,
        subprocess.SubprocessError,
    ) as exc:
        print("未放行：" + str(exc), file=sys.stderr)
        sys.exit(1)
