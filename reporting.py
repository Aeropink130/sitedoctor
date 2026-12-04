"""Local, optional, non-overwriting reports; untrusted HTML always escaped."""
import html
import json
from pathlib import Path


def add(checks, name, status, detail):
    checks.append(dict(name=name, status=status, detail=str(detail)))


def e(value): return html.escape(str(value), quote=True)


CSS=':root{--ink:#141218;--violet:#6d28d9;--muted:#625b70;--line:#e5dff0}*{box-sizing:border-box}body{font:15px/1.55 system-ui,sans-serif;color:var(--ink);background:#f5f3f9;margin:0}main{max-width:1060px;margin:auto;padding:32px 24px}header{background:#141218;color:#fff;padding:32px;border-radius:18px;margin-bottom:24px}.eyebrow{font-size:11px;letter-spacing:.13em;text-transform:uppercase;color:var(--violet);font-weight:700}header .eyebrow{color:#c4b5fd}h1{font-size:clamp(30px,5vw,48px);line-height:1.05;margin:12px 0}h2{font-size:23px;margin:26px 0 12px}h3{font-size:16px;margin:6px 0}.hero{display:flex;flex-wrap:wrap;align-items:center;gap:24px}.hero strong{font-size:54px;color:#c4b5fd}.hero p{max-width:660px}.url,pre{overflow-wrap:anywhere;white-space:pre-wrap}.url{font-size:12px;color:var(--muted)}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:12px}article,.finding,.scope{background:#fff;border:1px solid var(--line);border-radius:12px;padding:16px}article strong{font-size:28px;color:var(--violet)}article p{font-size:12px;color:var(--muted);margin:0}.finding{margin:10px 0;break-inside:avoid}pre{font:14px/1.5 system-ui;margin:10px 0}h3 span{display:inline-block;margin-left:6px;font-size:11px;padding:2px 7px;border-radius:4px}.pass{background:#e4f5e9;color:#166534}.warn{background:#fff0d5;color:#92400e}.error{background:#fee2e2;color:#991b1b}.info,.skip{background:#eee9fa;color:#574078}.advice{border-left:3px solid #a78bfa;padding-left:10px}footer{color:var(--muted);margin-top:24px}@media print{body{background:white}main{padding:0}header{background:white;color:#141218;border:1px solid #aaa}header .eyebrow,.hero strong{color:#6d28d9}.finding{break-inside:avoid}}\n\nsummary{cursor:pointer}summary span:not(.eyebrow){padding:2px 7px;border-radius:4px;font-size:12px}.entry{border-top:1px solid var(--line);padding:8px 0}.coverage{columns:2;padding-left:20px}@media(max-width:650px){.coverage{columns:1}}@media print{details{break-inside:auto}details:not([open]) > :not(summary){display:none}}'

def executive(data, groups, issues, es):
    tr=lambda a,b:b if es else a
    from locales import CATS,NAMES,ADVICE
    summary=data.get('summary',{}); cov=data.get('coverage',{})
    crit=sum(1 for k in issues if k[2]=='error'); warns=sum(1 for k in issues if k[2]=='warn')
    parts=[f'<h2>{tr("Executive summary","Resumen ejecutivo")}</h2><div class="scope"><div class="grid">']
    for val,label in [(cov.get('html_pages',0),tr('HTML pages','Páginas HTML')),(crit,tr('Error groups','Grupos con errores')),(warns,tr('Warning groups','Grupos con advertencias')),(f"{data.get('scored_category_weight',0)}/100",tr('Scored weight','Peso evaluado'))]:
        parts.append(f'<article><strong>{e(val)}</strong><p>{label}</p></article>')
    parts.append('</div>')
    if crit: parts.append(f'<p class="advice">{tr("Resolve verified errors first; a high score can coexist with critical issues.","Atiende primero los errores confirmados; una puntuación alta puede coexistir con problemas importantes.")}</p>')
    if issues:
        parts.append(f'<h3>{tr("Recommended next steps (up to five)","Próximos pasos recomendados (hasta cinco)")}</h3><ol>')
        from checks_v03 import RULE_WEIGHTS, CATEGORY_WEIGHTS
        ranked=sorted(issues,key=lambda k:(k[2]!='error',-RULE_WEIGHTS.get(k[1],1),-CATEGORY_WEIGHTS.get(k[0],1),k[1]))
        for k in ranked[:5]:
            a,n,state=k; advice=next((x.get('advice') for x in groups[k] if x.get('advice')), '')
            if es: advice=ADVICE.get(n,advice)
            parts.append(f'<li><b>{e(NAMES.get(n,n) if es else n)}</b> — {len(groups[k])} {tr("observations","observaciones")}. {e(advice)}</li>')
        parts.append('</ol>')
    else: parts.append(f'<p>{tr("No errors or warnings observed in the evaluated sample; untested checks remain unknown.","No se observaron errores ni advertencias en la muestra; las comprobaciones no evaluadas siguen siendo desconocidas.")}</p>')
    parts.append(f'<p>{tr("Static inspection is not a certification. Verify findings before changing the site.","La inspección estática no es una certificación. Verifica los hallazgos antes de modificar el sitio.")}</p></div>')
    return ''.join(parts)


