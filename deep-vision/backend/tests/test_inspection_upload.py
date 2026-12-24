import json
import os
import socket
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException
from core import inspection_upload as iot, store


class ScanUploadTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        env = patch.dict(os.environ, DATABASE_PATH=os.path.join(folder.name, 'qa.db'))
        env.start()
        self.addCleanup(env.stop)
        self.request = SimpleNamespace(state=SimpleNamespace(user={'username': 'operator'}))
        self.owner = iot.owner_key(self.request)
        self.output = dict(recipe=dict(id='r', name='接线', version=1), model=dict(name='V8'),
                           duration_ms=42, verdict='NG', label_checks=[dict(label='IPM1-U1', verdict='NG', reason='缺失')])
        self.cfg = iot.Config(enabled=True, host='127.0.0.1', tenantMark='factory',
                             modelMark='pcb', deviceMark='station1', token='demo')

    def test_default_ports(self):
        self.cfg.host = 'iot.example.com'
        for tls, scheme, port in [(False, 'http', 80), (True, 'https', 443)]:
            self.cfg.tls = tls
            self.cfg.port = port
            iot.configure(self.cfg)
            previous = iot.target(self.cfg)
            public = iot.read_config()
            public['port'] = None
            iot.configure(iot.Config(**public))
            saved = iot.config()
            self.assertIsNone(saved.port)
            self.assertEqual(saved.token, 'demo')
            self.assertEqual(iot.target(saved), previous)
            with patch.object(iot.requests, 'post') as post:
                post.return_value.status_code = 200
                self.assertEqual(iot.send(saved, '{}'), '')
                self.assertEqual(post.call_args.args[0],
                                 f'{scheme}://iot.example.com/transport/v2/factory/pcb/station1/telemetry')
        self.assertEqual(iot.Config(protocol='mqtt').effective_port, 1883)
        self.assertEqual(iot.Config(protocol='mqtt', tls=True).effective_port, 8883)

    def test_optional_token(self):
        self.cfg.token = ' '
        self.assertFalse(iot.configure(self.cfg)['hasToken'])
        with patch.object(iot.requests, 'post') as post:
            post.return_value.status_code = 200
            post.return_value.json.return_value = {'success': False, 'code': -1}
            self.assertIn('success=false', iot.send(iot.config(), '{}'))
            self.assertNotIn('Token', post.call_args.kwargs['headers'])
            self.cfg.token = 'demo'
            public = iot.configure(self.cfg)
            self.assertTrue(public['hasToken'])
            cleared = iot.configure(iot.Config(**public, clearToken=True))
            self.assertFalse(cleared['hasToken'])
            post.return_value.json.side_effect = ValueError()
            self.assertEqual(iot.send(iot.config(), '{}'), '')
            self.assertNotIn('Token', post.call_args.kwargs['headers'])
            self.cfg.successCode = '200'
            self.assertTrue(iot.send(self.cfg, '{}'))

    def test_photo_scanner(self):
        cfg = iot.Config(**{**self.cfg.model_dump(), 'scanner': 'photo'})
        self.assertEqual(iot.configure(cfg)['scanner'], 'photo')
        iot.prepare(self.owner, self.output)
        self.assertEqual(self.output['upload']['scanner'], 'photo')

    def test_timestamp(self):
        payload = dict(timestamp='2020-12-28T18:48:10.281999+08:00', checks=[])
        data = iot.report(payload, '0012', {'timestamp': 'ts'})['dataList'][0]['data']
        self.assertEqual(data['ts'], '2020-12-28T10:48:10.281Z')
        self.assertEqual(iot.telemetry_timestamp('2020-12-28T10:48:10Z'), '2020-12-28T10:48:10.000Z')

    def test_queue(self):
        received = []

        class Receiver(BaseHTTPRequestHandler):
            def do_POST(self):
                received.append((self.path, self.headers['Token'], json.loads(self.rfile.read(int(self.headers['Content-Length'])))))
                self.send_response(503 if len(received) < 3 else 200)
                self.end_headers()

        with HTTPServer(('127.0.0.1', 0), Receiver) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            self.cfg.port = server.server_port
            self.cfg.fields = {'IPM1_U1': 'ds201'}
            self.assertNotIn('token', iot.configure(self.cfg))
            iot.prepare(self.owner, self.output)
            identity = self.output['upload']['id']
            for _ in range(2):
                iot.bind(identity, iot.Scan(barcode='0012'), self.request)
            with self.assertRaises(HTTPException):
                iot.bind(identity, iot.Scan(barcode='0013'), self.request)
            with store.connection() as db:
                legacy = json.loads(db.execute('SELECT payload FROM inspection_uploads').fetchone()[0])
                created = '2020-12-28T10:48:10.281999+00:00'
                legacy['dataList'][0]['data']['timestamp'] = created
                db.execute('UPDATE inspection_uploads SET payload=?,created=?', (json.dumps(legacy), created))
            for state in ['retry', 'queued', 'sent']:
                self.assertTrue(iot.dispatch())
                self.assertEqual(iot.status(identity, self.request)['state'], state)
                self.assertFalse(iot.dispatch())
                with store.connection() as db:
                    db.execute('UPDATE inspection_uploads SET due=0')
            server.shutdown()
        attempts = iot.attempts(self.request, '0012')
        self.assertEqual(len(attempts), 3)
        self.assertEqual([item['status_code'] for item in attempts], [200, 503, 503])
        self.assertEqual(json.loads(attempts[0]['request'])['dataList'][0]['data']['SN'], '0012')
        self.assertTrue(attempts[0]['address'].endswith('/transport/v2/factory/pcb/station1/telemetry'))
        self.assertEqual(iot.attempts(self.request, 'other'), [])
        trace = iot.trace(self.request, barcode='012', station='station1')
        self.assertEqual(trace['total'], 3)
        self.assertEqual(trace['items'][0]['station'], 'station1')
        self.assertEqual(iot.trace(self.request, station='other')['total'], 0)
        self.assertEqual(iot.trace(self.request, start='2100-01-01T00:00:00Z')['total'], 0)
        self.assertEqual(iot.trace(self.request, barcode='%')['total'], 0)
        with self.assertRaises(HTTPException):
            iot.trace(self.request, page_size=100)
        self.assertEqual(len(received), 3)
        self.assertEqual(received[0], received[-1])
        path, token, body = received[0]
        self.assertEqual(body['dataList'][0]['data']['timestamp'], '2020-12-28T10:48:10.281Z')
        self.assertEqual(json.loads(attempts[0]['request']), body)
        self.assertEqual((path, token), ('/transport/v2/factory/pcb/station1/telemetry', 'demo'))
        data = body['dataList'][0]['data']
        self.assertEqual((data['SN'], data['Result'], data['ds201']), ('0012', 'NG', 'NG'))

    def test_mqtt_review(self):
        packets = []

        def packet(stream):
            header = stream.read(1)
            size, factor = 0, 1
            while True:
                value = stream.read(1)[0]
                size += (value & 127) * factor
                factor *= 128
                if value < 128:
                    return header, stream.read(size)

        def broker():
            with listener.accept()[0] as conn, conn.makefile('rb') as stream:
                conn.settimeout(5)
                packet(stream)
                conn.sendall(bytes([32, 2, 0, 0]))
                header, body = packet(stream)
                end = 2 + int.from_bytes(body[:2], 'big')
                packets.append((header[0], body[2:end].decode(), json.loads(body[end+2:])))
                conn.sendall(bytes([64, 2]) + body[end:end+2])
                packet(stream)

        with socket.socket() as listener:
            listener.bind(('127.0.0.1', 0))
            listener.listen()
            threading.Thread(target=broker, daemon=True).start()
            self.cfg.port = listener.getsockname()[1]
            self.cfg.protocol = 'mqtt'
            iot.configure(self.cfg)
            self.output['ai_review'] = dict(status='pending', ticket='ticket')
            iot.prepare(self.owner, self.output)
            self.assertNotIn('upload', self.output)
            final = dict(verdict='OK', ai_review=dict(status='confirmed'), label_checks=[dict(label='IPM1-U1',verdict='OK')])
            iot.finalize_review(self.owner, 'ticket', final)
            identity = final['upload']['id']
            iot.bind(identity, iot.Scan(barcode='ABC'), self.request)
            iot.dispatch()
            self.assertEqual(iot.status(identity, self.request)['state'], 'sent')
        header, topic, body = packets[0]
        self.assertEqual((header, topic), (50, 'v2/factory/pcb/station1/telemetry'))
        self.assertEqual(body['dataList'][0]['data']['Result'], 'OK')
        self.assertRegex(body['dataList'][0]['data']['timestamp'], r'^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z$')
