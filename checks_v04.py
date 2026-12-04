"""Opt-in static resource probes and conservative diagnostic hints."""
import json
import re
from urllib.parse import urljoin, urlsplit

RESOURCE = re.compile(r'\.(css|m?js|woff2?|ttf|otf)$', re.I)
LIMITS = {'css': 150_000, 'js': 300_000, 'mjs': 300_000, 'woff': 150_000, 'woff2': 150_000, 'ttf': 150_000, 'otf': 150_000}
NOT_FOUND = re.compile(r'^(?:404(?:\s*[-:|–]\s*)?)?(?:page not found|not found|página no encontrada|pagina no encontrada|página inexistente)(?:\s*[-:|–].*)?$', re.I)


def resource_candidates(page, url, site, origin, normalize):
    for raw in page.resources:
        try:
            t = normalize(urljoin(urljoin(url, page.base) if page.base else url, raw))
            p = urlsplit(t)
            if origin(t) == site and not p.query and RESOURCE.search(p.path):
                yield t
        except ValueError:
            continue


def resource_size(result, url):
    ext = RESOURCE.search(urlsplit(url).path)[1].lower()
    h = result['headers']; n = h.get('content-length', '')
    mime = h.get('content-type', '').split(';')[0].strip().lower()
    valid = (mime == 'text/css' if ext == 'css' else mime in ('text/javascript', 'application/javascript', 'application/ecmascript', 'text/ecmascript') if ext in ('js','mjs') else mime.startswith('font/') or mime in ('application/font-woff','application/x-font-ttf','application/octet-stream'))
    if result['status'] != 200 or not n.isascii() or not n.isdigit() or len(n)>18 or not valid:
        return 'skip', f"HEAD HTTP {result['status']}; size unavailable or unexpected MIME: {mime or 'absent'}"
    limit=LIMITS[ext]
    return ('warn' if int(n)>limit else 'pass'), f'{n} declared bytes; threshold {limit}; {mime}; encoding: {h.get("content-encoding", "identity")} (HEAD)'


def semantic_hints(blocks, emit):
    # Intentionally not schema.org validation; only explicit recognized types.
    fields = {'Course': ('name','description','provider'), 'EducationalOrganization': ('name',), 'BreadcrumbList': ('itemListElement',), 'WebSite': ('name','url')}
    observed=[]
    def walk(v, depth=0):
        if depth>30: return
        if isinstance(v,list):
            for x in v: walk(x,depth+1)
        elif isinstance(v,dict):
            t=v.get('@type'); types=[t] if isinstance(t,str) else t if isinstance(t,list) else []
            for x in types:
                if isinstance(x,str):
                    x=x.removeprefix('https://schema.org/').removeprefix('http://schema.org/')
                    if x in fields:
                        missing=[k for k in fields[x] if v.get(k) in (None,'',[],{})]
                        if missing: observed.append(f'{x}: review {", ".join(missing)}')
            for k,x in v.items():
                if k!='@context' and isinstance(x,(dict,list)): walk(x,depth+1)
    for b in blocks:
        try: walk(json.loads(b))
        except (ValueError,RecursionError): continue
    if observed: emit('SEO','Structured data field hints','info','; '.join(observed[:20]),'Review relevant fields and Schema.org definitions manually; these hints are not validation or rich-result eligibility.')
