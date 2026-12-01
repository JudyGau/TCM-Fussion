"""把项目根目录的智谱连接配置应用到默认 VLM 档案。

主要接口：project_vlm_env 选择 VLM 字段，load_vlm_profile 为文本客户端
解析连接参数与凭据。
关联：Agent 文本客户端、视觉 worker 和 API 配置读取器。
"""

import json
import os
from pathlib import Path

from lib.runtime.api_settings import model_api_settings, with_model_endpoint


def project_vlm_env(config_path):
    """从默认模型档案读取项目智谱连接字段。"""
    return model_api_settings(config_path).get("vlm", {})


def load_vlm_profile(config_path, *, default_key_env=None):
    """文本客户端继续支持显式 JSON 档案和原有凭据回退顺序。"""
    config = json.loads(Path(config_path).read_text(encoding="utf-8"))
    settings = project_vlm_env(config_path)
    vlm = with_model_endpoint(config.get("vlm", config), settings)
    key = settings.get("api_key") or vlm.get("api_key")
    if not key:
        env_name = vlm.get("api_key_env", default_key_env)
        key = os.environ.get(env_name, "") if env_name else ""
    return vlm, key
