"""读取项目根目录的 API 环境配置，供各服务入口按自己的字段消费。

主要定义：project_api_env 读取本地字段，model_api_settings 为默认模型档案
解析 VLM 和 IGM 各自的配置，with_model_endpoint 合并公开的连接参数。
关联：模型调用、doctor、LangSmith 观察入口、日志脱敏。
"""

from pathlib import Path

import paths


_MODEL_SECTIONS = ("vlm", "igm")
_MODEL_FIELDS = ("base_url", "model", "api_key")
_API_FIELDS = {
    f"{section.upper()}_{field.upper()}"
    for section in _MODEL_SECTIONS
    for field in _MODEL_FIELDS
} | {
    "LANGSMITH_API_KEY", "LANGSMITH_ENDPOINT", "LANGSMITH_WORKSPACE_ID",
    "LANGSMITH_PROJECT", "LANGSMITH_AGENT_ID", "LANGSMITH_AGENT_ENVIRONMENT",
}


def project_api_env():
    """从 UTF-8 .env 读取已知的非空字段，保留进程环境。"""
    try:
        lines = Path(paths.PROJECT_ENV_PATH).read_text(encoding="utf-8-sig").splitlines()
    except FileNotFoundError:
        return {}
    settings = {}
    for line in lines:
        name, separator, value = line.partition("=")
        name = name.strip()
        if not separator or name not in _API_FIELDS:
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] in ("\"", "'") and value[-1] == value[0]:
            value = value[1:-1]
        if value:
            settings[name] = value
        else:
            settings.pop(name, None)
    return settings


def model_api_settings(config_path):
    """为项目默认模型档案分别取出 VLM 和 IGM 的连接字段。"""
    if Path(config_path).resolve() != Path(paths.VLM_CONFIG_PATH).resolve():
        return {}
    local = project_api_env()
    return {
        section: {
            field: local[name]
            for field in _MODEL_FIELDS
            if (name := f"{section.upper()}_{field.upper()}") in local
        }
        for section in _MODEL_SECTIONS
    }


def with_model_endpoint(profile, settings):
    """合并地址和模型，凭据由调用方单独读取。"""
    return {**profile, **{name: settings[name] for name in ("base_url", "model") if name in settings}}
