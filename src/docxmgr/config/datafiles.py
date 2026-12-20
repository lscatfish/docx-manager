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
                    "fallback": Str(),  # native SVG 的 PNG 后备路径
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
    seen_ids: set[str] = set()
    for i, e in enumerate(assets):
        a = AssetEntry(
            **{k: e.get(k) for k in AssetEntry.__dataclass_fields__ if k != "id"} | {"id": e["id"]}
        )
        am.entries.append(a)
        if a.id in seen_ids:
            collector.add(_diag("CFG/DUP-ASSET-ID", f"assets[{i}].id = {a.id!r} 重复", path))
        seen_ids.add(a.id)
        am.by_path.setdefault(a.path.replace("\\", "/"), a)
        if a.embed is not None and a.embed not in ("native", "png", "auto"):
            collector.add(
                _diag("CFG/SCHEMA", f"assets[{i}].embed = {a.embed!r}，应为 native/png/auto", path)
            )
    return am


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


def _diag(rule_id: str, msg: str, path: Path):
    from ..diagnostics import Diagnostic, Location
    from ..rules import get

    return Diagnostic(rule_id, get(rule_id).default, msg, location=Location(file=str(path)))
