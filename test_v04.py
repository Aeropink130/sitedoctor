import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from audit import audit_site, page_checks
from checks_v04 import resource_size, semantic_hints
from extras import lighthouse
from lighthouse_runner import run_lighthouse, cli_path
from reporting import render

class ResourceHandler(BaseHTTPRequestHandler):
    calls=[]
    def do_HEAD(self):
        self.calls.append(('HEAD',self.path)); self.send_response(200); self.send_header('Content-Type','application/javascript' if self.path.endswith('.js') else 'text/html'); self.send_header('Content-Length','400000'); self.end_headers()
    def do_GET(self):
        self.calls.append(('GET',self.path)); body={'/':'<html lang="es"><title>Inicio</title><meta name="description" content="Inicio"><h1>Inicio</h1><a href="/missing">Missing</a><script src="/main.js"></script><script src="/blocked.js"></script><script src="https://other.invalid/remote.js"></script><script src="/query.js?v=1"></script></html>','/missing':'<html lang="es"><title>404 - Página no encontrada</title><h1>404</h1></html>','/robots.txt':'User-agent: *\nDisallow: /blocked.js','/sitemap.xml':'missing'}.get(self.path,'missing')
        self.send_response(404 if body=='missing' else 200); self.send_header('Content-Type','text/plain' if self.path=='/robots.txt' else 'text/html'); self.end_headers(); self.wfile.write(body.encode())
    def log_message(self,*args): pass

class V04Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server=ThreadingHTTPServer(('127.0.0.1',0),ResourceHandler); cls.thread=Thread(target=cls.server.serve_forever,daemon=True); cls.thread.start(); cls.url=f'http://127.0.0.1:{cls.server.server_port}/'
    @classmethod
    def tearDownClass(cls): cls.server.shutdown(); cls.server.server_close(); cls.thread.join()
    def setUp(self): ResourceHandler.calls.clear()
    def test_resources_and_soft404(self):
        d=audit_site(self.url,2,2,0,resources=5); self.assertEqual(d['coverage']['resource_probes'],1); self.assertIn(('HEAD','/main.js'),ResourceHandler.calls); self.assertNotIn(('GET','/main.js'),ResourceHandler.calls); self.assertNotIn(('HEAD','/blocked.js'),ResourceHandler.calls); self.assertNotIn(('HEAD','/query.js?v=1'),ResourceHandler.calls)
        self.assertTrue(any(c['name']=='Resource declared size' and c['status']=='warn' for c in d['checks'])); self.assertTrue(any(c['name']=='Possible soft 404' and c['status']=='warn' for c in d['checks'])); self.assertEqual(d['score_model'],'weighted-rules-v3')
    def test_resource_opt_in(self):
        d=audit_site(self.url,2,1,0); self.assertNotIn(('HEAD','/main.js'),ResourceHandler.calls); self.assertIsNone(d['scores']['Performance']['score'])
    def test_mime(self):
        self.assertEqual(resource_size({'status':200,'headers':{'content-length':'999999','content-type':'text/html'}},self.url+'main.js')[0],'skip')
    def test_semantic_hint_info(self):
        r=[]; semantic_hints(['{"@type":"Course","name":"A"}'],lambda *a:r.append(a)); self.assertEqual(r[0][2],'info'); self.assertIn('provider',r[0][3]); self.assertIn('description',r[0][3])
    def test_report_summary_filters_and_failure(self):
        d=audit_site(self.url,2,2,0,resources=1); d['language']='es'; d['lighthouse_error']='<script>test</script>'; h=render(d); self.assertIn('Resumen ejecutivo',h); self.assertIn('Próximos pasos',h); self.assertIn('data-category="performance"',h); self.assertIn('data-state="warn"',h); self.assertIn('id="cat"',h); self.assertIn('id="state"',h); self.assertNotIn('<script>',h); self.assertIn('se conserva la auditoría estática',h)
    def test_lighthouse_reject_runtime_error(self):
        with self.assertRaises(ValueError): lighthouse({'target':self.url},{'finalUrl':self.url,'runtimeError':{'code':'FAIL'},'categories':{},'audits':{}})
    def test_cli_missing(self):
        with self.assertRaises(ValueError): cli_path('/missing/path/lighthouse.cmd')
    def test_lighthouse_launch_contract(self):
        with tempfile.TemporaryDirectory() as td:
            entry=Path(td)/'index.js'; entry.write_text('test')
            def fake(args,**kw):
                self.assertEqual(args[0],'node'); self.assertIn('--preset=desktop',args); self.assertIn('--no-enable-error-reporting',args); self.assertNotIn('--no-sandbox',args); self.assertNotIn('shell',kw)
                out=next(a.split('=',1)[1] for a in args if a.startswith('--output-path=')); Path(out).write_text(json.dumps({'finalUrl':self.url,'categories':{'performance':{'score':.85}},'audits':{},'configSettings':{'formFactor':'desktop'}})); return unittest.mock.Mock(wait=lambda timeout:0)
            with patch('lighthouse_runner.shutil.which',return_value='node'),patch('lighthouse_runner.subprocess.Popen',side_effect=fake):
                result=run_lighthouse({'target':self.url,'final_url':self.url},'desktop',30,str(entry)); self.assertEqual(result['performance_score'],85); self.assertEqual(result['device'],'desktop'); self.assertEqual(result['source'],'local_cli')
    def test_missing_node(self):
        with patch('lighthouse_runner.shutil.which',return_value=None):
            with self.assertRaisesRegex(ValueError,'Node.js'): run_lighthouse({'target':self.url,'final_url':self.url})

if __name__=='__main__': unittest.main()
