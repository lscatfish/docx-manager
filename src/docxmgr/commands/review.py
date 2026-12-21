"""docxmgr review：审阅稿导出与来稿回收（阶段 5）。

本模块目前只实现 ``review export``（基线登记）。其余子命令（``import`` / ``list`` / ``apply``）
在后续叶子实现；现在注册了名字但明确拒绝，不假装成功。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

from ..commands import note
from ..diagnostics import Collector, emit
from ..exitcodes import CONFIG, DIAGNOSTICS, OK, USAGE
from ..project import load_project
from ..render.blocks import bookmark_name

SOURCE_SUFFIXES = {".md", ".toml"}


def register(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser("review", help="审阅稿导出与来稿回收")
    sp = p.add_subparsers(dest="review_sub")
    e = sp.add_parser("export", help="登记基线：绑定源稿、模板版本、产物与锚点")
    e.set_defaults(handler=run, needs_project=True, review_sub="export")
    i = sp.add_parser("import", help="归档来稿原件、关联基线、输出人工核对表（不改正文）")
    i.add_argument("docx", type=Path, help="来稿 .docx（带修订 / 批注）")
    i.add_argument(
        "--author-alias",
        action="append",
        default=[],
        metavar="真名=代号",
        help="作者代号映射（可重复）；没给的作者按出现顺序编 作者1、作者2…",
    )
    i.set_defaults(handler=run, needs_project=True, review_sub="import")
    cp = sp.add_parser("compare", help="三方比较 A/B/C → 候选补丁与核对表（默认 dry-run，不落盘）")
    cp.add_argument("incoming_id", help="review import 返回的来稿 ID（in-…）")
    cp.add_argument(
        "--strict", action="store_true", help="有 error 级诊断就退出 1（默认核对表是产出，退出 0）"
    )
    cp.add_argument("--out", type=Path, help="把比较结果写成 JSON（不给则只打印核对表）")
    cp.set_defaults(handler=run, needs_project=True, review_sub="compare")
    ap = sp.add_parser(
        "apply", help="应用候选补丁：默认 dry-run；--approve <编号>（可重复）才落盘，只改批准条目"
    )
    ap.add_argument("incoming_id", help="review import 返回的来稿 ID（in-…）")
    ap.add_argument(
        "--approve",
        type=int,
        action="append",
        default=[],
        metavar="N",
        help="批准 compare 核对表里第 N 条（只有候选能被批准）",
    )
    ap.set_defaults(handler=run, needs_project=True, review_sub="apply")
    lp = sp.add_parser(
        "list", help="索引：基线（旧底稿）/ 来稿（原件）/ 应用记录（过程稿）——只列不删"
    )
    lp.set_defaults(handler=run, needs_project=True, review_sub="list")
    rp = sp.add_parser("rollback", help="用某次应用记录的备份还原源文件（回滚前也会备份当前状态）")
    rp.add_argument("applied_id", help="review list 里应用记录的 ID（review/applied/ 下的目录名）")
    rp.set_defaults(handler=run, needs_project=True, review_sub="rollback")
    p.set_defaults(handler=run, needs_project=True, review_sub=None)


# --------------------------------------------------------------------------
# 基线登记
# --------------------------------------------------------------------------


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _source_files(root: Path) -> list[Path]:
    """参与构建的源文件：项目内所有 .md / .toml，排除 build/ 与 review/。"""
    out = []
    for p in sorted(root.rglob("*")):
        if not p.is_file() or p.suffix.lower() not in SOURCE_SUFFIXES:
            continue
        rel = p.relative_to(root)
        if rel.parts and rel.parts[0] in ("build", "review", ".git"):
            continue
        out.append(p)
    return out


def _git_state(root: Path) -> tuple[str | None, bool | None]:
    """(commit, dirty)：项目目录在 git 仓库里时给 commit 与是否有未提交改动；否则 (None, None)。"""
    try:
        r = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=10,
        )
        if r.returncode != 0:
            return None, None
        commit = r.stdout.strip() or None
        r2 = subprocess.run(
            ["git", "-C", str(root), "status", "--porcelain", "--", "."],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=10,
        )
        return commit, bool(r2.stdout.strip())
    except (OSError, subprocess.TimeoutExpired):
        return None, None


def build_baseline(
    project, docx: Path, *, pages: int | None, anchors: dict[str, dict], paragraphs: list[dict]
) -> dict:
    """基线登记的内容（不写盘）。baseline_id 内容寻址：源文件哈希 + 模板哈希 + 产物哈希。"""
    root: Path = project.root
    files = [
        {"path": p.relative_to(root).as_posix(), "sha256": _sha(p)} for p in _source_files(root)
    ]
    commit, dirty = _git_state(root)
    tpl = project.manifest.template_path
    tpl_rel = tpl.relative_to(root).as_posix() if tpl.is_relative_to(root) else str(tpl)
    template = {
        "path": tpl_rel,
        "sha256": project.manifest.template_sha256 or (_sha(tpl) if tpl.is_file() else None),
    }
    docx_sha = _sha(docx)
    h = hashlib.sha256()
    for f in files:
        h.update(f["path"].encode() + b"\0" + f["sha256"].encode() + b"\n")
    h.update((template["sha256"] or "").encode() + b"\n")
    h.update(docx_sha.encode() + b"\n")
    baseline_id = "bl-" + h.hexdigest()[:12]
    return {
        "schema_version": 1,
        "baseline_id": baseline_id,
        "exported_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "project_id": project.manifest.project_id,
        "source": {"commit": commit, "dirty": dirty, "files": files},
        "template": template,
        "docx": {"sha256": docx_sha, "pages": pages, "bytes": docx.stat().st_size},
        "anchors": {k: anchors[k] for k in sorted(anchors)},
        "paragraphs": paragraphs,  # 三方比较的 A
    }


def _export(ns: argparse.Namespace, c: Collector, project) -> int:
    root: Path = project.root
    docx = root / "build" / f"{project.manifest.project_id}.docx"
    if not docx.is_file():
        print(
            "错误：没有可登记的审阅稿（先 docxmgr build，再 review export——审阅稿必须对应真实产物）",
            file=sys.stderr,
        )
        return CONFIG
    # 锚点来自同一次构建：重新渲染到临时目录拿 anchors 不合适（产物可能与 build/ 里的不一致），
    # 所以从 docx 本身读书签名——书签就在产物里，这正是来稿回收将要用的事实源。
    anchors, paragraphs = _read_docx_anchors_and_paragraphs(docx, project)
    record = build_baseline(
        project,
        docx,
        pages=_pages_from_build_record(root, project),
        anchors=anchors,
        paragraphs=paragraphs,
    )
    out_dir = root / "review" / record["baseline_id"]
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / "baseline.json"
    out.write_text(
        json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    emit(c, fmt=ns.format, command="review", extra={"baseline": record})
    if ns.format == "text":
        n_src = len(record["source"]["files"])
        src_desc = (
            f"commit {record['source']['commit'][:12]}"
            + ("（有未提交改动）" if record["source"]["dirty"] else "")
            if record["source"]["commit"]
            else "不在 git 仓库里（按每个文件的 sha256 登记）"
        )
        print(f"基线 {record['baseline_id']}  → {out}")
        print(f"  源稿 {n_src} 个文件，{src_desc}")
        print(f"  模板 {record['template']['path']}  sha256 {record['template']['sha256'][:12]}…")
        print(
            f"  审阅稿 sha256 {record['docx']['sha256'][:12]}…"
            + (f"，{record['docx']['pages']} 页" if record["docx"]["pages"] else "")
        )
        print(f"  锚点 {len(record['anchors'])} 个（稳定 ID → 书签名）")
    return OK


def _import(ns: argparse.Namespace, c: Collector, project) -> int:
    """归档来稿原件、关联基线、输出人工核对表。**不碰正文**（任务书：不直接写正文）。"""
    from ..review.reader import read_draft

    root: Path = project.root
    src: Path = ns.docx
    if not src.is_file():
        print(f"错误：来稿不存在：{src}", file=sys.stderr)
        return CONFIG
    aliases: dict[str, str] = {}
    for a in ns.author_alias:
        if "=" not in a:
            print(f"错误：--author-alias 要写成 真名=代号：{a!r}", file=sys.stderr)
            return USAGE
        k, v = a.split("=", 1)
        aliases[k] = v
    # 基线：所有已登记的，按锚点书签命中数挑最匹配的
    baselines = []
    for f in sorted((root / "review").glob("bl-*/baseline.json")):
        try:
            baselines.append(json.loads(f.read_text(encoding="utf-8")))
        except ValueError:
            continue
    all_sections: set[str] = set()
    for b in baselines:
        all_sections |= {
            v["bookmark"] for v in b["anchors"].values() if v["bookmark"].startswith("_Ref_sec_")
        }
    draft = read_draft(src, aliases=aliases or None, section_bookmarks=all_sections)
    in_doc = _bookmarks_in(src)
    best, best_hits = None, 0
    for b in baselines:
        hits = sum(1 for v in b["anchors"].values() if v["bookmark"] in in_doc)
        if hits > best_hits:
            best, best_hits = b, hits
    # 锚点名 → 稳定 ID（用最匹配的基线；对不上就没有）
    id_of = {v["bookmark"]: k for k, v in best["anchors"].items()} if best else {}
    anchored = best is not None and best_hits > 0
    # 归档：按内容寻址，不覆写
    sha = _sha(src)
    inbox = root / "review" / "inbox" / f"in-{sha[:12]}"
    original = inbox / "original.docx"
    rec_path = inbox / "incoming.json"
    if not original.exists():
        inbox.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, original)
    summary: dict[str, int] = {}
    for p in draft.changed:
        summary[p.kind] = summary.get(p.kind, 0) + 1
    changes = [
        {
            "anchor_id": id_of.get(p.anchor),
            "bookmark": p.anchor,
            "kind": p.kind,
            "in_table": p.in_table,
            "context": p.context,
            "deleted": p.deleted,
            "inserted": p.inserted,
            "needs_human": any(o.kind == "unparseable" for o in p.ops),
            "reasons": [o.detail for o in p.ops if o.kind == "unparseable"],
            "comments": list(p.comments),
        }
        for p in draft.changed
    ]
    comments = [
        {
            "id": cm.cid,
            "author": cm.author,
            "text": cm.text,
            "anchors": [id_of.get(a, a) for a in cm.anchors],
        }
        for cm in draft.comments
    ]
    record = {
        "schema_version": 1,
        "incoming_id": f"in-{sha[:12]}",
        "sha256": sha,
        "bytes": src.stat().st_size,
        "original_name": src.name,
        "imported_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "baseline_id": best["baseline_id"] if anchored else None,
        "status": "anchored" if anchored else "unresolved",
        "anchor_hits": best_hits,
        "summary": dict(sorted(summary.items())),
        "changes": changes,
        "comments": comments,
        "warnings": draft.warnings,
    }
    rec_path.write_text(
        json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    emit(c, fmt=ns.format, command="review", extra={"incoming": record})
    if ns.format == "text":
        _print_incoming(record, draft, ns)
    return OK


def _compare_cmd(ns: argparse.Namespace, c: Collector, project) -> int:
    """review compare <incoming-id>：三方比较，输出候选补丁与核对表；不落盘。"""
    from ..review.reader import read_draft
    from ..review.threeway import compare

    root: Path = project.root
    inbox = root / "review" / "inbox" / ns.incoming_id
    rec_path = inbox / "incoming.json"
    if not rec_path.is_file():
        ids = (
            sorted(p.name for p in (root / "review" / "inbox").glob("in-*"))
            if (root / "review" / "inbox").is_dir()
            else []
        )
        print(
            f"错误：没有这份来稿归档：{ns.incoming_id}"
            + (f"（已有：{', '.join(ids)}）" if ids else "（先 review import）"),
            file=sys.stderr,
        )
        return CONFIG
    rec = json.loads(rec_path.read_text(encoding="utf-8"))
    baseline = None
    if rec.get("baseline_id"):
        bl_path = root / "review" / rec["baseline_id"] / "baseline.json"
        if bl_path.is_file():
            baseline = json.loads(bl_path.read_text(encoding="utf-8"))
    draft = read_draft(inbox / "original.docx", section_bookmarks=_all_section_bookmarks(root))
    result = compare(
        project,
        baseline,
        draft,
        baseline_id=rec.get("baseline_id"),
        anchored=rec.get("status") == "anchored" and baseline is not None,
    )
    result["incoming_id"] = ns.incoming_id
    _with_baseline_status(root, baseline, result)
    if ns.out:
        ns.out.write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
        )
    _diagnose_compare(c, result)
    emit(c, fmt=ns.format, command="review", extra={"compare": result})
    if ns.format == "text":
        _print_compare(result, ns)
    return DIAGNOSTICS if ns.strict and c.has_error else OK


def _apply_cmd(ns: argparse.Namespace, c: Collector, project) -> int:
    """review apply <incoming-id> [--approve N…]：默认 dry-run；显式批准才落盘。"""
    from ..review.apply import ApplyRefused, apply_items
    from ..review.reader import read_draft
    from ..review.threeway import compare

    root: Path = project.root
    inbox = root / "review" / "inbox" / ns.incoming_id
    rec_path = inbox / "incoming.json"
    if not rec_path.is_file():
        print(f"错误：没有这份来稿归档：{ns.incoming_id}（先 review import）", file=sys.stderr)
        return CONFIG
    rec = json.loads(rec_path.read_text(encoding="utf-8"))
    baseline = None
    if (
        rec.get("baseline_id")
        and (root / "review" / rec["baseline_id"] / "baseline.json").is_file()
    ):
        baseline = json.loads(
            (root / "review" / rec["baseline_id"] / "baseline.json").read_text(encoding="utf-8")
        )
    draft = read_draft(inbox / "original.docx", section_bookmarks=_all_section_bookmarks(root))
    cmp_ = compare(
        project,
        baseline,
        draft,
        baseline_id=rec.get("baseline_id"),
        anchored=rec.get("status") == "anchored" and baseline is not None,
    )
    cmp_["incoming_id"] = ns.incoming_id
    _with_baseline_status(root, baseline, cmp_)
    if not ns.approve:
        # dry-run：把核对表带编号再打一遍
        emit(
            c,
            fmt=ns.format,
            command="review",
            extra={"apply": {"mode": "dry-run", "compare": cmp_}},
        )
        _diagnose_compare(c, cmp_)
        if ns.format == "text":
            print(
                "review apply：dry-run（没有 --approve，不改任何文件）。全部条目如下，编号用于 --approve N"
                "（只有「候选」能批准）："
            )
            for i, it in enumerate(cmp_["items"], 1):
                v = it["verdict"]
                head = f"  [{i}] {it.get('anchor_id') or '?'}  {KIND_ZH_CMP.get(v, v)}"
                if v != "candidate":
                    # 非候选也列出并占住编号：不然编号有洞，人以为漏了；并说明为什么不能批准
                    why = it.get("advice") or ""
                    print(f"{head}  ✗ 不可批准" + (f"——{why}" if why else ""))
                    continue
                pt = it["patch"]
                where = f"{pt['file']}:{pt.get('line')}" + (
                    "（节首插入）" if pt.get("after_heading") else ""
                )
                print(f"{head}  {it.get('kind')}  {where}")
                if pt.get("from") is not None:
                    print(f"       - {pt['from'][:70]}")
                    print(f"       + {pt['to'][:70]}")
                else:
                    print(f"       + {pt['insert'][:70]}")
        return OK
    try:
        record = apply_items(project, cmp_, ns.approve)
    except ApplyRefused as exc:
        print(f"错误：不能应用——{exc}。一个文件都没改。", file=sys.stderr)
        return DIAGNOSTICS
    emit(c, fmt=ns.format, command="review", extra={"apply": {"mode": "applied", "record": record}})
    if ns.format == "text":
        if record["rolled_back"]:
            print("未应用：应用后 lint / build 有 error，源文件已从备份还原。", file=sys.stderr)
            print(f"  lint：{record['lint']}；build：{record['build']}", file=sys.stderr)
            return DIAGNOSTICS
        print(
            f"已应用 {len(record['applied'])} 条（批准 {', '.join(map(str, record['approved']))}）：改动 {', '.join(record['changed_files']) or '无'}"
        )
        print("  备份与记录：review/applied/（diff 已留）")
        print(f"  lint：{record['lint']['errors']} error；build：退出 {record['build']['exit']}")
        if not ns.quiet:
            for ln in record["diff"].splitlines():
                if ln.startswith(("+", "-")) and not ln.startswith(("+++", "---")):
                    print("  " + ln[:120])
    return OK


def _list_cmd(ns: argparse.Namespace, c: Collector, project) -> int:
    """索引三类记录：基线 / 来稿 / 应用。只读，不删任何东西。"""
    root: Path = project.root
    rev = root / "review"
    baselines = []
    for d in sorted(rev.glob("bl-*")):
        f = d / "baseline.json"
        if not f.is_file():
            continue
        try:
            b = json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            continue
        baselines.append(
            {
                "baseline_id": b.get("baseline_id"),
                "exported_at": b.get("exported_at"),
                "status": "current" if _source_matches(root, b) else "stale",
                "source_commit": (b.get("source") or {}).get("commit"),
                "docx_sha256": (b.get("docx") or {}).get("sha256"),
                "pages": (b.get("docx") or {}).get("pages"),
                "incoming": 0,
            }
        )
    incoming = []
    for d in sorted(rev.glob("inbox/in-*")):
        f = d / "incoming.json"
        if not f.is_file():
            continue
        try:
            r = json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            continue
        incoming.append(
            {
                "incoming_id": r.get("incoming_id"),
                "imported_at": r.get("imported_at"),
                "original_name": r.get("original_name"),
                "status": r.get("status"),
                "baseline_id": r.get("baseline_id"),
                "summary": r.get("summary"),
            }
        )
    for b in baselines:
        b["incoming"] = sum(1 for i in incoming if i["baseline_id"] == b["baseline_id"])
    applied = []
    for d in sorted((rev / "applied").glob("*")) if (rev / "applied").is_dir() else []:
        f = d / "applied.json"
        if not f.is_file():
            continue
        try:
            r = json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            continue
        rolls = [
            p.name
            for p in d.parent.iterdir()
            if (p / "rollback.json").is_file()
            and json.loads((p / "rollback.json").read_text(encoding="utf-8")).get("rolled_back")
            == d.name
        ]
        applied.append(
            {
                "applied_id": d.name,
                "applied_at": r.get("applied_at"),
                "incoming_id": r.get("incoming_id"),
                "approved": r.get("approved"),
                "applied": r.get("applied"),
                "rolled_back": r.get("rolled_back", False),
                "rolled_back_by": rolls,
                "changed_files": r.get("changed_files"),
            }
        )
    listing = {"baselines": baselines, "incoming": incoming, "applied": applied}
    emit(c, fmt=ns.format, command="review", extra={"review_list": listing})
    if ns.format == "text":
        print(f"基线（旧底稿）{len(baselines)} 个：")
        for b in baselines:
            commit = f"  commit {b['source_commit'][:12]}" if b["source_commit"] else ""
            print(
                f"  {b['baseline_id']}  {b['exported_at']}{commit}  {b['status']}  来稿 {b['incoming']} 份"
            )
        print(f"来稿（原件）{len(incoming)} 份：")
        for i in incoming:
            print(
                f"  {i['incoming_id']}  {i['imported_at']}  {i['status']}  ← {i['original_name']}  {_summary_zh(i['summary'])}"
            )
        print(f"应用记录（过程稿）{len(applied)} 条：")
        for a in applied:
            tag = "  已回滚" if a["rolled_back"] else ("  已被回滚" if a["rolled_back_by"] else "")
            print(
                f"  {a['applied_id']}  {a['applied_at']}  批准 {', '.join(map(str, a['approved']))}  改动 {', '.join(a['changed_files'] or []) or '无'}{tag}"
            )
        if not baselines and not incoming and not applied:
            print("  （还没有任何记录：review export 登记基线，review import 归档来稿）")
    return OK


def _source_matches(root: Path, baseline: dict) -> bool:
    """基线登记的源稿（每 .md/.toml 的 sha256）是否仍是当前的。

    不能用产物 docx 的 sha：document.xml 里嵌了日期，同一份源稿两次 build 的 sha 都不同（实测）。
    """
    import hashlib

    files = (baseline.get("source") or {}).get("files") or []
    if not files:
        return False
    for meta in files:
        f = root / meta["path"]
        if not f.is_file() or hashlib.sha256(f.read_bytes()).hexdigest() != meta["sha256"]:
            return False
    return True


def _summary_zh(summary: dict | None) -> str:
    return "，".join(f"{KIND_ZH.get(k, k)} {v}" for k, v in (summary or {}).items()) or "无改动"


def _rollback_cmd(ns: argparse.Namespace, c: Collector, project) -> int:
    """用应用记录里的备份还原源文件。回滚前先把当前状态备份（回滚本身也可回滚）。不删记录。"""
    root: Path = project.root
    run_dir = root / "review" / "applied" / ns.applied_id
    rec_path = run_dir / "applied.json"
    if not rec_path.is_file():
        print(f"错误：没有这份应用记录：{ns.applied_id}（review list 可看已有的）", file=sys.stderr)
        return CONFIG
    rec = json.loads(rec_path.read_text(encoding="utf-8"))
    backup = run_dir / "backup"
    files = (
        sorted(p.relative_to(backup).as_posix() for p in backup.rglob("*") if p.is_file())
        if backup.is_dir()
        else []
    )
    if rec.get("rolled_back") or not files:
        note(
            ns,
            f"{ns.applied_id} 没有可还原的内容（{'当时已回滚' if rec.get('rolled_back') else '没有备份'}），什么都没做。",
        )
        return OK
    changed = []
    for rel in files:
        if (root / rel).read_bytes() != (backup / rel).read_bytes():
            changed.append(rel)
    if not changed:
        note(ns, f"{ns.applied_id}：源文件已经与应用前一致，什么都没做。")
        return OK
    from datetime import UTC, datetime

    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    rb_dir = root / "review" / "applied" / f"{stamp}-rollback-{ns.applied_id}"
    for rel in changed:  # 先备份当前状态
        dst = rb_dir / "backup" / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(root / rel, dst)
    for rel in changed:  # 再还原
        shutil.copyfile(backup / rel, root / rel)
        # 还原后重跑 build：产物要和源稿一致（否则 build/ 里留着应用后的 docx，基线状态也不对）。
        # 用 apply.py 里同一个 _build（子进程调 CLI；共用一份，不各写一份）。
        from ..review.apply import _build

        build_rc = _build(root)["exit"]
    (rb_dir / "rollback.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "rolled_back": ns.applied_id,
                "rolled_back_at": datetime.now(UTC).isoformat(timespec="seconds"),
                "restored": changed,
                "backup_of_current": str(rb_dir.relative_to(root) / "backup"),
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
        newline="\n",
    )
    emit(
        c,
        fmt=ns.format,
        command="review",
        extra={"rollback": {"rolled_back": ns.applied_id, "restored": changed}},
    )
    print(
        f"已回滚 {ns.applied_id}：还原 {', '.join(changed)}；已重跑 build（退出 {build_rc}）；当前状态备份在 {(rb_dir / 'backup').relative_to(root).as_posix()}"
    )
    return OK


def _diagnose_compare(c: Collector, result: dict) -> None:
    """把比较结果的裁决发成诊断（REVIEW/* 规则，级别按规则默认）。

    位置尽量指到 Markdown 源文件：有 patch 的用 patch 的文件/行号；冲突用 C 的位置；
    其余（待处理 / 待人工 / 批注）没有 Markdown 位置，就不带位置。
    默认不影响退出码（核对表就是产出）；--strict 时 error 级才退出 1。
    """
    from ..diagnostics import Diagnostic, Location, Severity
    from ..rules import REGISTRY

    def sev(rid: str) -> Severity:
        return Severity(REGISTRY[rid].default)

    def send(
        rid: str,
        msg: str,
        *,
        expected: str | None = None,
        suggestion: str | None = None,
        loc: Location | None = None,
        context: str | None = None,
    ) -> None:
        c.add(
            Diagnostic(
                rule_id=rid,
                severity=sev(rid),
                message=msg,
                expected=expected,
                suggestion=suggestion,
                location=loc,
                context=context,
            )
        )

    incoming = result.get("incoming_id") or "?"
    if result.get("status") == "unresolved":
        send(
            "REVIEW/ANCHOR-MISSING",
            f"来稿 {incoming} 对不上任何基线锚点：待处理，不猜段落",
            expected="来稿里的 _Ref_ 书签与基线登记的锚点至少命中一个",
            suggestion="确认来稿是从哪份审阅稿改的（review list），或重新导出基线",
        )
        return
    if result.get("baseline_status") == "stale":
        send(
            "REVIEW/VERSION-UNKNOWN",
            f"来稿 {incoming} 对的是旧版本：基线 {result.get('baseline_id')} 登记之后源稿已经改过",
            expected="来稿所对基线的源稿 sha256 与当前源稿一致",
            suggestion="逐条裁决仍然有效；没被采纳的改动请对照当前源稿确认没有被别的方式改过",
        )
    for it in result.get("items", []):
        v = it["verdict"]
        where = it.get("anchor_id") or "（无锚点）"
        patch = it.get("patch") or {}
        # 位置：候选用 patch 的文件 / 行号；冲突用 C（当前 Markdown）的文件 / 行号
        file = patch.get("file") or it.get("file")
        line = patch.get("line") or it.get("line")
        loc = Location(file=file, line=line) if file and line else None
        if v == "conflict":
            if it.get("kind") == "insert":
                # 新增段的冲突没有 A（基线里没这段）；核对表的 advice 已经说清了
                send(
                    "REVIEW/CONFLICT",
                    f"{where}：来稿新增了一段，但它前面的那段两边都动了",
                    expected=it.get("advice", ""),
                    context=(it.get("B") or "")[:80],
                    loc=loc,
                )
            else:
                send(
                    "REVIEW/CONFLICT",
                    f"{where}：来稿与当前稿改了同一段且文本不一致",
                    expected=f"A（基线）：{it.get('A', '')[:60]}",
                    suggestion=f"B（来稿）：{it.get('B', '')[:60]}；C（当前）：{it.get('C', '')[:60]}——人工合并",
                    loc=loc,
                )
        elif v == "pending":
            send(
                "REVIEW/ANCHOR-MISSING",
                f"{where}：这段来稿改动没有可靠锚点，待处理",
                context=(it.get("context") or "")[:80],
            )
        elif v == "needs_human":
            send(
                "REVIEW/UNPARSED-REVISION",
                f"{where}：无法可靠解析的修订，待人工",
                expected="；".join(it.get("detail") or []) or "能解析为替换 / 插入 / 删除",
            )
        elif v == "format_only":
            send(
                "REVIEW/FORMAT-ONLY-REVISION",
                f"{where}：纯格式修订（可见，不采纳）",
                context=(it.get("context") or "")[:80],
            )
        elif v == "comment":
            send(
                "REVIEW/COMMENT-NOT-APPLIED",
                f"{where}：批注未采纳（意见不是命令，由人决定）",
                context=(it.get("comment") or "")[:80],
            )


def _with_baseline_status(root: Path, baseline: dict | None, result: dict) -> None:
    """把基线状态（current / stale，比源稿 sha）放进比较结果；unresolved 时为 None。"""
    result["baseline_status"] = (
        ("current" if _source_matches(root, baseline) else "stale") if baseline else None
    )


def _all_section_bookmarks(root: Path) -> set[str]:
    out: set[str] = set()
    for f in (root / "review").glob("bl-*/baseline.json"):
        try:
            b = json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            continue
        out |= {
            v["bookmark"]
            for v in b.get("anchors", {}).values()
            if v["bookmark"].startswith("_Ref_sec_")
        }
    return out