def module_report(data, es):
    if not data.get('modules'): return ''
    tr=lambda a,b:b if es else a
    names={'images':tr('Images','Imágenes'),'resources':tr('CSS, JS and fonts','CSS, JS y fuentes'),'lighthouse':'Lighthouse','comparison':tr('Comparison','Comparación')}
    states={'not_requested':tr('Not requested','No solicitado'),'not_reached':tr('Not reached','No alcanzado'),'blocked':tr('Blocked by crawl policy','Bloqueado por política de rastreo'),'no_eligible':tr('No eligible resources','Sin recursos elegibles'),'unavailable':tr('No sizes evaluated','Sin tamaños evaluados'),'partial':tr('Partial','Parcial'),'completed':tr('Completed within scope','Completado dentro del alcance'),'failed':tr('Failed','Fallido')}
    parts=[f'<h2>{tr("Optional modules","Módulos opcionales")}</h2><div class="grid">']
    for key,m in data['modules'].items():
        state=m.get('state','unknown'); parts.append(f'<article><h3>{e(names.get(key,key))}</h3><b>{e(states.get(state,state))}</b>')
        if 'requested_limit' in m: parts.append(f'<p>{tr("Candidate limit","Límite de candidatos")}: {e(m["requested_limit"])}</p>')
        if 'attempted' in m: parts.append(f'<p>{tr("Discovered / eligible / attempted / evaluated","Encontrados / elegibles / consultados / evaluados")}: {e(m["discovered"])} / {e(m["eligible"])} / {e(m["attempted"])} / {e(m["evaluated"])}</p><p>{tr("HTTP requests / body bytes read","Solicitudes HTTP / bytes de cuerpo leídos")}: {e(m["requests"])} / {e(m["body_bytes_read"])}</p>')
        if 'error' in m: parts.append(f'<p>{e(m["error"])}</p>')
        if 'mode' in m: parts.append(f'<p>{e(m["mode"])} {e(m.get("device",""))}</p>')
        parts.append('</article>')
    parts.append('</div>'); return ''.join(parts)


