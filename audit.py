"""Bounded technical audit. Static HTML only; no ranking or compliance claims."""
from collections import Counter, deque, defaultdict
from datetime import datetime, timezone
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit, unquote
from urllib.robotparser import RobotFileParser
import re
from checks_v03 import CATEGORY_WEIGHTS, RULE_WEIGHTS, security_checks, structured_data, sitemap_entries, image_candidates
from checks_v04 import resource_candidates, RESOURCE, semantic_hints, NOT_FOUND
from resource_probe import Budget, probe as probe_asset
import socket
import time
import xml.etree.ElementTree as ET
from sitedoctor import VERSION, fetch, normalize, origin, tls_check

CATEGORIES = ('Availability', 'SEO', 'Indexability', 'Performance', 'Accessibility', 'Security', 'Social', 'Links')
AGENT = 'Aeropink-SiteDoctor'
UNSAFE = re.compile(r'(^|/)(logout|log-out|signout|sign-out|delete|remove|unsubscribe|checkout|cart|admin|wp-admin|login|reset|action|api)(/|$)', re.I)
ASSET = re.compile(r'\.(pdf|zip|gz|exe|msi|png|jpe?g|gif|webp|svg|mp[34]|css|js|woff2?|ico|xml|txt)$', re.I)
LIMITATIONS = [
    'Optional local Lighthouse separately renders one page, executes JavaScript and loads external resources; lab results are excluded from the SiteDoctor score.',
    'Static HTML sample only (512 KiB per response); JavaScript and browser rendering are not evaluated.',
    'Scores are weighted SiteDoctor heuristics; repeated findings are averaged by rule before category weighting. Coverage is separate. Not Google rankings, Lighthouse scores, security certification or WCAG compliance.',
    'Timing measures sampled HTTP transfer, not Core Web Vitals. Optional asset sizes use identity HEAD, Range and bounded GET. Thresholds are heuristics; declared lengths are not independently verified. Performance score covers only evaluated static asset sizes. Fallback body reads share 8 MiB, excluding browser, HTTP buffering and other requests.',
    'Crawler visits a limited number of same-origin, query-free links and sitemap URLs; up to four sitemap documents, 1000 entries; no external-link checks, authentication or form submission.',
    'Robots checks use Python robotparser (limited wildcard/group semantics); no search-engine index confirmation. Robots rules govern optional crawling only, not the user-supplied initial URL.',
    'GET requests can have side effects on unsafe endpoints. Use only on authorized public sites. Reports may contain sensitive URLs/headers/IPs; review before sharing.',
    'Timeout is per socket operation; DNS and slow responses may exceed it. No whole-run deadline. No telemetry; target requests are necessary.',
    'JSON-LD syntax and selected field hints only, not schema validation; soft 404 titles are heuristic; orphan candidates depend on sampled static links. Sitemap checks do not establish Google index status. Security findings are configuration hints, not vulnerability tests.',
]

class AuditPage(HTMLParser):
    def __init__(self, body):
        super().__init__(convert_charrefs=True)
        self.titles=[]; self.title=False; self.meta=defaultdict(list); self.lang=''; self.headings=[]
        self.canonicals=[]; self.alternates=[]; self.links=[]; self.images=[]; self.resources=[]; self.base=None
        self.controls=[]; self.labels=set(); self.label_depth=0; self.jsonld=[]; self.in_jsonld=False
        self.feed(body); self.close()
    def handle_starttag(self, tag, attrs):
        a={k: v if v is not None else '' for k,v in attrs}
        if tag=='title': self.title=True; self.titles.append('')
        if tag=='script' and a.get('type','').split(';')[0].strip().lower()=='application/ld+json': self.in_jsonld=True; self.jsonld.append('')
        if tag=='html': self.lang=a.get('lang','')
        if re.fullmatch(r'h[1-6]',tag): self.headings.append(int(tag[1]))
        if tag=='meta':
            name=(a.get('name') or a.get('property') or '').lower()
            if name: self.meta[name].append(a.get('content',''))
        if tag=='base' and self.base is None: self.base=a.get('href')
        if tag=='link':
            rel=a.get('rel','').lower().split()
            if 'canonical' in rel: self.canonicals.append(a.get('href',''))
            if 'alternate' in rel and 'hreflang' in a: self.alternates.append((a['hreflang'],a.get('href','')))
            if 'stylesheet' in rel and a.get('href'): self.resources.append(a['href'])
        if tag=='a' and a.get('href'): self.links.append(a['href'])
        if tag=='img': self.images.append(a)
        if tag in ('img','script','iframe','audio','video','source','embed') and a.get('src'): self.resources.append(a['src'])
        if tag=='label':
            self.label_depth+=1
            if a.get('for'): self.labels.add(a['for'])
        if tag in ('input','textarea','select') and a.get('type','').lower() not in ('hidden','submit','button','reset','image'):
            self.controls.append((a,self.label_depth>0))
    def handle_endtag(self,tag):
        if tag=='title': self.title=False
        if tag=='script': self.in_jsonld=False
        if tag=='label': self.label_depth=max(0,self.label_depth-1)
    def handle_data(self,data):
        if self.title and self.titles: self.titles[-1]+=data
        if self.in_jsonld: self.jsonld[-1]+=data


