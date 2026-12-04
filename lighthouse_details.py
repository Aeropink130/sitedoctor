"""Conservative extraction from optional Lighthouse JSON; never fetch listed URLs."""


def number(x):
    return x if type(x) in (int,float) and 0 <= x < 1e15 else None


def clean(x, limit=600):
    return x[:limit] if isinstance(x,str) else ''


def extract(audits, performance):
    # Only performance audit refs or explicit opportunity-shaped audits if refs absent.
    refs=performance.get('auditRefs',[]) if isinstance(performance,dict) else []
    ids={r.get('id') for r in refs if isinstance(r,dict) and isinstance(r.get('id'),str)} if isinstance(refs,list) else set()
    opportunities=[]
    for key,a in audits.items():
        if not isinstance(a,dict) or not isinstance(key,str): continue
        score=number(a.get('score')); details=a.get('details'); savings=a.get('metricSavings')
        details=details if isinstance(details,dict) else {}; savings=savings if isinstance(savings,dict) else {}
        if (ids and key not in ids) or score is None or score>=1 or a.get('scoreDisplayMode') in ('manual','notApplicable','informative','error'): continue
        ms=number(details.get('overallSavingsMs')); size=number(details.get('overallSavingsBytes'))
        metrics={k:v for k in ('LCP','FCP','TBT','INP','CLS') if (v:=number(savings.get(k))) is not None and v>0}
        if details.get('type')!='opportunity' and not metrics and not (ms or size): continue
        opportunities.append({'id':clean(key,160),'title':clean(a.get('title')) or clean(key,160),'description':clean(a.get('description'),1200),'display_value':clean(a.get('displayValue')),'score':score,'estimated_savings_ms':ms,'estimated_savings_bytes':size,'metric_savings':metrics})
    opportunities.sort(key=lambda x:(-(x['estimated_savings_ms'] or max(x['metric_savings'].get('LCP',0),x['metric_savings'].get('FCP',0),x['metric_savings'].get('TBT',0))),-(x['estimated_savings_bytes'] or 0),x['id']))
    network=audits.get('network-requests',{}); details=network.get('details',{}) if isinstance(network,dict) else {}; items=details.get('items') if isinstance(details,dict) else None
    resources=[]; count=0; transfer_sum=0; transfer_known=0; resource_sum=0; resource_known=0
    if isinstance(items,list):
        for item in items:
            if not isinstance(item,dict) or not isinstance(item.get('url'),str): continue
            count+=1; transfer=number(item.get('transferSize')); resource=number(item.get('resourceSize'))
            if transfer is not None: transfer_sum+=transfer; transfer_known+=1
            if resource is not None: resource_sum+=resource; resource_known+=1
            resources.append({'url':clean(item['url'],2000),'type':clean(item.get('resourceType'),80),'mime':clean(item.get('mimeType'),120),'transfer_bytes':transfer,'resource_bytes':resource,'status_code':number(item.get('statusCode'))})
        resources.sort(key=lambda x: (-(x['transfer_bytes'] if x['transfer_bytes'] is not None else -1),-(x['resource_bytes'] if x['resource_bytes'] is not None else -1),x['url']))
    return {'opportunities':opportunities[:20],'opportunities_found':len(opportunities),'network':{'available':isinstance(items,list),'requests':count,'transfer_bytes_sum':transfer_sum if transfer_known else None,'transfer_sizes_known':transfer_known,'resource_bytes_sum':resource_sum if resource_known else None,'resource_sizes_known':resource_known,'largest_requests':resources[:25]}}
