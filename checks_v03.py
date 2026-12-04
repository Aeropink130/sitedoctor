"""Additional bounded checks; no external services or active vulnerability probes."""
import json
import re
from collections import defaultdict
from urllib.parse import urlsplit, urljoin
import xml.etree.ElementTree as ET

CATEGORY_WEIGHTS = {'Availability': 15, 'SEO': 20, 'Indexability': 20, 'Performance': 10, 'Accessibility': 10, 'Security': 15, 'Social': 2, 'Links': 8}
RULE_WEIGHTS = {'HTTP response': 4, 'Initial HTTP request': 4, 'System DNS': 3, 'TLS certificate': 4, 'HTTP to HTTPS': 3, 'Index directives': 3, 'Sitemap URL': 3, 'Internal link': 3, 'Canonical': 2, 'Sitemap': 2, 'HTML coverage': 3, 'Mixed content references': 3, 'strict-transport-security': 2, 'content-security-policy': 2, 'Framing protection': 2}


def security_checks(url, headers, emit):
    https = urlsplit(url).scheme == 'https'
    if https:
        hsts = headers.get('strict-transport-security', '')
        age = re.search(r'(?:^|;)\s*max-age\s*=\s*(\d+)\s*(?:;|$)', hsts, re.I)
        emit('Security','strict-transport-security','pass' if age and age[1].lstrip('0') else 'warn',hsts or 'Not present','Consider HSTS only after confirming HTTPS works for the intended hosts; start with a short max-age.')
    csp = headers.get('content-security-policy','')
    emit('Security','content-security-policy','pass' if csp.strip() else 'warn',csp or 'Not present','Review a compatible CSP; test in report-only mode before enforcement. Presence does not establish effectiveness.')
    nosniff = headers.get('x-content-type-options','')
    emit('Security','x-content-type-options','pass' if nosniff.strip().lower()=='nosniff' else 'warn',nosniff or 'Not present','Set X-Content-Type-Options: nosniff after checking MIME types.')
    ref = headers.get('referrer-policy','')
    emit('Security','referrer-policy','warn' if ref.split(',')[-1].strip().lower()=='unsafe-url' else 'info',ref or 'Not present; modern browsers generally default to strict-origin-when-cross-origin','Review referrer disclosure and choose an explicit policy if needed.')
    perm = headers.get('permissions-policy','')
    emit('Security','permissions-policy','info',perm or 'Not present','Restrict browser features only when appropriate for the application.')
    xfo = headers.get('x-frame-options','')
    ancestors = re.search(r'(?:^|;)\s*frame-ancestors\s+([^;]+)',csp,re.I)
    protected = bool(ancestors and ancestors[1].strip().lower() in ("'none'", "'self'")) or (not ancestors and xfo.strip().upper() in ('DENY','SAMEORIGIN'))
    emit('Security','Framing protection','pass' if protected else 'info' if ancestors else 'warn',f'X-Frame-Options: {xfo or "absent"}; frame-ancestors: {ancestors[1] if ancestors else "absent"}','If the page should not be embedded, use CSP frame-ancestors or X-Frame-Options; allow intended embedding explicitly.')


def structured_data(blocks, emit):
    if not blocks:
        emit('SEO','JSON-LD','info','No JSON-LD found','Consider relevant structured data; absence is not necessarily an SEO problem.'); return
    types=set(); invalid=0; objects=0
    def walk(v, depth=0):
        nonlocal objects
        if depth>30: raise ValueError('JSON-LD nesting limit')
        if isinstance(v,list):
            for item in v: walk(item,depth+1)
        elif isinstance(v,dict):
            objects+=1
            t=v.get('@type',[]); types.update(x for x in ([t] if isinstance(t,str) else t if isinstance(t,list) else []) if isinstance(x,str))
            for k,x in v.items():
                if k!='@context' and isinstance(x,(dict,list)): walk(x,depth+1)
    for b in blocks:
        try:
            v=json.loads(b)
            if not isinstance(v,(list,dict)): raise ValueError('Expected object or array')
            walk(v)
        except (ValueError,RecursionError): invalid+=1
    emit('SEO','JSON-LD','warn' if invalid else 'pass',f'{len(blocks)} blocks; {invalid} invalid; {objects} objects; types: {sorted(types)[:40]}','Check JSON-LD syntax and relevant schema requirements; rich-result eligibility is not verified.')


def sitemap_entries(result):
    if result['status']!=200 or result['truncated'] or result['headers'].get('content-encoding','identity').lower() not in ('','identity'):
        raise ValueError('Sitemap unavailable, truncated or compressed')
    body=result['body']
    if re.search(r'<!\s*(DOCTYPE|ENTITY)',body,re.I): raise ValueError('DTD/entity declarations rejected')
    root=ET.fromstring(body)
    tag=lambda e:e.tag.rsplit('}',1)[-1]
    kind=tag(root)
    if kind not in ('urlset','sitemapindex'): raise ValueError('Unexpected sitemap root')
    child='url' if kind=='urlset' else 'sitemap'
    locs=[]
    for e in root:
        if tag(e)==child:
            locs.extend((x.text or '').strip() for x in e if tag(x)=='loc')
    return kind,locs


def image_candidates(page,url,site,origin,normalize):
    for a in page.images:
        if not a.get('src'): continue
        try:
            t=normalize(urljoin(urljoin(url,page.base) if page.base else url,a['src']))
            if origin(t)==site and not urlsplit(t).query and re.search(r'\.(?:png|jpe?g|webp|gif|avif|svg|ico)$',urlsplit(t).path,re.I): yield t
        except ValueError: continue
