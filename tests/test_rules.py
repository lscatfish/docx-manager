from __future__ import annotations

import pytest

from docxmgr import rules_builtin
from docxmgr.diagnostics import Severity
from docxmgr.rules import (
    REGISTRY,
    LevelLocked,
    parse_level,
    resolve_level,
)


def test_registry_ids_are_well_formed_and_unique():
    assert len(REGISTRY) > 100
    for rid in REGISTRY:
        area, _, name = rid.partition("/")
        assert area.isupper() and area.isalpha(), rid
        assert name and "/" not in name and " " not in name, rid


def test_parse_level():
    assert parse_level("error") is Severity.ERROR
    assert parse_level("off") == "off"
    with pytest.raises(ValueError):
        parse_level("warning")


def test_resolve_level_layered_override_with_origin():
    r = resolve_level("TEXT/QUOTE-STRAIGHT", [("off", "profile:<builtin>")])
    assert r.level == "off" and r.origin == "profile:<builtin>"
    r = resolve_level("TEXT/QUOTE-STRAIGHT", [("off", "profile:a"), ("warn", "project:b")])
    assert r.level == Severity.WARN and r.origin == "project:b"


def test_protected_rules_cannot_be_lowered():
    with pytest.raises(LevelLocked):
        resolve_level("STRUCT/DUP-ID", [("off", "project:x")])
    with pytest.raises(LevelLocked):
        resolve_level("ASSET/LFS-POINTER", [(Severity.INFO, "profile:y")])


def test_every_active_rule_has_description_and_category():
    for rid, status in rules_builtin.STATUS.items():
        rd = REGISTRY[rid]
        assert (
            rd.description
            and rd.title
            and rd.category in ("TOOL", "TEMPLATE", "NATIONAL", "TEAM", "LEGACY")
        ), rid
        assert status in ("active", "planned")