def lab_details(l, es):
    tr=lambda a,b:b if es else a
    parts=[f'<div class="scope"><h3>{tr("Lighthouse optimization opportunities","Oportunidades de optimización de Lighthouse")}</h3>']
    opp=l.get('opportunities',[])
    if not opp: parts.append(f'<p>{tr("No supported opportunity records extracted; this is not proof of no opportunities.","No se extrajeron oportunidades compatibles; no demuestra ausencia de mejoras.")}</p>')
    else:
        parts.append(f'<p>{tr("Showing up to 20 reported opportunities; estimates overlap and must not be added.","Hasta 20 oportunidades reportadas; las estimaciones pueden solaparse y no deben sumarse.")}</p>')
        for o in opp:
            parts.append(f'<details class="entry"><summary>{e(o["title"])} — {e(o["display_value"])}</summary><p>{e(o["description"])}</p><p>{tr("Estimated ms / bytes","ms / bytes estimados")}: {e(o["estimated_savings_ms"] if o["estimated_savings_ms"] is not None else "N/A")} / {e(o["estimated_savings_bytes"] if o["estimated_savings_bytes"] is not None else "N/A")}</p><p>{e(o["metric_savings"])}</p></details>')
    parts.append(f'<h3>{tr("Browser network requests","Solicitudes de red del navegador")}</h3>'); net=l.get('network',{})
    if not net.get('available'): parts.append(f'<p>{tr("Network request details unavailable in this JSON.","Detalle de solicitudes no disponible en este JSON.")}</p>')
    else:
        parts.append(f'<p>{tr("Recorded requests","Solicitudes registradas")}: {e(net["requests"])} · {tr("Sum of reported transfer bytes","Suma de bytes transferidos reportados")}: {e(net["transfer_bytes_sum"] if net["transfer_bytes_sum"] is not None else "N/A")} ({e(net["transfer_sizes_known"])}/{e(net["requests"])}).</p><p>{tr("Sum of reported resource bytes","Suma de bytes de recursos reportados")}: {e(net["resource_bytes_sum"] if net["resource_bytes_sum"] is not None else "N/A")} ({e(net["resource_sizes_known"])}/{e(net["requests"])}). {tr("These sums describe reported requests, not unique files. Up to 25 largest reported transfers below.","Las sumas describen solicitudes reportadas, no archivos únicos. Hasta 25 transferencias mayores abajo.")}</p>')
        parts.append('<details><summary>'+tr('Request detail','Detalle de solicitudes')+'</summary>')
        for r in net['largest_requests']:
            parts.append(f'<div class="entry"><div class="url">{e(r["url"])}</div><p>{e(r["type"])} · {e(r["mime"])} · {tr("Transfer / resource bytes","Bytes transferidos / recurso")}: {e(r["transfer_bytes"] if r["transfer_bytes"] is not None else "N/A")} / {e(r["resource_bytes"] if r["resource_bytes"] is not None else "N/A")}</p></div>')
        parts.append('</details>')
    parts.append('</div>'); return ''.join(parts)

