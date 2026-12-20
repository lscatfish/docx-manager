"""轻量声明式 TOML 表结构校验。

目的：未知键报错、类型/必填/范围错误带 **TOML 路径**（如 ``parts[2].source``），
并从同一份定义导出 JSON Schema 供编辑器使用——一处定义，两处使用。
"""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass
from typing import Any

SLUG = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]*$")
ID_SLUG = re.compile(r"^[A-Za-z0-9_-]+$")


@dataclass
class Issue:
    path: str
    message: str
    expected: str | None = None
    key: str | None = None  # 用于在原文件里猜测行号
    table: str | None = None  # 所属表头路径（用于定位）


class Type:
    """一个 TOML 值的类型描述。子类实现 check()。"""

    def __init__(self, *, required: bool = False, default: Any = None, doc: str = "") -> None:
        self.required, self.default, self.doc = required, default, doc
        self.name = "?"

    def check(self, value: Any, path: str) -> list[Issue]:  # pragma: no cover - 抽象
        raise NotImplementedError

    def apply_defaults(self, value: Any) -> None:
        """递归补默认值；容器类型覆写。"""

    def json_schema(self) -> dict:
        return {}


class Any_(Type):
    def __init__(self) -> None:
        super().__init__()
        self.name = "任意"

    def check(self, value: Any, path: str) -> list[Issue]:
        return []

    def json_schema(self) -> dict:
        return {}


class Str(Type):
    def __init__(
        self, pattern: re.Pattern[str] | None = None, *, nonempty: bool = True, **kw: Any
    ) -> None:
        super().__init__(**kw)
        self.pattern, self.nonempty, self.name = pattern, nonempty, "字符串"

    def check(self, value: Any, path: str) -> list[Issue]:
        if not isinstance(value, str):
            return [Issue(path, f"应为字符串，实际 {type(value).__name__}", "字符串")]
        if self.nonempty and not value.strip():
            return [Issue(path, "不能为空", "非空字符串")]
        if self.pattern and not self.pattern.match(value):
            return [
                Issue(path, f"{value!r} 不符合格式 {self.pattern.pattern}", self.pattern.pattern)
            ]
        return []

    def json_schema(self) -> dict:
        s: dict = {"type": "string"}
        if self.pattern:
            s["pattern"] = self.pattern.pattern
        if self.nonempty:
            s["minLength"] = 1
        return s


class Int(Type):
    def __init__(self, minimum: int | None = None, maximum: int | None = None, **kw: Any) -> None:
        super().__init__(**kw)
        self.minimum, self.maximum, self.name = minimum, maximum, "整数"

    def check(self, value: Any, path: str) -> list[Issue]:
        if isinstance(value, bool) or not isinstance(value, int):
            return [Issue(path, f"应为整数，实际 {type(value).__name__}", "整数")]
        if self.minimum is not None and value < self.minimum:
            return [Issue(path, f"{value} 小于下限 {self.minimum}", f"≥ {self.minimum}")]
        if self.maximum is not None and value > self.maximum:
            return [Issue(path, f"{value} 大于上限 {self.maximum}", f"≤ {self.maximum}")]
        return []

    def json_schema(self) -> dict:
        s: dict = {"type": "integer"}
        if self.minimum is not None:
            s["minimum"] = self.minimum
        if self.maximum is not None:
            s["maximum"] = self.maximum
        return s


class Bool(Type):
    def __init__(self, **kw: Any) -> None:
        super().__init__(**kw)
        self.name = "布尔"

    def check(self, value: Any, path: str) -> list[Issue]:
        if not isinstance(value, bool):
            return [Issue(path, f"应为 true/false，实际 {type(value).__name__}", "布尔")]
        return []

    def json_schema(self) -> dict:
        return {"type": "boolean"}


class Float(Type):
    def __init__(
        self, minimum: float | None = None, maximum: float | None = None, **kw: Any
    ) -> None:
        super().__init__(**kw)
        self.minimum, self.maximum, self.name = minimum, maximum, "数值"

    def check(self, value: Any, path: str) -> list[Issue]:
        if isinstance(value, bool) or not isinstance(value, int | float):
            return [Issue(path, f"应为数值，实际 {type(value).__name__}", "数值")]
        if self.minimum is not None and value < self.minimum:
            return [Issue(path, f"{value} 小于下限 {self.minimum}", f"≥ {self.minimum}")]
        if self.maximum is not None and value > self.maximum:
            return [Issue(path, f"{value} 大于上限 {self.maximum}", f"≤ {self.maximum}")]
        return []

    def json_schema(self) -> dict:
        s: dict = {"type": "number"}
        if self.minimum is not None:
            s["minimum"] = self.minimum
        if self.maximum is not None:
            s["maximum"] = self.maximum
        return s