def _print_compare(result: dict, ns) -> None:
    s = result["summary"]
    if result["status"] == "unresolved":
        print(f"来稿 {result.get('incoming_id')}  待处理：{result['note']}")
        return
    print(
        f"来稿 {result.get('incoming_id')}  对基线 {result['baseline_id']}  三方比较（A 基线 / B 来稿 / C 当前 Markdown）"
    )
    if result.get("baseline_status") == "stale":
        print(
            "  ⚠ 这份来稿对的是旧版本：基线登记之后源稿已经改过（review list 里该基线为 stale）。"
            "下面逐条的裁决仍然有效，但没被采纳的改动请对照当前源稿确认没有被别的方式改过。"
        )
    print("  " + "，".join(f"{KIND_ZH_CMP.get(k, k)} {v}" for k, v in s.items()))
    for it in result["items"]:
        v = it["verdict"]
        head = f"  · [{KIND_ZH_CMP.get(v, v)}] {it.get('anchor_id') or '（无锚点）'}"
        if v == "candidate":
            print(f"{head}  {it['kind']}  → 候选补丁 {it['patch']['file']}:{it['patch']['line']}")
            print(f"      A=C：「{it['A'][:70]}」")
            print(f"      B  ：「{it['B'][:70]}」")
        elif v == "conflict":
            print(f"{head}  {it['kind']}  {it['advice']}")
            print(f"      A：「{it['A'][:70]}」")
            print(f"      B：「{it['B'][:70]}」")
            print(f"      C：「{it['C'][:70]}」")
        elif v == "comment":
            print(f"{head}  批注（{it['author']}）：{it['comment']}")
            print(f"      针对现行文本：「{it['context'][:70]}」")
        else:
            print(f"{head}  {it.get('kind', '')}  {it['advice']}")
    print(f"  {result['note']}")