def render(data):
    from collections import defaultdict
    from locales import CATS,NAMES,ADVICE,COVERAGE,STATUS,LIMITS_ES
    es=data.get('language')=='es'; tr=lambda a,b:b if es else a
    cat=lambda x:CATS.get(x,x) if es else x
    name=lambda x:NAMES.get(x,x) if es else x
    status=lambda x:STATUS.get(x,x) if es else x.upper()
    scores=data.get('scores',{}); coverage=data.get('coverage',{}); overall=data.get('overall_score')
    cards=''.join(f'<article><h3>{e(cat(k))}</h3><strong>{e(v["score"] if v["score"] is not None else "N/A")}</strong><p>{e(v["evaluated"])} {tr("evaluated","evaluadas")} · {e(v.get("evaluated_rules",0))} {tr("rules","reglas")} · {e(v.get("weight",0))}% {tr("weight","peso")}</p></article>' for k,v in scores.items())
    scope=''.join(f'<li>{e(COVERAGE.get(k,k) if es else k.replace("_"," "))}: <b>{e(tr(str(v),"Sí" if v is True else "No" if v is False else str(v)))}</b></li>' for k,v in coverage.items())
    counts=' · '.join(f'{e(status(k))}: {e(v)}' for k,v in data.get('summary',{}).items())
    groups=defaultdict(list)
    for c in data['checks']: groups[c.get('category','Diagnostic'),c['name'],c['status']].append(c)
    def group(key, rows):
        category,n,state=key; advice=next((c.get('advice') for c in rows if c.get('advice')),'')
        recommendation=ADVICE.get(n,advice) if es else advice
        entries=''.join(f'<div class="entry"><div class="url">{e(c.get("url",""))}</div><pre>{e(c["detail"])}</pre></div>' for c in rows)
        return f'<details class="finding" data-category="{e(category.lower())}" data-state="{e(state)}"{" open" if state in ("warn","error") and len(rows)==1 else ""}><summary><span class="eyebrow">{e(cat(category))}</span> · <b>{e(name(n))}</b> <span class="{e(state)}">{e(status(state))}</span> · {len(rows)} {tr("observations","observaciones")}</summary>'+ (f'<p class="advice"><b>{tr("Recommendation","Recomendación")}:</b> {e(recommendation)}</p>' if recommendation and state in ('warn','error','info') else '')+entries+'</details>'
    order=sorted(groups,key=lambda k:({'error':0,'warn':1,'info':2,'skip':3,'pass':4}.get(k[2],5),k[0],k[1]))
    issues=[k for k in order if k[2] in ('warn','error')]; other=[k for k in order if k not in issues]
    # CSS-only filters work offline without weakening the report CSP.
    cats=['Availability','SEO','Indexability','Performance','Accessibility','Security','Social','Links']
    def select_filter(key, opts, caption):
        return f'<label>{caption} <select id="{key}">'+''.join(f'<option value="{e(v)}">{e(t)}</option>' for v,t in opts)+'</select></label>'
    filters='<div class="filters">'+select_filter('cat',[('all',tr('All','Todas'))]+[(c.lower(),cat(c)) for c in cats],tr('Category','Categoría'))+select_filter('state',[('all',tr('All','Todas'))]+[(v,status(v)) for v in ('error','warn','info','skip','pass')],tr('Severity','Gravedad'))+'</div>'
    filter_css=''.join(f'body:has(#cat option[value="{c.lower()}"]:checked) .finding:not([data-category="{c.lower()}"]){{display:none}}' for c in cats)+''.join(f'body:has(#state option[value="{v}"]:checked) .finding:not([data-state="{v}"]){{display:none}}' for v in ('error','warn','info','skip','pass'))
    filter_css+=' .filters{display:flex;flex-wrap:wrap;gap:16px;padding:16px;background:white;border:1px solid var(--line);border-radius:12px}.filters select{font:inherit;padding:7px;max-width:100%}@media print{.filters{display:none!important}details.finding{display:block!important}}'
    limits=''.join(f'<li>{e(x)}</li>' for x in (LIMITS_ES if es else data.get('limitations',[])))
    optional=''
    if 'comparison' in data:
        c=data['comparison']; optional+=f'<h2>{tr("Historical comparison","Comparación histórica")}</h2><div class="scope"><p>{tr("Previous audit","Auditoría anterior")}: {e(c["previous_timestamp"])}</p><p>{tr("Score delta (same model, coverage counts and evaluated keys only)","Diferencia de puntuación (mismo modelo, conteos y claves evaluadas)")}: {e(c["score_delta"] if c["score_delta"] is not None else "N/A")}</p>'
        for k,en,sp in [('new_findings','Newly observed','Nuevos observados'),('repeated_findings','Repeated','Repetidos'),('now_passing','Now passing','Ahora aprobados'),('not_reobserved','Not reobserved (not necessarily fixed)','No observados nuevamente (no implica corrección)')]:
            items=''.join(f'<li>{e(cat(a))} · {e(name(b))} · {e(u)}</li>' for a,b,u in c[k]); optional+=f'<details><summary>{tr(en,sp)}: {len(c[k])}</summary><ul>{items}</ul></details>'
        optional+='</div>'
    if 'lighthouse_error' in data:
        optional+=f'<h2>Lighthouse</h2><div class="scope"><p>{tr("Optional run unsuccessful; static report preserved.","Ejecución opcional no completada; se conserva la auditoría estática.")}</p><pre>{e(data["lighthouse_error"])}</pre></div>'
    if 'lighthouse' in data:
        l=data['lighthouse']; optional+=f'<h2>Lighthouse ({tr("lab results","resultados de laboratorio")})</h2><div class="scope"><p>{e(l["url"])} · {e(l["timestamp"])} · v{e(l["version"])} · {e(l.get("source","imported_json"))} · {e(l.get("device","unknown"))}</p><p>{tr("Performance","Rendimiento")}: {e(l["performance_score"] if l["performance_score"] is not None else "N/A")}/100</p><ul>'+''.join(f'<li>{e(k)}: {e(round(v["value"],3))} {e(v["unit"])}</li>' for k,v in l['lab_metrics'].items())+f'</ul><p>{tr("Lab data only, not real-user Core Web Vitals; no INP inference. Not included in SiteDoctor score.","Datos de laboratorio, no Core Web Vitals de usuarios reales; no se infiere INP. No se incluye en la puntuación SiteDoctor.")}</p></div>'
        optional+=lab_details(l,es)
    method=tr('Weighted heuristic by rule and category. Pass = 1, warning = 0.5, error = 0; info and skipped excluded. Missing categories excluded, not automatically passed. Not a ranking or certification.','Heurística ponderada por regla y categoría. Aprobada = 1, advertencia = 0.5, error = 0; informativas y omitidas excluidas. Las categorías sin datos no se aprueban automáticamente. No es un ranking ni una certificación.')
    return f"""<!doctype html><html lang="{'es' if es else 'en'}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"><title>{e(data['tool'])} — {tr('Audit','Auditoría')}</title><style>{CSS}{filter_css}</style></head><body><main><header><div class="eyebrow">AEROPINK / {tr('TECHNICAL AUDIT','AUDITORÍA TÉCNICA')} / {e(data.get('version',''))}</div><h1>{e(data['tool'])}</h1><p>Built out of curiosity.</p><p class="url" style="color:#ddd6fe">{e(data['target'])}<br>{e(data['timestamp'])}</p><div class="hero"><strong>{e(overall if overall is not None else 'N/A')}<small style="font-size:18px"> / 100</small></strong><p>{method}</p></div></header>{executive(data,groups,issues,es)}{module_report(data,es)}<h2>{tr('Audit coverage','Cobertura de auditoría')}</h2><div class="scope"><ul class="coverage">{scope}</ul><p>{counts}</p><p>{tr('Category weight evaluated','Peso de categorías evaluadas')}: {e(data.get('scored_category_weight','N/A'))}/{e(data.get('total_category_weight','N/A'))} · {tr('This is not total website coverage.','No representa cobertura total del sitio.')}</p><p>{tr('Review before sharing; evidence may contain sensitive information.','Revisa antes de compartir; la evidencia técnica puede contener información sensible y conservar texto original en inglés.')}</p></div><h2>{tr('Category scores','Puntuaciones por categoría')}</h2><div class="grid">{cards}</div>{filters}<h2>{tr('Prioritized findings','Hallazgos prioritarios')} ({len(issues)} {tr('groups','grupos')})</h2>{''.join(group(k,groups[k]) for k in issues) or tr('<p>No warnings or errors observed.</p>','<p>No se observaron advertencias ni errores.</p>')}<h2>{tr('Other observations','Otras observaciones')} ({len(other)} {tr('groups','grupos')})</h2>{''.join(group(k,groups[k]) for k in other)}{optional}<h2>{tr('Scope and limitations','Alcance y limitaciones')}</h2><ul>{limits}</ul><footer>Aeropink · aeropink.dev · {tr('Local diagnostic report','Reporte de diagnóstico local')}</footer></main></body></html>"""


