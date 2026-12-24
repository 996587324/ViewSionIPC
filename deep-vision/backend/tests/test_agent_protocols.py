"""本地 HTTP 服务验证真实协议序列化、密钥边界、草稿测试和模型发现。"""
import base64
import io
import json
import threading
import unittest
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch
from PIL import Image
from core.agent_protocols import urls, generate, list_models, request_json
from core.vision_agents import call_model, provider_config, CONFIG_KEY
from core import store
from tests import test_vision_agents as fixtures


@contextmanager
def upstream(reply):
    requests = []
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass
        def handle_request(self):
            raw = self.rfile.read(int(self.headers.get('Content-Length', '0')))
            item = {'path': self.path, 'method': self.command, 'headers': dict(self.headers),
                    'body': json.loads(raw) if raw else None}
            requests.append(item)
            status, body, headers = reply(item)
            self.send_response(status)
            for key, value in headers.items(): self.send_header(key, value)
            self.end_headers()
            self.wfile.write(json.dumps(body).encode())
        do_GET = handle_request
        do_POST = handle_request
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    try:
        yield f'http://127.0.0.1:{server.server_port}', requests
    finally:
        server.shutdown(); server.server_close(); worker.join()


class ProtocolTests(unittest.TestCase):
    def test_base_paths_full_paths_and_gateway_prefix(self):
        for base in ('https://example.com/api/v1', 'https://example.com/api/v1/',
                     'https://example.com/api/v1/chat/completions'):
            self.assertEqual(urls({'endpoint':base})['inference_url'], 'https://example.com/api/v1/chat/completions')
            self.assertEqual(urls({'endpoint':base})['models_url'], 'https://example.com/api/v1/models')
        self.assertEqual(urls({'protocol':'openai_responses','endpoint':'https://example.com'})['inference_url'],'https://example.com/v1/responses')
        self.assertEqual(urls({'protocol':'anthropic','endpoint':'https://example.com/v1/messages'})['models_url'],'https://example.com/v1/models')
        self.assertEqual(urls({'protocol':'ollama','endpoint':'http://localhost:11434'})['models_url'],'http://localhost:11434/api/tags')
        for address in ('file:///test', 'https://u:p@example.com', 'https://example.com?key=secret'):
            with self.assertRaises(ValueError): urls({'endpoint':address})

    def test_each_protocol_sends_images_and_decodes_its_response(self):
        replies = {'openai_chat': {'choices':[{'message':{'content':'done'}}]},
                   'openai_responses': {'output':[{'type':'reasoning'},{'type':'message','content':[{'type':'output_text','text':'done'}]}]},
                   'anthropic': {'content':[{'type':'text','text':'done'}]},
                   'ollama': {'message':{'content':'done'}}}
        for protocol, response in replies.items():
            with self.subTest(protocol=protocol), upstream(lambda _: (200,response,{})) as (base, requests):
                config={'endpoint':base,'protocol':protocol,'api_key':'fake-secret'}
                self.assertEqual(generate(config,'vision','prompt',['image-base64']),'done')
                request=requests[0]
                self.assertFalse(request['body']['stream'])
                self.assertIn('image-base64', json.dumps(request['body']))
                if protocol=='anthropic':
                    self.assertEqual(request['headers']['X-Api-Key'],'fake-secret')
                    self.assertEqual(request['headers']['Anthropic-Version'],'2023-06-01')
                    self.assertNotIn('Authorization',request['headers'])
                else:
                    self.assertEqual(request['headers']['Authorization'],'Bearer fake-secret')
                self.assertEqual(request['path'],urls(config)['inference_url'].removeprefix(base))

    def test_model_list_pagination_and_ollama_names(self):
        def reply(item):
            return (200, {'data':[{'id':'second','display_name':'第二个'}], 'has_more':False}, {}) if '?' in item['path'] else (
                200, {'data':[{'id':'first'},{'id':'first'}], 'has_more':True,'last_id':'first'}, {})
        with upstream(reply) as (base, requests):
            models=list_models({'endpoint':base,'protocol':'anthropic'})['models']
            self.assertEqual([m['id'] for m in models],['first','second'])
            self.assertIn('after_id=first',requests[1]['path'])
        with upstream(lambda _: (200,{'models':[{'name':'vision:latest'}]},{})) as (base, requests):
            self.assertEqual(list_models({'endpoint':base,'protocol':'ollama'})['models'][0]['id'],'vision:latest')
            self.assertEqual(requests[0]['path'],'/api/tags')

    def test_errors_never_expose_upstream_body_and_redirect_is_not_followed(self):
        with upstream(lambda _: (401, {'error':'secret-and-private-prompt'}, {})) as (base, _):
            with self.assertRaisesRegex(ValueError,'HTTP 401') as failure: request_json({},base)
            self.assertNotIn('secret-and-private-prompt',str(failure.exception))
        with upstream(lambda _: (302,{}, {'Location':'https://not-contacted.example'})) as (base, requests):
            with self.assertRaisesRegex(ValueError,'HTTP 302'): request_json({'api_key':'fake-secret'},base)
            self.assertEqual(len(requests),1)


