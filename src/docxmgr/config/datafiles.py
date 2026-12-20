"""资源清单 assets.toml 与参考文献 references.toml：结构定义与加载。"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from ..diagnostics import Collector
from .schema import ID_SLUG, FileSchema, Int, ListOf, Str, Table, Union
from .toml_io import issue_diagnostics, load_toml, read_text

ASSETS_SCHEMA = FileSchema(
    "assets",
    (1,),
    {
        "assets": ListOf(
            Table(
                {
                    "id": Str(ID_SLUG, required=True),
                    "path": Str(required=True),  # 相对项目根
                    "media_type": Str(),  # 缺省按魔数判定
                    "sha256": Str(),
                    "embed": Str(),  # native | png | auto（枚举在语义层校验，便于扩展）
                    "width_mm": Str(),  # 允许 "120" 或 "80%"
                    "fallback": Str(),  # native SVG 的 PNG 后备：填**另一个条目的 asset ID**（不是路径）
                    "license": Str(),  # SPDX | proprietary | unknown
                    "source": Str(),  # 来源类别/说明
                    "privacy": Str(),  # public | internal | private
                    "note": Str(),
                    "derived_from": Str(),
                    "transform": Str(),
                }
            )
        )
    },
    doc="docx-manager 资源清单：稳定 asset ID → 路径、类型、哈希、嵌入方式、许可、来源、派生关系。",
)

REFERENCE_TYPES = (
    "J",
    "M",
    "C",
    "D",
    "R",
    "S",
    "P",
    "N",
    "EB",
    "DB",
    "CP",
    "G",
    "A",
    "CM",
    "DS",
    "PP",
    "Z",
)

REFERENCES_SCHEMA = FileSchema(
    "references",
    (1,),
    {
        "references": ListOf(
            Table(
                {
                    "key": Str(ID_SLUG, required=True),
                    "type": Str(required=True),  # 文献类型标识；合法性在语义层按版本校验
                    "authors": ListOf(Str()),
                    "title": Str(),
                    "journal": Str(),
                    "year": Union(
                        (Int(1000, 9999), Str(pattern=re.compile(r"^\d{4}[a-z]?$")))
                    ),  # 2023 或 "2023a"
                    "volume": Union((Int(), Str())),
                    "issue": Union((Int(), Str())),
                    "pages": Str(),
                    "publisher": Str(),
                    "place": Str(),
                    "edition": Str(),
                    "institution": Str(),
                    "report_no": Str(),
                    "standard_no": Str(),
                    "patent_no": Str(),
                    "url": Str(),
                    "doi": Str(),
                    "accessed": Str(),  # ISO 日期 2025-11-30 或年份
                    "language": Str(),
                    "note": Str(),
                }
            ),
            min_len=0,
        )
    },
    doc="docx-manager 参考文献清单：结构化字段，输出格式由 profile citations.style 决定。",
)


@dataclass
class AssetEntry:
    id: str
    path: str
    media_type: str | None = None
    sha256: str | None = None
    embed: str | None = None
    width_mm: str | None = None
    fallback: str | None = None
    license: str | None = None
    source: str | None = None
    privacy: str | None = None
    note: str | None = None
    derived_from: str | None = None
    transform: str | None = None


@dataclass
class AssetsManifest:
    path: Path
    entries: list[AssetEntry] = field(default_factory=list)
    by_path: dict[str, AssetEntry] = field(default_factory=dict)
    line_of: dict[str, int] = field(default_factory=dict)  # asset ID → 该条目 [[assets]] 表头的行号


def load_assets(path: Path, collector: Collector) -> AssetsManifest | None:
    path = path.resolve()
    data = load_toml(path, collector, what="资源清单 ")
    if data is None:
        return None
    issues = ASSETS_SCHEMA.validate(data)
    if issues:
        collector.extend(issue_diagnostics(issues, text=read_text(path), file=str(path)))
    assets = data.get("assets", [])
    if not isinstance(assets, list) or not all(isinstance(e, dict) and "id" in e for e in assets):
        # schema 已报 CFG/SCHEMA；这里不再往下解，避免把格式错误变成内部错误（退出 5）
        return AssetsManifest(path=path)
    am = AssetsManifest(path=path)
    raw = read_text(path)
    header_lines = _array_table_lines(raw, "assets")  # 第 i 个 [[assets]] 表头所在行
    rel = path.name  # 清单与项目根同级：诊断位置用文件名，与 lint 其它诊断一致

    def diag(rule_id: str, i: int, msg: str, *, expected=None, suggestion=None):
        # 行号落到该条目自己的 [[assets]] 表头；同一个键在数组表里出现多次，按键名找会张冠李戴
        return _diag(
            rule_id,
            msg,
            path,
            expected=expected,
            suggestion=suggestion,
            line=header_lines[i] if i < len(header_lines) else None,
            rel=rel,
        )

    seen_ids: set[str] = set()
    for i, e in enumerate(assets):
        a = AssetEntry(
            **{k: e.get(k) for k in AssetEntry.__dataclass_fields__ if k != "id"} | {"id": e["id"]}
        )
        am.entries.append(a)
        if a.id not in am.line_of:
            am.line_of[a.id] = header_lines[i] if i < len(header_lines) else 0
        if a.id in seen_ids:
            collector.add(diag("CFG/DUP-ASSET-ID", i, f"assets[{i}].id = {a.id!r} 重复"))
        seen_ids.add(a.id)
        am.by_path.setdefault(a.path.replace("\\", "/"), a)
        if a.embed is not None and a.embed not in ("native", "png", "auto"):
            collector.add(
                diag("CFG/SCHEMA", i, f"assets[{i}].embed = {a.embed!r}，应为 native/png/auto")
            )
        if a.sha256 is not None and not re.fullmatch(r"[0-9a-fA-F]{64}", a.sha256):
            collector.add(
                diag(
                    "CFG/SCHEMA",
                    i,
                    f"assets[{i}]（{a.id}）的 sha256 应为 64 位十六进制，现为 {len(a.sha256)} 字符",
                    expected='sha256 = "<64 hex>"',
                )
            )
    # 引用完整性：fallback / derived_from 指向的必须是清单里存在的 ID（要等所有 ID 收齐再查）
    ids = {a.id for a in am.entries}
    for i, a in enumerate(am.entries):
        for field_name in ("fallback", "derived_from"):
            ref = getattr(a, field_name)
            if ref is not None and ref not in ids:
                collector.add(
                    diag(
                        "ASSET/UNKNOWN-ID",
                        i,
                        f"assets[{i}]（{a.id}）的 {field_name} = {ref!r} 指向不存在的资产 ID",
                        expected=f"存在 id = {ref!r} 的 [[assets]] 条目",
                        suggestion="改成已有的 ID，或补上那条登记",
                    )
                )
    return am


def _array_table_lines(raw: str, name: str) -> list[int]:
    """每个 [[name]] 表头所在的行号（1 起）。只认顶格的数组表头，不认注释里的。"""
    out = []
    pat = re.compile(rf"^\s*\[\[{re.escape(name)}\]\]\s*(#.*)?$")
    for n, line in enumerate(raw.splitlines(), 1):
        if pat.match(line):
            out.append(n)
    return out


@dataclass
class Reference:
    key: str
    type: str
    fields: dict


@dataclass
class References:
    path: Path
    items: list[Reference] = field(default_factory=list)
    by_key: dict[str, Reference] = field(default_factory=dict)


def load_references(path: Path, collector: Collector) -> References | None:
    path = path.resolve()
    data = load_toml(path, collector, what="参考文献清单 ")
    if data is None:
        return None
    issues = REFERENCES_SCHEMA.validate(data)
    if issues:
        collector.extend(issue_diagnostics(issues, text=read_text(path), file=str(path)))
    refs_list = data.get("references", [])
    if not isinstance(refs_list, list) or not all(
        isinstance(e, dict) and "key" in e and "type" in e for e in refs_list
    ):
        # schema 已报 CFG/SCHEMA；不再往下解，避免 KeyError 变成内部错误（退出 5）
        return References(path=path)
    refs = References(path=path)
    for i, e in enumerate(refs_list):
        r = Reference(
            key=e["key"],
            type=e["type"],
            fields={k: v for k, v in e.items() if k not in ("key", "type")},
        )
        refs.items.append(r)
        if r.key in refs.by_key:
            collector.add(_diag("BIB/DUP-KEY", f"references[{i}].key = {r.key!r} 重复", path))
        refs.by_key[r.key] = r
        if r.type not in REFERENCE_TYPES:
            collector.add(
                _diag(
                    "BIB/BAD-TYPE",
                    f"references[{i}] ({r.key}) type = {r.type!r} 不在 {REFERENCE_TYPES}",
                    path,
                )
            )
    return refs


def _diag(
    rule_id: str,
    msg: str,
    path: Path,
    *,
    expected=None,
    suggestion=None,
    line: int | None = None,
    rel: str | None = None,
):
    from ..diagnostics import Diagnostic, Location
    from ..rules import get

    # rel 给了就用它（与 lint 的相对路径一致）；没给保留绝对路径（references 的调用方沿用旧行为）
    return Diagnostic(
        rule_id,
        get(rule_id).default,
        msg,
        expected=expected,
        suggestion=suggestion,
        location=Location(file=rel or str(path), line=line),
    )