class Enum(Type):
    def __init__(self, values: tuple[str, ...], **kw: Any) -> None:
        super().__init__(**kw)
        self.values, self.name = values, "/".join(values)

    def check(self, value: Any, path: str) -> list[Issue]:
        if value not in self.values:
            return [Issue(path, f"{value!r} 不在允许范围", "|".join(self.values))]
        return []

    def json_schema(self) -> dict:
        return {"type": "string", "enum": list(self.values)}


class Table(Type):
    def __init__(self, fields: dict[str, Type], *, closed: bool = True, **kw: Any) -> None:
        super().__init__(**kw)
        self.fields, self.closed, self.name = fields, closed, "表"

    def check(self, value: Any, path: str) -> list[Issue]:
        if not isinstance(value, dict):
            return [Issue(path, f"应为表，实际 {type(value).__name__}", "表")]
        issues: list[Issue] = []
        for k, v in value.items():
            if k in self.fields:
                issues += self.fields[k].check(v, f"{path}.{k}" if path else k)
            elif self.closed:
                issues.append(
                    Issue(
                        f"{path}.{k}" if path else k,
                        f"未知键 {k!r}",
                        _closest(k, self.fields),
                        key=k,
                        table=path,
                    )
                )
        for k, t in self.fields.items():
            if t.required and k not in value:
                issues.append(
                    Issue(f"{path}.{k}" if path else k, "缺少必填项", None, key=k, table=path)
                )
        return issues

    def apply_defaults(self, value: Any) -> None:
        if isinstance(value, dict):
            for k, t in self.fields.items():
                if k not in value and t.default is not None:
                    value[k] = copy.deepcopy(t.default)
                if k in value:
                    t.apply_defaults(value[k])

    def json_schema(self) -> dict:
        s: dict = {
            "type": "object",
            "properties": {k: t.json_schema() for k, t in self.fields.items()},
        }
        req = [k for k, t in self.fields.items() if t.required]
        if req:
            s["required"] = req
        if self.closed:
            s["additionalProperties"] = False
        return s


class ListOf(Type):
    def __init__(self, item: Type, *, min_len: int = 0, **kw: Any) -> None:
        super().__init__(**kw)
        self.item, self.min_len, self.name = item, min_len, "数组"

    def check(self, value: Any, path: str) -> list[Issue]:
        if not isinstance(value, list):
            return [Issue(path, f"应为数组，实际 {type(value).__name__}", "数组")]
        issues: list[Issue] = []
        if len(value) < self.min_len:
            issues.append(
                Issue(path, f"至少 {self.min_len} 项，实际 {len(value)}", f"≥ {self.min_len} 项")
            )
        for i, v in enumerate(value):
            issues += self.item.check(v, f"{path}[{i}]")
        return issues

    def apply_defaults(self, value: Any) -> None:
        if isinstance(value, list):
            for v in value:
                self.item.apply_defaults(v)

    def json_schema(self) -> dict:
        s: dict = {"type": "array", "items": self.item.json_schema()}
        if self.min_len:
            s["minItems"] = self.min_len
        return s


class DictOf(Type):
    """开放键的表：值按 value 类型检查，键可带格式约束。"""

    def __init__(
        self, value: Type, *, key_pattern: re.Pattern[str] | None = None, **kw: Any
    ) -> None:
        super().__init__(**kw)
        self.value, self.key_pattern, self.name = value, key_pattern, "键值表"

    def check(self, value: Any, path: str) -> list[Issue]:
        if not isinstance(value, dict):
            return [Issue(path, f"应为表，实际 {type(value).__name__}", "表")]
        issues: list[Issue] = []
        for k, v in value.items():
            if self.key_pattern and not self.key_pattern.match(k):
                issues.append(
                    Issue(
                        f"{path}.{k}",
                        f"键 {k!r} 不符合格式 {self.key_pattern.pattern}",
                        key=k,
                        table=path,
                    )
                )
            issues += self.value.check(v, f'{path}."{k}"')
        return issues

    def apply_defaults(self, value: Any) -> None:
        if isinstance(value, dict):
            for v in value.values():
                self.value.apply_defaults(v)

    def json_schema(self) -> dict:
        s: dict = {"type": "object", "additionalProperties": self.value.json_schema()}
        if self.key_pattern:
            s["propertyNames"] = {"pattern": self.key_pattern.pattern}
        return s


