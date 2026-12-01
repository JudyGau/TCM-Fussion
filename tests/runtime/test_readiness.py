"""本地配置检查与启动前失败回归；替身只覆盖检查分支，绝不发起模型请求。
该组用例由项目根 selftest 发现。涉及模型回复的用例使用可控输入，涉及进程的用例以各断言规定的执行边界为准。

主要定义：
- ReadinessTests（配置解析）: 缺失、非法 JSON 与 BOM 编码分别给出 CONFIG_MISSING/CONFIG_INVALID/CONFIG_ENCODING_UNSUPPORTED。
- ReadinessTests（凭据与端点）: 模板无 key 不可 ready；文件与环境凭据冲突、含用户信息的端点被拒绝且不回显密钥。
- ReadinessTests（离线放行）: heuristic 本地规划不要求凭据即可 ready。
- ReadinessTests（启动拦截）: preflight 失败时不构造 runtime/MCP，并持久化 agent_preflight.json。

关联：
- 直接依赖 「lib/application/workflow_entry.py」、「lib/runtime/runtime_readiness.py」、「lib/runtime/storage.py」。
- 统一执行见 tests/README.md。
"""
import asyncio
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import paths
from TCM_Fusion.lib.runtime.controlled_process import safe_log
from TCM_Fusion.lib.runtime.runtime_readiness import model_profile_hash,profile_checks,planner_preflight
from TCM_Fusion.lib.runtime.storage import file_hash,write_json,read_json,IntegrationError
from TCM_Fusion.lib.application.workflow_entry import execute_workflow
from TCM_Fusion.lib.workflow.workflow_session import WorkflowSession


class ReadinessTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.path_patch=patch.object(paths,'DETECTION_CONFIG_DIR',str(self.root));self.path_patch.start()
        self.addCleanup(self.path_patch.stop)
        self.config={'agent':{'mode':'active','planner':'llm','workflow':{'execution':'active'}}}

    def profile(self,**extra):
        values={'base_url':'https://invalid.example/v1','model':'unit-test','api_key':'','api_key_env':'TEST_FUSION_KEY',**extra}
        write_json(self.root/'vlm_config.json',{'vlm':values,'igm':values})

    def test_missing_and_malformed_config_are_explicit(self):
        self.assertEqual(profile_checks()[0]['code'],'CONFIG_MISSING')
        (self.root/'vlm_config.json').write_text('{bad','utf-8')
        self.assertEqual(profile_checks()[0]['code'],'CONFIG_INVALID')

    def test_template_without_key_is_not_ready(self):
        self.profile()
        with patch.dict(os.environ,{},clear=True):
            value=planner_preflight(self.config)
        self.assertFalse(value['ready'])
        self.assertIn('CREDENTIALS_MISSING',[r['code'] for r in value['checks']])

    def test_bom_is_rejected_before_legacy_json_reader_fails(self):
        (self.root/'vlm_config.json').write_bytes(b'\xef\xbb\xbf{}')
        self.assertEqual(profile_checks()[0]['code'],'CONFIG_ENCODING_UNSUPPORTED')

    def test_ready_check_does_not_call_network_or_expose_key(self):
        self.profile()
        secret='UNIT_TEST_SECRET_NOT_A_REAL_KEY'
        with patch.dict(os.environ,{'TEST_FUSION_KEY':secret},clear=True),patch('urllib.request.urlopen') as remote:
            checks=profile_checks(('vlm','igm'))
        self.assertTrue(all(r['ok'] for r in checks));remote.assert_not_called()
        self.assertNotIn(secret,json.dumps(checks))

    def test_conflicting_credentials_and_invalid_endpoint_are_denied(self):
        self.profile(api_key='FILE_FAKE_KEY',base_url='https://user:pass@invalid.example/v1')
        with patch.dict(os.environ,{'TEST_FUSION_KEY':'DIFFERENT_FAKE_KEY'},clear=True):
            checks=profile_checks()
        codes=[r['code'] for r in checks]
        self.assertIn('CREDENTIAL_AMBIGUOUS',codes);self.assertIn('CONFIG_ENDPOINT_INVALID',codes)
        self.assertNotIn('DIFFERENT_FAKE_KEY',json.dumps(checks))

    def test_project_dotenv_drives_text_and_vision_but_not_igm_or_other_profiles(self):
        from adjudicator import AdjudicatorClient
        from ls_common import load_config, resolve_vlm
        from 目标检测.cli.detect_sample import load_config_checked

        config_path = self.root / 'vlm_config.json'
        dot_env = self.root / '.env'
        secret = 'PROJECT_TEST_KEY'
        endpoint = 'https://project.invalid/v1'
        dot_env.write_text(f'VLM_BASE_URL={endpoint}\nVLM_MODEL="project-model"\nVLM_API_KEY={secret}\n',
                           encoding='utf-8-sig')
        self.profile(api_key='LEGACY_TEST_KEY', api_key_env='VLM_API_KEY')
        config = read_json(config_path)
        config['igm'].update(api_key='', api_key_env='IGM_API_KEY')
        write_json(config_path, config)
        custom_path = self.root / 'explicit.json'
        write_json(custom_path, config)

        with patch.object(paths, 'VLM_CONFIG_PATH', config_path), \
                patch.object(paths, 'PROJECT_ENV_PATH', dot_env), \
                patch('ls_common.CONFIG_PATH', config_path), \
                patch.dict(os.environ, {'VLM_API_KEY': 'WINDOWS_TEST_KEY'}, clear=True), \
                patch('urllib.request.urlopen') as remote:
            checks = profile_checks(('vlm', 'igm'))
            text = AdjudicatorClient(config_path)
            vision, vision_key = resolve_vlm(load_config())
            detection, detection_key = load_config_checked()
            custom = AdjudicatorClient(custom_path)
            self.assertEqual((text.base_url, text.model, text.api_key), (endpoint, 'project-model', secret))
            self.assertEqual((vision['base_url'], vision['model'], vision_key), (endpoint, 'project-model', secret))
            self.assertEqual((detection['vlm']['base_url'], detection['vlm']['model'], detection_key),
                             (endpoint, 'project-model', secret))
            self.assertEqual((custom.model, custom.api_key), ('unit-test', 'LEGACY_TEST_KEY'))
            self.assertEqual(load_config()['igm']['api_key'], '')
            self.assertEqual([row['name'] for row in checks if not row['ok']], ['igm凭据已提供'])
            self.assertNotIn(secret, json.dumps(checks))
            remote.assert_not_called()

    def test_igm_uses_project_endpoint_model_and_separate_key(self):
        from 图像分割.lib import igm_segment

        config_path = self.root / 'vlm_config.json'
        dot_env = self.root / '.env'
        self.profile(api_key_env='IGM_API_KEY')
        config = read_json(config_path)
        config['vlm']['api_key'] = 'FAKE_LEGACY_VLM_KEY'
        config['igm'] = {'api_key_env': 'IGM_API_KEY', 'max_retries': 1}
        write_json(config_path, config)
        igm_public = 'IGM_BASE_URL=https://image.invalid/v3\nIGM_MODEL=image-test\n'
        dot_env.write_text(igm_public + 'VLM_API_KEY=FAKE_VLM_KEY\nIGM_API_KEY=FAKE_IGM_KEY\n', encoding='utf-8')
        with patch.object(paths, 'VLM_CONFIG_PATH', config_path), \
                patch.object(paths, 'PROJECT_ENV_PATH', dot_env), \
                patch('ls_common.CONFIG_PATH', config_path), \
                patch.dict(os.environ, {'IGM_API_KEY': 'FAKE_SYSTEM_IGM_KEY'}, clear=True), \
                patch.object(igm_segment, 'stage'), \
                patch('urllib.request.urlopen', return_value=io.BytesIO(b'{"data":[{}]}')) as send:
            checks = profile_checks(('igm',))
            profile, key, source = igm_segment.load_igm_cfg()
            result, error = igm_segment.call_igm(profile, key, '', 'fixture', '1024x1024')
            self.assertTrue(all(row['ok'] for row in checks))
            self.assertNotIn(key, json.dumps(checks))
            self.assertEqual(source, '.env:IGM_API_KEY')
            self.assertEqual((result, error), ({'data': [{}]}, None))
            request = send.call_args.args[0]
            self.assertEqual(request.full_url, 'https://image.invalid/v3/images/generations')
            self.assertEqual(request.get_header('Authorization'), 'Bearer FAKE_IGM_KEY')
            self.assertEqual(json.loads(request.data)['model'], 'image-test')
            os.environ.pop('IGM_API_KEY')
            dot_env.write_text(igm_public + 'VLM_API_KEY=FAKE_VLM_KEY\n', encoding='utf-8')
            self.assertEqual(igm_segment.load_igm_cfg()[1:], ('', ''))
            self.assertIn('CREDENTIALS_MISSING', [row['code'] for row in profile_checks(('igm',))])

    def test_dotenv_redacts_logs_and_model_fingerprint_excludes_the_key(self):
        self.profile()
        config_path = self.root / 'vlm_config.json'
        dot_env = self.root / '.env'
        log_path = self.root / 'worker.log'
        with patch.object(paths, 'VLM_CONFIG_PATH', config_path), patch.object(paths, 'PROJECT_ENV_PATH', dot_env):
            dot_env.write_text('VLM_MODEL=first\nVLM_API_KEY=FAKE_OLD_KEY\n', encoding='utf-8')
            original = model_profile_hash(config_path)
            dot_env.write_text('VLM_MODEL=first\nVLM_API_KEY=FAKE_NEW_KEY\n'
                               'IGM_API_KEY=FAKE_IMAGE_KEY\nLANGSMITH_API_KEY=FAKE_TRACE_KEY\n', encoding='utf-8')
            self.assertEqual(original, model_profile_hash(config_path))
            with safe_log(log_path, {}) as log:
                log.write('response mentioned FAKE_NEW_KEY FAKE_IMAGE_KEY FAKE_TRACE_KEY')
            self.assertEqual(log_path.read_text(encoding='utf-8'), 'response mentioned [REDACTED] [REDACTED] [REDACTED]')
            dot_env.write_text('VLM_MODEL=second\nVLM_API_KEY=FAKE_NEW_KEY\n', encoding='utf-8')
            self.assertNotEqual(original, model_profile_hash(config_path))

    def test_yolo_signature_keeps_taxonomy_file_hash_when_dotenv_sets_vlm_model(self):
        self.profile()
        taxonomy = self.root / 'vlm_config.json'
        dot_env = self.root / '.env'
        dot_env.write_text('VLM_MODEL=project-model\n', encoding='utf-8')
        yolo = {'python': sys.executable}
        for key in ('weights', 'class_map', 'detector_config'):
            asset = self.root / key
            asset.write_text(key, encoding='utf-8')
            yolo[key] = str(asset)
        with patch.object(paths, 'VLM_CONFIG_PATH', taxonomy), patch.object(paths, 'PROJECT_ENV_PATH', dot_env):
            runtime = SimpleNamespace(sample_id='S01', simulation=False, images={},
                                      config_identity=model_profile_hash(taxonomy))
            session = WorkflowSession(runtime, self.root / 'workflow', {'yolo': yolo})
        self.assertNotEqual(runtime.config_identity, file_hash(taxonomy))
        self.assertEqual(session.yolo_signature['taxonomy_config'], file_hash(taxonomy))

    def test_offline_cpu_does_not_require_credentials(self):
        self.config['agent']['planner']='heuristic'
        self.assertTrue(planner_preflight(self.config)['ready'])

    def test_failed_preflight_never_starts_runtime_or_mcp(self):
        directory=self.root/'run';directory.mkdir()
        with patch('TCM_Fusion.lib.application.workflow_entry.from_task') as runtime:
            with self.assertRaises(IntegrationError) as failure:
                asyncio.run(execute_workflow(self.config,{},directory,routing={},start=time.perf_counter(),
                                            job={'status':'running'},status_path=directory/'job.json'))
        self.assertEqual(failure.exception.code,'CONFIG_MISSING');runtime.assert_not_called()
        self.assertFalse(read_json(directory/'agent_preflight.json')['ready'])
