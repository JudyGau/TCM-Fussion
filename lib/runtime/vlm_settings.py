"""把项目根目录的智谱连接配置应用到默认 VLM 档案。

主要接口：project_vlm_env 读取三个 VLM 字段，with_vlm_endpoint 应用地址和
模型，load_vlm_profile 为文本客户端解析连接参数与凭据。
关联：Agent 文本客户端、视觉 worker、就绪检查和日志脱敏。
"""

import json
import os
from pathlib import Path

import paths


_VLM_FIELDS = {
    "VLM_BASE_URL": "base_url",
    "VLM_MODEL": "model",
    "VLM_API_KEY": "api_key",
}


def project_vlm_env(config_path):
    """只为默认档案读取非空的单行 KEY=VALUE，不修改进程环境。"""
    if Path(config_path).resolve() != Path(paths.VLM_CONFIG_PATH).resolve():
        return {}
    try:
        lines = Path(paths.PROJECT_ENV_PATH).read_text(encoding="utf-8-sig").splitlines()
    except FileNotFoundError:
        return {}

    settings = {}
    for line in lines:
        name, separator, value = line.partition("=")
        field = _VLM_FIELDS.get(name.strip())
        if not separator or field is None:
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] in ("\"", "'") and value[-1] == value[0]:
            value = value[1:-1]
        if value:
            settings[field] = value
        else:
            settings.pop(field, None)
    return settings


def with_vlm_endpoint(vlm, settings):
    """应用项目端点配置，凭据单独解析，避免进入共用 JSON 配置。"""
    return {**vlm, **{name: settings[name] for name in ("base_url", "model") if name in settings}}


def load_vlm_profile(config_path, *, default_key_env=None):
    """文本客户端继续支持显式 JSON 档案和原有凭据回退顺序。"""
    config = json.loads(Path(config_path).read_text(encoding="utf-8"))
    settings = project_vlm_env(config_path)
    vlm = with_vlm_endpoint(config.get("vlm", config), settings)
    key = settings.get("api_key") or vlm.get("api_key")
    if not key:
        env_name = vlm.get("api_key_env", default_key_env)
        key = os.environ.get(env_name, "") if env_name else ""
    return vlm, key