def write_report(path,data):
    import csv
    path=Path(path); suffix=path.suffix.lower()
    if suffix=='.json': output=json.dumps(data,ensure_ascii=False,indent=2)+'\n'
    elif suffix=='.html': output=render(data)
    elif suffix=='.csv':
        # Prevent spreadsheet formula injection, including whitespace-prefixed formulas.
        def safe(v):
            s=str(v); return "'"+s if s.lstrip().startswith(('=','+','-','@')) or s.startswith(('\t','\r','\n')) else s
        fields=['category','name','status','url','detail','advice']
        with path.open('x',encoding='utf-8-sig',newline='') as f:
            w=csv.DictWriter(f,fieldnames=fields); w.writeheader()
            for c in data['checks']: w.writerow({k:safe(c.get(k,'')) for k in fields})
        return
    else: raise ValueError('Report must end in .json, .html or .csv')
    with path.open('x',encoding='utf-8') as f: f.write(output)


def show(data):
    print(f"\n{data['tool']} | {data['target']}\n")
    if 'scores' in data:
        print('Heuristic score:',data['overall_score'],'/ 100 (not a Google score)')
        print('Coverage:',data['coverage'])
        for key,m in data.get('modules',{}).items(): print('Module:',key,m)
        for cat,stats in data['scores'].items(): print(f"{cat}: {stats['score'] if stats['score'] is not None else 'N/A'} ({stats['evaluated']} evaluated)")
    for c in data['checks']:
        print(f"[{c['status'].upper():5}] {c['name']}: {c['detail']}")
        if c.get('advice') and c['status'] in ('warn','error'): print('  ->',c['advice'])