def clean(s): return ' '.join(s.split())

def finding(rows, category, name, status, detail, advice='', url=''):
    rows.append(dict(category=category,name=name,status=status,detail=str(detail),advice=advice,url=url))

def safe_path(path):
    # Decode escaped path segments before filtering typical state-changing routes.
    # This is a heuristic, not a guarantee of side-effect-free GETs.
    for _ in range(3):
        decoded=unquote(path)
        if decoded==path: break
        path=decoded
    return not UNSAFE.search(path.replace("\\", "/")) and not any(ord(c)<32 for c in path)

def safe_target(url, site):
    try:
        p=urlsplit(url)
        return origin(url)==site and not p.query and safe_path(p.path) and not ASSET.search(unquote(p.path))
    except ValueError: return False

def target_links(page,url):
    try: base=normalize(urljoin(url,page.base)) if page.base else url
    except ValueError: return
    seen=set()
    for href in page.links:
        if href.startswith('#'): continue
        try: target=normalize(urljoin(base,href))
        except ValueError: continue
        if target!=url and target not in seen and safe_target(target,origin(url)):
            seen.add(target); yield target


def page_checks(r,rows):
    url=r['url']; h=r['headers']; status=r['status']
    def f(cat,name,state,detail,advice=''): finding(rows,cat,name,state,detail,advice,url)
    f('Availability','HTTP response','pass' if 200<=status<300 else 'error' if status>=400 else 'warn',f'HTTP {status}', 'Inspect failed URLs and redirect configuration.' if not 200<=status<300 else '')
    f('Performance','Sample response time','info',f"{r['elapsed_ms']} ms; {r['sample_bytes']} bytes sampled",'Measure browser performance separately; timing varies by network.')
    f('Links','Redirect chain','warn' if len(r['chain'])>1 else 'info','\n'.join(f'{c} {a} -> {b}' for c,a,b in r['chain']) or 'None','Link directly to the destination if possible.')
    if not 200<=status<300 or 'html' not in h.get('content-type','').lower() or r['truncated'] or h.get('content-encoding','identity').lower() not in ('','identity'):
        f('SEO','HTML coverage','skip','Not successful, complete, uncompressed HTML; page checks not scored.'); return None
    p=AuditPage(r['body'])
    if p.base:
        try: normalize(urljoin(url,p.base))
        except ValueError:
            f('Links','Invalid base URL','warn','Malformed or unsupported HTML base; relative link discovery may be incomplete.','Review the HTML base element.')
    title=clean(' '.join(p.titles)); desc=clean(' '.join(p.meta['description']))
    for name,val,count,advice in [('Title',title,len(p.titles),'Provide a descriptive, unique page title.'),('Meta description',desc,len(p.meta['description']),'Provide a useful, unique summary of the page.')]:
        f('SEO',name,'pass' if val and count==1 else 'warn',val or 'Missing/empty',advice if not val or count!=1 else '')
    f('SEO','Heading structure','warn' if not p.headings or 1 not in p.headings or any(b>a+1 for a,b in zip(p.headings,p.headings[1:])) else 'pass',f'H1 count: {p.headings.count(1)}; sequence: {p.headings[:40]}','Review heading hierarchy; multiple H1 elements alone are not a ranking penalty.')
    f('Accessibility','HTML language','pass' if p.lang.strip() else 'warn',p.lang or 'Missing','Declare the document language.')
    missing=sum('alt' not in a for a in p.images)
    f('Accessibility','Image alt attributes','warn' if missing else 'pass' if p.images else 'skip',f'{missing} of {len(p.images)} images missing alt','Add meaningful alternative text; decorative images may use empty alt. Quality is not evaluated.')
    unlabeled=sum(not (wrapped or a.get('aria-label','').strip() or a.get('aria-labelledby','').strip() or (a.get('id') and a['id'] in p.labels)) for a,wrapped in p.controls)
    f('Accessibility','Form label hints','warn' if unlabeled else 'info' if p.controls else 'skip',f'{unlabeled} of {len(p.controls)} controls without recognized label hints','Review accessible names manually; static heuristic, not a conformance test.')
    robots=', '.join(p.meta['robots']+p.meta['googlebot']+[h.get('x-robots-tag','')])
    noindex=bool(re.search(r'\b(noindex|none)\b',robots,re.I))
    f('Indexability','Index directives','warn' if noindex else 'pass',robots.strip(', ') or 'No explicit noindex detected','Confirm whether exclusion is intentional; indexation is not guaranteed.')
    canonical=p.canonicals
    if len(canonical)==1 and canonical[0].strip():
        try:
            c=normalize(urljoin(urljoin(url,p.base) if p.base else url,canonical[0])); state='pass' if c==url else 'info'
            f('Indexability','Canonical',state,c,'Verify canonical points to the intended indexable URL.' if c!=url else '')
        except ValueError: f('Indexability','Canonical','warn',str(canonical),'Use a valid HTTP(S) canonical URL.')
    else: f('Indexability','Canonical','warn' if len(canonical)>1 else 'info',str(canonical) if canonical else 'Not declared','Review whether an explicit canonical is needed.')
    langs=[x.lower().strip() for x,_ in p.alternates]
    invalid=any(not re.fullmatch(r'(?:x-default|[a-z]{2,3}(?:-[a-z0-9]{2,8})*)',x) or not href.strip() for x,(_,href) in zip(langs,p.alternates))
    f('Indexability','Hreflang syntax','warn' if invalid or len(langs)!=len(set(langs)) else 'info' if langs else 'skip',str(p.alternates[:30]),'Review language/region codes and reciprocal links; not verified remotely.')
    mixed=[]
    if url.startswith('https:'):
        for src in p.resources:
            try:
                if urlsplit(urljoin(urljoin(url,p.base) if p.base else url,src)).scheme=='http': mixed.append(src)
            except ValueError: continue
    f('Security','Mixed content references','warn' if mixed else 'pass' if url.startswith('https:') else 'skip',f'{len(mixed)} HTTP resource references: {mixed[:10]}','Use HTTPS resources; CSS and runtime requests are not evaluated.')
    f('Performance','Resource references','info',f'{len(p.resources)} static resource references; sizes not fetched')
    for name,keys in [('Open Graph',('og:title','og:description','og:image')),('Twitter/X card',('twitter:card',))]:
        absent=[k for k in keys if not any(v.strip() for v in p.meta[k])]
        f('Social',name,'warn' if absent else 'pass',('Missing: '+', '.join(absent)) if absent else 'Basic metadata present','Add preview metadata if social sharing is important; image reachability not checked.')
    security_checks(url,h,f)
    structured_data(p.jsonld,f)
    semantic_hints(p.jsonld,f)
    if status==200 and (NOT_FOUND.fullmatch(title) or re.match(r"^404(?:\s|$)",title)):
        f("Links","Possible soft 404","warn",f"HTTP 200 with error-like title: {title}","Verify that the content is a genuine page; return HTTP 404/410 for missing pages. Heuristic only.")
    return p


