"""Optional local import and comparison. Never executes external commands."""
import json
from pathlib import Path


def load_json(path):
    with Path(path).open('rb') as f: raw=f.read(8*1024*1024+1)
    if len(raw)>8*1024*1024: raise ValueError('JSON import exceeds 8 MiB')
    def reject_constant(value):
        raise ValueError(f"Invalid JSON constant: {value}")
    try:
        data=json.loads(raw,parse_constant=reject_constant)
    except RecursionError as exc:
        raise ValueError("JSON nesting too deep") from exc
    if not isinstance(data,dict): raise ValueError('Expected JSON object')
    # Bound nesting independently of the decoder's platform-specific recursion behavior.
    stack=[(iter(data.values()),1)]
    while stack:
        items,depth=stack[-1]
        try: value=next(items)
        except StopIteration:
            stack.pop(); continue
        if isinstance(value,(list,dict)):
            if depth>=100: raise ValueError('JSON nesting too deep')
            stack.append((iter(value.values() if isinstance(value,dict) else value),depth+1))
    return data


def comparison(data, old):
    if old.get('tool')!=data['tool'] or old.get('target')!=data['target'] or not isinstance(old.get('checks'),list):
        raise ValueError('Comparison requires a SiteDoctor report for the same target URL')
    def keys(d):
        return {(str(c.get('category','')),str(c.get('name','')),str(c.get('url',''))) for c in d['checks'] if isinstance(c,dict) and c.get('status') in ('warn','error')}
    previous=keys(old); current=keys(data)
    observed={(c.get('category'),c.get('name'),c.get('url')) for c in data['checks'] if c.get('status')=='pass'}
    same_model=old.get('score_model')==data.get('score_model'); same_scope=old.get('coverage')==data.get('coverage')
    def evaluated_keys(d):
        return {(str(c.get('category','')),str(c.get('name','')),str(c.get('url',''))) for c in d['checks'] if isinstance(c,dict) and c.get('status') in ('pass','warn','error')}
    same_scope=same_scope and evaluated_keys(old)==evaluated_keys(data)
    score_delta=None
    if same_model and same_scope and isinstance(old.get('overall_score'),(int,float)) and isinstance(data.get('overall_score'),(int,float)): score_delta=data['overall_score']-old['overall_score']
    return {'previous_timestamp':old.get('timestamp',''),'same_score_model':same_model,'same_coverage_counts':same_scope,'score_delta':score_delta,'new_findings':sorted(current-previous),'repeated_findings':sorted(current&previous),'now_passing':sorted((previous-current)&observed),'not_reobserved':sorted((previous-current)-observed)}


def lighthouse(data, report):
    # Only import standard Lighthouse lab results, never interpret them as real-user CWV.
    target=report.get('finalDisplayedUrl') or report.get('finalUrl') or report.get('requestedUrl')
    if not isinstance(target,str) or target not in (data['target'],data.get('final_url')): raise ValueError('Lighthouse URL does not match audit target/final URL')
    if report.get('runtimeError'): raise ValueError('Lighthouse reported a runtime error')
    audits=report.get('audits'); categories=report.get('categories')
    if not isinstance(audits,dict) or not isinstance(categories,dict): raise ValueError('Expected a Lighthouse JSON report')
    metrics={}
    for k in ('largest-contentful-paint','cumulative-layout-shift','total-blocking-time','first-contentful-paint','speed-index'):
        a=audits.get(k,{})
        if isinstance(a,dict) and type(a.get('numericValue')) in (int,float) and 0<=a['numericValue']<1e12: metrics[k]={'value':a['numericValue'],'unit':str(a.get('numericUnit',''))}
    perf=categories.get('performance',{}); score=perf.get('score') if isinstance(perf,dict) else None
    from lighthouse_details import extract
    return {**extract(audits,perf), 'url':target,'timestamp':report.get('fetchTime',''),'version':report.get('lighthouseVersion',''),'performance_score':round(score*100) if type(score) in (int,float) and 0<=score<=1 else None,'lab_metrics':metrics,'source':'imported_json','device':report.get('configSettings',{}).get('formFactor','unknown') if isinstance(report.get('configSettings'),dict) else 'unknown','note':'Lab data; not field Core Web Vitals, no INP inference; excluded from SiteDoctor score.'}
