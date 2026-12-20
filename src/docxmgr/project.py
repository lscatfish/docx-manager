"""Project：把清单、profile、资源清单、文献、模板装配成一个可操作对象。"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path

from . import rules_builtin  # noqa: F401  注册内置规则
from .config.datafiles import AssetsManifest, References, load_assets, load_references
from .config.manifest import Manifest, Part, check_template_hash, load_manifest
from .config.profile import (
    EffectiveRule,
    Profile,
    _deep_merge,
    check_unknown_rules,
    load_profile,
    resolve_rules,
)
from .diagnostics import Collector, Diagnostic, Location
from .rules import get

MANIFEST_NAMES = ("document.toml", "docxmgr.toml")


@dataclass
class Project:
    root: Path
    manifest: Manifest
    profile: Profile
    roles: dict  # 合并后的角色定义：profile.roles ← 项目 [roles]
    rules: dict[str, EffectiveRule]
    assets: AssetsManifest | None = None
    references: References | None = None
    collector: Collector = field(default_factory=Collector)

    def part_path(self, part: Part) -> Path | None:
        if not part.source:
            return None
        return (self.root / part.source).resolve()

    def role_of(self, part: Part) -> dict | None:
        return self.roles.get(part.role)

    def template_sha256(self) -> str | None:
        return _sha256(self.manifest.template_path)


def find_manifest(root: Path) -> Path | None:
    for name in MANIFEST_NAMES:
        if (root / name).is_file():
            return root / name
    return None


def load_project(root: Path, collector: Collector | None = None) -> Project | None:
    """加载项目：根目录须含 document.toml。问题写入 collector；清单缺失/不可读返回 None。"""
    collector = collector or Collector()
    root = Path(root).resolve()
    manifest_path = find_manifest(root)
    if manifest_path is None:
        collector.add(
            Diagnostic(
                "CFG/FILE-NOT-FOUND",
                get("CFG/FILE-NOT-FOUND").default,
                f"{root} 下没有 document.toml",
                expected="document.toml（docxmgr init 可创建）",
                location=Location(file=str(root)),
            )
        )
        return None
    manifest = load_manifest(manifest_path, collector)
    if manifest is None:
        return None
    profile = load_profile(
        name=manifest.profile_name,
        path=(manifest.root / manifest.profile_path).resolve() if manifest.profile_path else None,
        collector=collector,
        base_dir=manifest.root,
        expected_version=manifest.profile_version,
    )
    if profile is None:
        return None

    roles = _deep_merge({"roles": profile.roles()}, {"roles": manifest.roles})["roles"]
    for i, part in enumerate(manifest.parts):
        if part.role not in roles:
            collector.add(
                Diagnostic(
                    "CFG/UNKNOWN-ROLE",
                    get("CFG/UNKNOWN-ROLE").default,
                    f"parts[{i}].role = {part.role!r} 未定义",
                    expected="profile 内置角色或项目 [roles.<name>]：",  # 下方 suggestion 列出
                    suggestion="、".join(sorted(roles)),
                    location=Location(file=str(manifest_path)),
                )
            )
    check_unknown_rules(profile, manifest.overrides.get("rules"), collector)
    rules = resolve_rules(profile, manifest.overrides.get("rules"), manifest_path, collector)
    if _is_lfs_pointer(manifest.template_path):
        # 模板进 LFS 是任务书允许的；只剩指针是"缺资产"的第一等场景。以前 build / check 报
        # "母版被替换或损坏"（把人引向错误的方向），lint 更是直接崩（退出 5）。
        from .assets import lfs_pointer_tail, parse_lfs_pointer

        oid, size = parse_lfs_pointer(manifest.template_path.read_bytes())
        tail = lfs_pointer_tail(oid, size)
        rel = manifest.template_path.relative_to(root).as_posix()
        collector.add(
            Diagnostic(
                "CFG/TEMPLATE-LFS-POINTER",
                get("CFG/TEMPLATE-LFS-POINTER").default,
                f"基准模板是 Git LFS 指针而非本体：{rel}{tail}",
                expected="真实的模板 .docx（二进制）",
                suggestion=f'git lfs pull --include="{rel}"',
                location=Location(file=str(manifest_path)),
            )
        )
    else:
        check_template_hash(manifest, collector, _sha256(manifest.template_path))

    proj = Project(
        root=root, manifest=manifest, profile=profile, roles=roles, rules=rules, collector=collector
    )
    assets_path = root / manifest.assets_manifest
    if assets_path.is_file():
        proj.assets = load_assets(assets_path, collector)
    if manifest.references_file:
        refs_path = root / manifest.references_file
        if refs_path.is_file():
            proj.references = load_references(refs_path, collector)
        elif any(p.role == "bibliography" for p in manifest.parts):
            collector.add(
                Diagnostic(
                    "CFG/FILE-NOT-FOUND",
                    get("CFG/FILE-NOT-FOUND").default,
                    f"清单声明了参考文献部件，但 {manifest.references_file} 不存在",
                    location=Location(file=str(manifest_path)),
                )
            )
    return proj


def _is_lfs_pointer(path: Path) -> bool:
    """文件小且首行是 Git LFS 指针的版本行。只看文件头，不读整个文件。"""
    try:
        if path.stat().st_size > 400:
            return False
        return path.read_bytes().startswith(b"version https://git-lfs.github.com/spec/v1")
    except OSError:
        return False


def _sha256(path: Path | None) -> str | None:
    if path is None or not path.is_file():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()