KIND_ZH_CMP = {
    "candidate": "候选",
    "conflict": "冲突",
    "pending": "待处理",
    "format_only": "纯格式（不采纳）",
    "comment": "批注",
    "needs_human": "待人工",
}


def _bookmarks_in(docx: Path) -> set[str]:
    import re
    import zipfile

    with zipfile.ZipFile(docx) as z:
        xml = z.read("word/document.xml").decode("utf-8")
    return set(re.findall(r'<w:bookmarkStart [^>]*w:name="(_Ref_[^"]+)"', xml))


KIND_ZH = {
    "replace": "替换",
    "insert": "插入",
    "delete": "删除",
    "para_merge": "段落合并",
    "format": "纯格式修订（不采纳）",
    "comment_only": "仅批注",
    "unparseable": "待人工",
}


def _print_incoming(record: dict, draft, ns) -> None:
    print(f"来稿 {record['incoming_id']}  ← {record['original_name']}（{record['bytes']:,} B）")
    if record["status"] == "anchored":
        print(f"  对上基线 {record['baseline_id']}（{record['anchor_hits']} 个锚点）")
    else:
        print(
            "  待处理：没有对上任何基线的锚点（来稿不是从本项目导出的审阅稿改的，或书签被改过）——不猜段落"
        )
    print("  " + "，".join(f"{KIND_ZH.get(k, k)} {v}" for k, v in record["summary"].items()))
    print("  —— 人工核对表（工具不改正文）——")
    for ch in record["changes"]:
        where = f"{ch['anchor_id']}" if ch["anchor_id"] else f"（无锚点 {ch['bookmark'] or '?'}）"
        tbl = " [表格内]" if ch["in_table"] else ""
        head = f"  · {where}{tbl}  {KIND_ZH.get(ch['kind'], ch['kind'])}"
        if ch["kind"] in ("replace", "delete") and ch["deleted"]:
            head += f"  删：「{ch['deleted'][:60]}」"
        if ch["kind"] in ("replace", "insert") and ch["inserted"]:
            head += f"  加：「{ch['inserted'][:60]}」"
        if ch["kind"] == "comment_only":
            head += f"  现行：「{ch['context'][:60]}」"
        print(head)
        for r in ch["reasons"]:
            print(f"      ⚠ 待人工：{r}")
    for cm in record["comments"]:
        where = "、".join(a for a in cm["anchors"] if a) or "（无锚点）"
        print(f"  ✎ 批注 {cm['id']}（{cm['author']}）@ {where}：{cm['text']}")
    for w in record["warnings"]:
        print(f"  ⚠ {w}")
    if not ns.quiet:
        print(f"  归档：{record['incoming_id']}/original.docx（原件逐字节保留）")


