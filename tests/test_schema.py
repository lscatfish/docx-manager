from __future__ import annotations

import tomllib

from docxmgr.config.schema import (
    DictOf,
    Enum,
    FileSchema,
    Float,
    Int,
    ListOf,
    Str,
    Table,
    _closest,
    find_line,
)


def test_scalar_types_report_path_and_expected():
    s = Table({"n": Int(1, 5), "s": Str(), "f": Float(0, 1), "e": Enum(("a", "b"))})
    issues = s.check({"n": 9, "s": "", "f": "x", "e": "z"}, "t")
    msgs = {(i.path, i.expected) for i in issues}
    assert ("t.n", "≤ 5") in msgs
    assert ("t.s", "非空字符串") in msgs
    assert ("t.f", "数值") in msgs
    assert ("t.e", "a|b") in msgs


def test_unknown_key_suggests_closest():
    s = Table({"numbering": Int(), "styles": Int()})
    (issue,) = s.check({"stlyes": 1}, "")
    assert "未知键" in issue.message
    assert "'styles'" in issue.expected  # 编辑距离 2 以内


def test_required_missing_and_nested():
    s = Table({"a": Table({"b": Int(required=True)})})
    issues = s.check({"a": {}}, "")
    assert any(i.path == "a.b" and "必填" in i.message for i in issues)


def test_list_of_table_index_in_path():
    s = ListOf(Table({"id": Str(required=True)}), min_len=2)
    issues = s.check([{"id": "x"}], "parts")
    assert any(i.path == "parts" and "至少 2" in i.message for i in issues)


def test_dict_of_and_key_pattern():
    s = DictOf(Str(), key_pattern=__import__("re").compile(r"^[a-z]+$"))
    issues = s.check({"ok": "v", "Bad-Key": "v"}, "terms")
    assert any(i.path == "terms.Bad-Key" for i in issues)


def test_file_schema_version_and_top_level():
    fs = FileSchema("x", (1, 2), {"a": Int()})
    assert fs.validate([])[0].message.startswith("文件顶层")
    assert any("schema_version" in i.path for i in fs.validate({}))
    assert any("支持" in i.message for i in fs.validate({"schema_version": 7}))
    assert fs.validate({"schema_version": 2, "a": 1}) == []


def test_defaults_recursive():
    fs = FileSchema(
        "x",
        (1,),
        {
            "a": Table({"b": Int(default=3), "c": Table({"d": Str(default="x")})}),
            "l": ListOf(Table({"v": Int(default=1)})),
        },
    )
    data = {"schema_version": 1, "a": {"c": {}}, "l": [{}]}
    fs.apply_defaults(data)
    assert data["a"]["b"] == 3 and data["a"]["c"]["d"] == "x" and data["l"][0]["v"] == 1


def test_json_schema_export_shape():
    fs = FileSchema("document", (1,), {"a": Int(required=True)})
    js = fs.to_json_schema()
    assert js["additionalProperties"] is False
    assert set(js["required"]) == {"schema_version", "a"}
    assert js["properties"]["schema_version"]["enum"] == [1]


def test_find_line_locates_key_after_table():
    text = '[profile]\nname = "x"\n\n[assets]\nmanifest = "assets.toml"\n'
    assert (
        find_line(
            text,
            __import__("docxmgr.config.schema", fromlist=["Issue"]).Issue(
                "assets.manifest", "", key="manifest", table="assets"
            ),
        )
        == 5
    )
    assert (
        find_line(
            text,
            __import__("docxmgr.config.schema", fromlist=["Issue"]).Issue(
                "profile.nmae", "", key="nmae", table="profile"
            ),
        )
        is None
    )


def test_closest_none_when_far():
    assert "允许的键" in _closest("zzzzzzz", {"a": 1})


def test_builtin_profile_files_parse_and_validate():
    from docxmgr.config.profile import PROFILE_SCHEMA

    for name in ("zh-technical-report", "en-technical-report"):
        import importlib.resources

        text = (importlib.resources.files("docxmgr.data.profiles") / f"{name}.toml").read_text(
            encoding="utf-8"
        )
        data = tomllib.loads(text)
        assert PROFILE_SCHEMA.validate(data) == [], name


def test_builtin_template_specs_validate():
    import importlib.resources

    from docxmgr.template.spec import TEMPLATE_SCHEMA

    for name in ("zh-base", "en-base"):
        text = (importlib.resources.files("docxmgr.data.templates") / f"{name}.toml").read_text(
            encoding="utf-8"
        )
        assert TEMPLATE_SCHEMA.validate(tomllib.loads(text)) == [], name