def audit_site(url,timeout=5,pages=1,delay=.15,images=0,resources=0):
    rows=[]; data=dict(tool='Aeropink SiteDoctor',version=VERSION,target=url,timestamp=datetime.now(timezone.utc).isoformat(),checks=rows,limitations=LIMITATIONS,coverage={'page_budget':pages,'requests_attempted':0,'html_pages':0,'discovered_not_visited':0})
    data['modules']={k:{'state':'not_reached' if n else 'not_requested','requested_limit':n} for k,n in [('images',images),('resources',resources)]}
    data['asset_measurements']=[]
    def f(cat,name,state,detail,advice='',u=url): finding(rows,cat,name,state,detail,advice,u)
    try:
        p=urlsplit(url); ips=sorted({x[4][0] for x in socket.getaddrinfo(p.hostname,p.port or (443 if p.scheme=='https' else 80),type=socket.SOCK_STREAM)})
        f('Availability','System DNS','pass',', '.join(ips))
    except OSError as e: f('Availability','System DNS','error',e,'Review hostname and DNS configuration.')
    try:
        data['coverage']['requests_attempted']=1; first=fetch(url,timeout)
    except (OSError,ValueError) as e:
        f('Availability','Initial HTTP request','error',e,'Check connection, TLS and server availability.'); return finish(data)
    final=first['url']; site=origin(final); data['final_url']=final
    tls=[]; tls_check(final,timeout,tls)
    for c in tls: f('Security',c['name'],c['status'],c['detail'],'Review HTTPS certificate configuration.',final)
    if final.startswith('https:') and site[2]==443:
        try:
            probe=fetch('http://'+urlsplit(final).netloc+'/',timeout)
            f('Security','HTTP to HTTPS','pass' if probe['url'].startswith('https:') and origin(probe['url'])==site and 200<=probe['status']<300 else 'warn',f"HTTP {probe['status']} {probe['url']}",'Verify HTTP redirects to the intended HTTPS origin.',final)
        except (OSError,ValueError) as e: f('Security','HTTP to HTTPS','skip',e,u=final)
    robot=RobotFileParser(); crawl_ok=False
    try:
        r=fetch(urljoin(final,'/robots.txt'),timeout,site)
        if r['status']==404: crawl_ok=True; robot.parse(['User-agent: *','Allow: /']); f('Indexability','robots.txt','info','404: no robots file found',u=final)
        elif 200<=r['status']<300 and not r['truncated'] and r['headers'].get('content-encoding','identity').lower() in ('','identity') and 'text/plain' in r['headers'].get('content-type','').lower():
            robot.parse(r['body'].splitlines()); crawl_ok=True
            f('Indexability','robots.txt','info','Parsed with Python robotparser; initial page '+('allowed' if robot.can_fetch(AGENT,final) else 'disallowed')+' for SiteDoctor',u=final)
        else: f('Indexability','robots.txt','warn',f"HTTP {r['status']}; unavailable or invalid sample. Optional crawl disabled.",u=final)
    except (OSError,ValueError) as e: f('Indexability','robots.txt','skip',f'{e}; optional crawl disabled.',u=final)
    sitemap_urls=set(); sitemap_complete=True; sm_count=0; sm_seen=set(); sm_queue=deque([urljoin(final,'/sitemap.xml')])
    # Honor explicit same-origin sitemap declarations; no cross-origin documents.
    for declared in robot.site_maps() or []:
        try:
            t=normalize(declared)
            if origin(t)==site and not urlsplit(t).query and safe_path(urlsplit(t).path) and t not in sm_queue: sm_queue.append(t)
        except ValueError: continue
    while sm_queue and len(sm_seen)<4:
        sm=sm_queue.popleft()
        if sm in sm_seen: continue
        sm_seen.add(sm)
        try:
            r=fetch(sm,timeout,site,lambda t: not urlsplit(t).query and safe_path(urlsplit(t).path))
            if r['status']==404 and sm==urljoin(final,'/sitemap.xml'):
                f('Indexability','Sitemap','info','Common path not found',u=sm); continue
            kind,locs=sitemap_entries(r)
            f('Indexability','Sitemap','pass' if locs else 'warn',f'{kind}; {len(locs)} direct loc entries','Review empty or invalid sitemap documents.',sm)
            for loc in locs:
                sm_count+=1
                if sm_count>1000: sitemap_complete=False; break
                try:
                    if urlsplit(loc).scheme not in ('http','https'): raise ValueError('Not an absolute HTTP(S) URL')
                    t=normalize(loc)
                    if origin(t)!=site: raise ValueError('Different origin; not inspected')
                    if kind=='sitemapindex':
                        if not urlsplit(t).query and safe_path(urlsplit(t).path) and t not in sm_seen: sm_queue.append(t)
                        else: sitemap_complete=False
                    elif safe_target(t,site): sitemap_urls.add(t)
                    else: sitemap_complete=False; f('Indexability','Sitemap URL','skip',t,'Excluded by crawl policy.',t)
                except ValueError as e:
                    sitemap_complete=False; f('Indexability','Sitemap URL','warn',f'{loc[:500]}: {e}','Review sitemap URL scope and syntax.',sm)
        except (OSError,ValueError,ET.ParseError) as e:
            sitemap_complete=False; f('Indexability','Sitemap','warn',e,'Review sitemap availability and XML structure.',sm)
    if sm_queue: sitemap_complete=False
    data['coverage'].update(sitemap_documents=len(sm_seen),sitemap_urls=len(sitemap_urls),sitemap_complete=sitemap_complete and bool(sitemap_urls))
    try:
        head=fetch(final,timeout,site,method='HEAD',encoding='gzip, br')
        h=head['headers']
        f('Performance','Compression and declared size','info',f"HEAD HTTP {head['status']}; Content-Encoding: {h.get('content-encoding','not declared')}; Content-Length: {h.get('content-length','not declared')}",'HEAD behavior may differ from GET; measure full transfer and browser rendering separately.',final)
    except (OSError,ValueError) as e: f('Performance','Compression and declared size','skip',e,u=final)
    titles=defaultdict(set); descriptions=defaultdict(set); seen={url,final}; queued=set(); queue=deque(); graph={}; invalid_bases=set(); responses={url:first,final:first}; image_urls=set(); resource_urls=set(); failures={}
    def allowed(t): return crawl_ok and safe_target(t,site) and robot.can_fetch(AGENT,t)
    def process(r):
        p=page_checks(r,rows)
        if not p: return
        data['coverage']['html_pages']+=1
        for mapping,val in [(titles,clean(' '.join(p.titles))),(descriptions,clean(' '.join(p.meta['description'])))]:
            if val: mapping[val.casefold()].add(r['url'])
        if p.base:
            try: normalize(urljoin(r['url'],p.base))
            except ValueError: invalid_bases.add(r['url'])
        graph[r['url']]=set(target_links(p,r['url']))
        if images: image_urls.update(image_candidates(p,r['url'],site,origin,normalize))
        if resources: resource_urls.update(resource_candidates(p,r['url'],site,origin,normalize))
        for t in target_links(p,r['url']):
            if t not in seen and t not in queued and len(queued)<1000:
                queued.add(t); queue.append(t)
    process(first)
    remaining_sitemap=deque(sorted(sitemap_urls))
    while (queue or remaining_sitemap) and data['coverage']['requests_attempted']<pages and crawl_ok:
        from_link=bool(queue); t=queue.popleft() if from_link else remaining_sitemap.popleft()
        if t in seen: continue
        seen.add(t)
        if not allowed(t): f('Links','Excluded link','skip',t,'Excluded by crawl policy or robots rules.',t); continue
        time.sleep(delay); data['coverage']['requests_attempted']+=1
        try:
            r=fetch(t,timeout,site,allowed)
            responses[t]=r; responses[r['url']]=r
            if from_link: f('Links','Internal link','pass' if 200<=r['status']<300 else 'error' if r['status'] in (404,410) else 'warn',f"HTTP {r['status']} {t}",'Review broken or inaccessible link.' if not 200<=r['status']<300 else '',t)
            if r['url']!=t and r['url'] in seen: continue
            seen.add(r['url']); process(r)
        except (OSError,ValueError) as e:
            failures[t]=str(e)
            if from_link: f('Links','Internal link','warn',e,'Retry and verify manually.',t)
    data['coverage']['discovered_not_visited']=len(set(queue)-seen)
    data['coverage']['sitemap_urls_checked']=len(sitemap_urls & (responses.keys() | failures.keys()))
    for t in sorted(sitemap_urls):
        r=responses.get(t)
        if not r:
            f('Indexability','Sitemap URL','warn' if t in failures else 'skip',failures.get(t,'Not fetched within budget or excluded by robots'),'Review untested URLs separately.',t); continue
        complete_html=r['url'] in graph
        state='error' if r['status'] in (404,410) else 'warn' if r['status']!=200 or r['url']!=t or not complete_html else 'pass'
        reasons=[]
        if r['status']!=200: reasons.append('HTTP status is not 200')
        if r['url']!=t: reasons.append('Redirected URL')
        if not complete_html: reasons.append('HTML not fully inspected')
        if state=='pass':
            page=AuditPage(r['body']); robots=', '.join(page.meta['robots']+page.meta['googlebot']+[r['headers'].get('x-robots-tag','')])
            if re.search(r'\b(noindex|none)\b',robots,re.I): state='warn'; reasons.append('Explicit noindex/none')
            if crawl_ok and not robot.can_fetch(AGENT,t): state='warn'; reasons.append('Disallowed for SiteDoctor by robots')
            if not crawl_ok and state=='pass': state='info'; reasons.append('Robots not verified')
            if page.canonicals:
                try:
                    if len(page.canonicals)!=1 or normalize(urljoin(urljoin(t,page.base) if page.base else t,page.canonicals[0]))!=t: state='warn'; reasons.append('Canonical mismatch or multiple canonicals')
                except ValueError: state='warn'; reasons.append('Invalid canonical')
        f('Indexability','Sitemap URL',state,f"HTTP {r['status']} | {r['url']} | static HTML inspected: {complete_html}"+(' | '+'; '.join(reasons) if reasons else ''),'Include intended indexable, canonical URLs returning successful responses.',t)
    reachable=set(); work=deque([final]); incomplete=False
    while work:
        t=work.popleft()
        if t in reachable: continue
        reachable.add(t)
        r=responses.get(t)
        if r and r['url']!=t: work.append(r['url'])
        if t in invalid_bases: incomplete=True
        if t in graph: work.extend(graph[t]-reachable)
        elif not r or 200<=r['status']<300: incomplete=True
    candidates=sorted((sitemap_urls & graph.keys())-reachable)
    if candidates:
        for t in candidates: f('Links','Potential orphan','info' if incomplete else 'warn','Sitemap URL not reachable from the starting page via sampled static links; not proof of orphan status.','Check navigation and contextual internal links.',t)
    data['coverage']['link_graph_complete']=not incomplete
    budget=Budget()
    for key,limit,urls,rule,kind in [('images',images,image_urls,'Image declared size','image'),('resources',resources,resource_urls,'Resource declared size',None)]:
        if not limit: continue
        eligible=sorted(t for t in urls if crawl_ok and robot.can_fetch(AGENT,t) and safe_path(urlsplit(t).path))
        prefix='image' if key=='images' else 'resource'
        module=data['modules'][key]
        module.update(discovered=len(urls),eligible=len(eligible),attempted=0,evaluated=0,requests=0,body_bytes_read=0)
        for t in eligible[:limit]:
            time.sleep(delay)
            m=probe_asset(t,site,timeout,budget,kind or RESOURCE.search(urlsplit(t).path)[1].lower(),delay)
            m.update(url=t,kind=kind or RESOURCE.search(urlsplit(t).path)[1].lower())
            data['asset_measurements'].append(m)
            module['attempted']+=1; module['evaluated']+=int(m['status'] in ('warn','pass')); module['requests']+=m['requests']; module['body_bytes_read']+=m['body_bytes_read']
            f('Performance',rule,m['status'],m['detail'],'Review appropriate dimensions, compression, minification and resource necessity. Size thresholds are heuristic.',t)
        module['state']='blocked' if not crawl_ok else 'no_eligible' if not eligible else 'unavailable' if not module['evaluated'] else 'completed' if module['evaluated']==len(eligible)==len(urls) else 'partial'
        data['coverage'].update({prefix+'_probes':module['attempted'],key+'_discovered':len(urls),prefix+'_evaluated':module['evaluated']})
    data['coverage']['asset_body_bytes_read']=budget.read
    for name,mapping in [('Duplicate titles',titles),('Duplicate descriptions',descriptions)]:
        duplicates=[sorted(v) for v in mapping.values() if len(v)>1]
        f('SEO',name,'warn' if duplicates else 'pass' if data['coverage']['html_pages']>1 else 'skip',str(duplicates) if duplicates else 'No duplicates among sampled HTML pages','Give distinct pages descriptive unique metadata.' if duplicates else '',final)
    return finish(data)