class ProviderApiTests(unittest.TestCase):
    setUp = fixtures.AgentTests.setUp

    def test_draft_models_keep_secret_server_side_and_do_not_save(self):
        with upstream(lambda _: (200,{'data':[{'id':'vision-model'}]},{})) as (base, requests):
            saved={'enabled':True,'endpoint':base+'/v1','api_key':'fake-secret','annotation_model':'original'}
            self.assertEqual(self.client.put('/agents/provider',json=saved).status_code,200)
            result=self.client.post('/agents/provider/models',json={'endpoint':base+'/v1/chat/completions'})
            self.assertEqual(result.status_code,200,result.text)
            self.assertNotIn('fake-secret',result.text)
            self.assertEqual(requests[0]['headers']['Authorization'],'Bearer fake-secret')
            self.assertEqual(provider_config()['endpoint'],base+'/v1')
            blocked=self.client.post('/agents/provider/models',json={'endpoint':'https://other.example/v1'})
            self.assertEqual(blocked.status_code,422)
            self.assertEqual(len(requests),1)
            self.assertEqual(self.client.post('/agents/provider/models',json={},headers={'x-permissions':'VisionAnnotate'}).status_code,403)

    def test_visual_test_uses_image_not_business_asset_and_checks_pixels(self):
        response={'choices':[{'message':{'content':'123456'}}]}
        with upstream(lambda _: (200,response,{})) as (base, requests), patch('secrets.randbelow',return_value=23456):
            payload={'agent':'annotation','provider':{'endpoint':base,'annotation_model':'vision'}}
            result=self.client.post('/agents/provider/test',json=payload)
            self.assertEqual(result.status_code,200,result.text)
            content=requests[0]['body']['messages'][1]['content']
            self.assertNotIn('123456',content[0]['text'])
            encoded=content[1]['image_url']['url']
            with Image.open(io.BytesIO(base64.b64decode(encoded.split(',')[1]))) as image:
                self.assertEqual(image.size,(300,100))
            self.assertFalse(provider_config()['enabled'])
            response['choices'][0]['message']['content']='我不支持图片'
            self.assertEqual(self.client.post('/agents/provider/test',json=payload).status_code,422)

    def test_pending_job_cannot_silently_switch_protocol(self):
        store.save_resource(CONFIG_KEY,'vision_agent_provider',{'enabled':True,'endpoint':'https://example.com/v1','annotation_model':'vision','protocol':'openai_responses'})
        with self.assertRaisesRegex(ValueError,'协议或模型已变化'):
            call_model('annotation','prompt',expected_provider={'endpoint':'https://example.com/v1','model':'vision'})
