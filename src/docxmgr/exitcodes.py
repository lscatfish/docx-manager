"""进程退出码（ADR 006）。所有命令共用，文档见 docs/error-codes.md。"""

from __future__ import annotations

OK = 0  # 通过（可能有 warn/info）
DIAGNOSTICS = 1  # 存在 error 级诊断，或要求的验收级别未被验证
USAGE = 2  # 命令行参数错误
CONFIG = 3  # 项目/配置无效（清单、profile、schema、路径）
ENVIRONMENT = 4  # 环境前置条件缺失（模板文件、渲染后端、公式转换器、字体）
INTERNAL = 5  # 未预期内部错误

MEANING = {
    OK: "通过",
    DIAGNOSTICS: "存在 error 级诊断或要求的验收级别未验证",
    USAGE: "命令行参数错误",
    CONFIG: "项目/配置无效",
    ENVIRONMENT: "环境前置条件缺失",
    INTERNAL: "未预期内部错误",
}


def exit_code_for(has_error: bool) -> int:
    return DIAGNOSTICS if has_error else OK