def finish(data):
    scores={}
    for category in CATEGORIES:
        rules=defaultdict(list)
        counts=Counter(c['status'] for c in data['checks'] if c['category']==category)
        for c in data['checks']:
            if c['category']==category and c['status'] in ('pass','warn','error'):
                rules[c.get('name','default')].append({'pass':1,'warn':.5,'error':0}[c['status']])
        denominator=sum(RULE_WEIGHTS.get(k,1) for k in rules)
        score=100*sum(RULE_WEIGHTS.get(k,1)*sum(v)/len(v) for k,v in rules.items())/denominator if denominator else None
        scores[category]={'score':round(score) if score is not None else None,'evaluated':sum(map(len,rules.values())),'evaluated_rules':len(rules),'weight':CATEGORY_WEIGHTS[category],'counts':dict(counts)}
    data['scores']=scores; data['summary']=dict(Counter(c['status'] for c in data['checks']))
    weight=sum(v['weight'] for v in scores.values() if v['score'] is not None)
    data['overall_score']=round(sum(v['score']*v['weight'] for v in scores.values() if v['score'] is not None)/weight) if weight else None
    data['score_model']='weighted-rules-v3'; data['scored_category_weight']=weight; data['total_category_weight']=sum(CATEGORY_WEIGHTS.values())
    data.setdefault('coverage',{})['evaluated_categories']=sum(v['score'] is not None for v in scores.values())
    return data
