import csv
import json
import tempfile
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from audit import audit_site, finish, page_checks
from checks_v03 import sitemap_entries, security_checks
from reporting import render, write_report
from extras import comparison, lighthouse

class Handler(BaseHTTPRequestHandler):
    calls=[]
    def do_HEAD(self):
        self.calls.append(('HEAD',self.path)); self.send_response(200); self.send_header('Content-Type','image/png' if self.path.endswith('.png') else 'text/html'); self.send_header('Content-Length','700000' if self.path=='/big.png' else '100'); self.end_headers()
    def do_GET(self):
        self.calls.append(('GET',self.path)); base=f'http://127.0.0.1:{self.server.server_port}'
        def page(title,extra=''):
            return f'<html lang="es"><title>{title}</title><meta name="description" content="{title}"><h1>{title}</h1>{extra}</html>'
        paths={
            '/':(200,'text/html',page('Inicio','<a href="/linked">Link</a><img src="/big.png" alt="x"><img src="/small.png" alt="y"><script type="application/ld+json">{"@type":"Organization"}</script>')),
            '/linked':(200,'text/html',page('Enlace','<script type="application/ld+json">{oops</script>')),
            '/orphan':(200,'text/html',page('Otra página','<meta name="robots" content="noindex">')),
            '/robots.txt':(200,'text/plain','User-agent: *\nDisallow: /blocked\nSitemap: '+base+'/sitemap.xml'),
            '/sitemap.xml':(200,'application/xml',f'<sitemapindex><sitemap><loc>{base}/child.xml</loc></sitemap></sitemapindex>'),
            '/child.xml':(200,'application/xml','<urlset>'+''.join(f'<url><loc>{base}{p}</loc></url>' for p in ('/','/linked','/orphan','/gone','/blocked'))+'</urlset>')}
        code,typ,body=paths.get(self.path,(404,'text/plain','Missing'))
        self.send_response(code); self.send_header('Content-Type',typ); self.end_headers(); self.wfile.write(body.encode())
    def log_message(self,*args): pass

class V03Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server=ThreadingHTTPServer(('127.0.0.1',0),Handler); cls.thread=Thread(target=cls.server.serve_forever,daemon=True); cls.thread.start(); cls.url=f'http://127.0.0.1:{cls.server.server_port}/'
    @classmethod
    def tearDownClass(cls): cls.server.shutdown(); cls.server.server_close(); cls.thread.join()
    def setUp(self): Handler.calls.clear()
    def audit(self,pages=10,images=2): return audit_site(self.url,2,pages,0,images)
    def test_sitemap_expansion_and_budget(self):
        d=self.audit(2,0); self.assertEqual(d['coverage']['requests_attempted'],2); self.assertEqual(d['coverage']['sitemap_documents'],2); self.assertEqual(d['coverage']['sitemap_urls'],5); self.assertNotIn(('GET','/orphan'),Handler.calls)
    def test_sitemap_results(self):
        d=self.audit(); findings={c['url']:c for c in d['checks'] if c['name']=='Sitemap URL'}
        self.assertEqual(findings[self.url+'gone']['status'],'error'); self.assertEqual(findings[self.url+'blocked']['status'],'skip'); self.assertEqual(findings[self.url+'orphan']['status'],'warn'); self.assertIn('noindex',findings[self.url+'orphan']['detail']); self.assertNotIn(('GET','/blocked'),Handler.calls)
    def test_orphan_candidate(self):
        d=self.audit(); self.assertTrue(any(c['name']=='Potential orphan' and c['url']==self.url+'orphan' and c['status']=='warn' for c in d['checks']))
    def test_image_probes(self):
        d=self.audit(); self.assertEqual(d['coverage']['image_probes'],2); self.assertEqual(d['scores']['Performance']['score'],75); self.assertNotIn(('GET','/big.png'),Handler.calls)
    def test_jsonld(self):
        d=self.audit(); checks=[c for c in d['checks'] if c['name']=='JSON-LD']; self.assertTrue(any(c['status']=='warn' for c in checks)); self.assertTrue(any(c['status']=='pass' and 'Organization' in c['detail'] for c in checks))
    def test_security(self):
        rows=[]; security_checks('https://example.com/',{'strict-transport-security':'max-age=0','content-security-policy':"frame-ancestors 'none'",'x-content-type-options':'nosniff'},lambda *a:rows.append(a)); states={a[1]:a[2] for a in rows}; self.assertEqual(states['strict-transport-security'],'warn'); self.assertEqual(states['Framing protection'],'pass'); self.assertEqual(states['x-content-type-options'],'pass'); self.assertEqual(states['permissions-policy'],'info')
    def test_weights_repeat(self):
        a={'category':'Security','name':'TLS certificate','status':'error'}; b={'category':'Security','name':'content-security-policy','status':'pass'}; one=finish({'checks':[a,b]}); many=finish({'checks':[a]+[b]*100}); self.assertEqual(one['overall_score'],many['overall_score']); self.assertEqual(one['overall_score'],33)
    def test_sitemap_dtd(self):
        with self.assertRaises(ValueError): sitemap_entries({'status':200,'truncated':False,'headers':{},'body':'<!DOCTYPE a [<!ENTITY x "x">]><urlset/>'})
    def test_group_spanish(self):
        d=self.audit(); d['language']='es'; d['checks'][0]['detail']='<script>bad</script>'; html=render(d); self.assertIn('Hallazgos prioritarios',html); self.assertIn('lang="es"',html); self.assertIn('<details',html); self.assertNotIn('<script>',html); self.assertIn('&lt;script&gt;',html)
    def test_csv_injection(self):
        d={'checks':[{'name':'=1+1','detail':'  +HYPERLINK("x")'}]}
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'a.csv'; write_report(p,d)
            with p.open(encoding='utf-8-sig',newline='') as f: r=next(csv.DictReader(f))
            self.assertEqual(r['name'],"'=1+1"); self.assertTrue(r['detail'].startswith("'"))
            with self.assertRaises(FileExistsError): write_report(p,d)
    def test_comparison(self):
        d=self.audit(); old=json.loads(json.dumps(d)); c=comparison(d,old); self.assertEqual(c['score_delta'],0); self.assertTrue(c['repeated_findings']); old['score_model']='old'; self.assertIsNone(comparison(d,old)['score_delta']); old['target']='https://other.example/'
        with self.assertRaises(ValueError): comparison(d,old)
    def test_lighthouse(self):
        d=self.audit(1,0); report={'finalDisplayedUrl':self.url,'categories':{'performance':{'score':.9}},'audits':{'largest-contentful-paint':{'numericValue':1250,'numericUnit':'millisecond'}}}; l=lighthouse(d,report); self.assertEqual(l['performance_score'],90); self.assertEqual(l['lab_metrics']['largest-contentful-paint']['value'],1250); self.assertNotIn('interaction-to-next-paint',l['lab_metrics']); report['finalDisplayedUrl']='https://other.example/'
        with self.assertRaises(ValueError): lighthouse(d,report)

if __name__=='__main__': unittest.main()