class Union(Type):
    """任一分支通过即可（用于 ``name`` 或 ``path`` 这类多态）。"""

    def __init__(self, branches: tuple[Type, ...], **kw: Any) -> None:
        super().__init__(**kw)
        self.branches, self.name = branches, "/".join(b.name for b in branches)

    def check(self, value: Any, path: str) -> list[Issue]:
        for b in self.branches:
            if not b.check(value, path):
                return []
        return [Issue(path, f"应为 {self.name}，实际 {value!r}", self.name)]

    def json_schema(self) -> dict:
        return {"anyOf": [b.json_schema() for b in self.branches]}


def _closest(key: str, candidates: dict[str, Any]) -> str:
    """给未知键找一个最像的键名（编辑距离 ≤2）。"""
    best = None
    for c in candidates:
        d = _levenshtein(key.lower(), c.lower())
        if d <= 2 and (best is None or d < best[1]):
            best = (c, d)
    return f"是否想写 {best[0]!r}？" if best else f"允许的键：{', '.join(sorted(candidates))}"


def _levenshtein(a: str, b: str) -> int:
    if a == b:
        return 0
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


@dataclass
class FileSchema:
    """一个配置文件的结构：顶层表 + 固定 ``schema_version``。"""

    name: str
    supported_versions: tuple[int, ...]
    fields: dict[str, Type]
    doc: str = ""

    def validate(self, data: Any) -> list[Issue]:
        if not isinstance(data, dict):
            return [Issue("", "文件顶层应为表", None)]
        issues: list[Issue] = []
        v = data.get("schema_version")
        if v is None:
            issues.append(
                Issue("schema_version", "缺少 schema_version", None, key="schema_version")
            )
        elif v not in self.supported_versions:
            issues.append(
                Issue(
                    "schema_version",
                    f"schema_version = {v!r}，本工具支持 {self.supported_versions}",
                    f"schema_version = {self.supported_versions[-1]}",
                    key="schema_version",
                )
            )
        for k, val in data.items():
            if k == "schema_version":
                continue
            if k in self.fields:
                issues += self.fields[k].check(val, k)
            else:
                issues.append(Issue(k, f"未知顶层键 {k!r}", _closest(k, self.fields), key=k))
        for k, t in self.fields.items():
            if t.required and k not in data:
                issues.append(Issue(k, "缺少必填项", None, key=k))
        return issues

    def to_json_schema(self) -> dict:
        properties: dict = {
            "schema_version": {"type": "integer", "enum": list(self.supported_versions)},
            **{k: t.json_schema() for k, t in self.fields.items()},
        }
        return {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "$id": f"https://github.com/lscatfish/docx-manager/schema/{self.name}.toml",
            "title": f"{self.name}.toml",
            "description": self.doc,
            "type": "object",
            "properties": properties,
            "required": ["schema_version", *[k for k, t in self.fields.items() if t.required]],
            "additionalProperties": False,
        }

    def apply_defaults(self, data: dict) -> dict:
        """递归把带默认值的缺失键补齐（原地修改并返回）。"""
        for k, t in self.fields.items():
            if k not in data and t.default is not None:
                data[k] = copy.deepcopy(t.default)
            if k in data:
                t.apply_defaults(data[k])
        return data


def find_line(text: str, issue: Issue) -> int | None:
    """尽力把诊断对到原文件行号：先定位所属表头，再找 ``key =``。"""
    lines = text.splitlines()
    start = 0
    if issue.table is not None:
        header = issue.table.replace(" ", "")
        for i, ln in enumerate(lines):
            s = ln.strip()
            if s.startswith("[") and s.replace(" ", "") == "[" + header + "]":
                start = i
    if issue.key:
        pat = re.compile(rf'^\s*"?{re.escape(issue.key)}"?\s*=')
        for i in range(start, len(lines)):
            if pat.match(lines[i]):
                return i + 1
    return None