def _read_docx_anchors_and_paragraphs(docx: Path, project) -> tuple[dict[str, dict], list[dict]]:
    """从产物 docx 读：① 稳定 ID → {bookmark, source, label}；② 段落表 A。

    段落表是三方比较的 A（基线审阅稿的每一段）：[{anchor(书签名), index, text}]，text 为纯文本
    （含表格里的段落）。来稿 B 的段落靠书签定位到节、靠文本与 A 比对；C（当前 Markdown）的段落
    也靠文本找——不靠序号（渲染时一个 Markdown 块不一定恰好一个段落）。
    """
    import re
    import zipfile

    from lxml import etree

    with zipfile.ZipFile(docx) as z:
        root = etree.fromstring(z.read("word/document.xml"))
    names = set(
        re.findall(
            r'<w:bookmarkStart [^>]*w:name="(_Ref_[^"]+)"', etree.tostring(root, encoding="unicode")
        )
    )
    out = {}
    for sid, src, label in _source_anchors(project):
        name = bookmark_name(sid)
        if name in names:
            out[sid] = {"bookmark": name, "source": src, "label": label}
    # 段落表：按文档顺序，锚点 = 最近的书签
    paragraphs: list[dict] = []
    last = None
    body = root.find(
        "w:body", {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    )
    W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    for idx, p in enumerate(body.iter(f"{W}p")) if body is not None else ():
        for b in p.iter(f"{W}bookmarkStart"):
            nm = b.get(f"{W}name") or ""
            if nm.startswith("_Ref_"):
                last = nm
        text = "".join(t.text or "" for t in p.iter(f"{W}t"))
        if text.strip():
            paragraphs.append({"anchor": last, "index": idx, "text": text})
    return out, paragraphs


def _source_anchors(project) -> list[tuple[str, str, object]]:
    """源稿里所有带 ID 的顶层块：(稳定 ID, 源文件, 显示号)。

    解析 + 编号与 build_project 走同一条路（number_project），显示号才是构建时的那个——
    来稿回收的核对表里"第 3.1 节"比 ID 好认。带 ID 的块不会嵌在列表里。
    """
    from ..diagnostics import Collector
    from ..md.numbering import number_project
    from ..md.parser import parse_markdown

    parsed = []
    for part in project.manifest.parts:
        if part.source is None:
            continue
        f = project.root / part.source
        if f.is_file():
            parsed.append((part, parse_markdown(f.read_text(encoding="utf-8"), file=part.source)))
    number_project(parsed, project.profile, Collector())  # 编号诊断不进本次输出：build 已报过
    out = []
    for part, doc in parsed:
        for b in doc.blocks:
            bid = getattr(
                b, "id", None
            )  # Heading / Figure / FigureGroup / Table / Equation 都有 id
            if bid:
                out.append((bid, part.source, getattr(b, "label", None)))
    return out


def _pages_from_build_record(root: Path, project) -> int | None:
    rec = root / "build" / f"{project.manifest.project_id}.build.json"
    if not rec.is_file():
        return None
    try:
        return json.loads(rec.read_text(encoding="utf-8")).get("pages")
    except (OSError, ValueError):
        return None


def run(ns: argparse.Namespace) -> int:
    cmd = getattr(ns, "review_sub", None)
    if cmd is None:
        print(
            "用法：docxmgr review {export}   （import / list / apply 将在后续阶段实现）",
            file=sys.stderr,
        )
        return USAGE
    if cmd not in ("export", "import", "compare", "apply", "list", "rollback"):
        print(f"docxmgr review {cmd}：未实现（阶段 5 后续叶子）", file=sys.stderr)
        return USAGE
    c = Collector()
    project = load_project(ns.project_dir, c)
    if project is None or c.has_error:
        emit(c, fmt=ns.format, command="review")
        if project is not None and not ns.quiet:
            print("错误：项目配置有 error（用 docxmgr lint 看详情）", file=sys.stderr)
        return CONFIG
    if cmd == "export":
        return _export(ns, c, project)
    if cmd == "import":
        return _import(ns, c, project)
    if cmd == "compare":
        return _compare_cmd(ns, c, project)
    if cmd == "apply":
        return _apply_cmd(ns, c, project)
    if cmd == "list":
        return _list_cmd(ns, c, project)
    return _rollback_cmd(ns, c, project)
