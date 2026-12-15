"""Revision-bound review data and offline rendering."""
import html
import json
from core import ASSETS, digest, load, save, now, run_path, object_fields, require_equal, require_items, require_bound, claim_id, nonempty_text, bounded_text

AREAS = {'Interface','Memory','Skills','Connectors','Schedules'}
ORIGINS = {'local','config','live','cache','export','user-note'}


def render(folder, findings):
    seen=set()
    known={f['id'] for f in findings}
    for item in findings:
        claim_id(item['id'],seen,known)
    revision = digest(findings)
    save(folder/'findings.json', {'revision':revision,'items':findings})
    data = json.dumps({'run':folder.name,'revision':revision,'findings':findings},ensure_ascii=True)
    data = data.replace('<','\\u003c').replace('>','\\u003e').replace('&','\\u0026')
    template = (ASSETS/'report.html').read_text(encoding='utf-8')
    template = template.replace('<!--STYLE-->', '<style>'+(ASSETS/'report.css').read_text(encoding='utf-8')+'</style>')
    template = template.replace('<!--DATA-->', '<script type="application/json" id="data">'+data+'</script>')
    template = template.replace('<!--CODE-->', '<script>'+(ASSETS/'report.js').read_text(encoding='utf-8')+'</script>')
    template = template.replace('<!--SUMMARY-->',html.escape('\n'.join(f["title"]+'\n'+f['detail'] for f in findings)))
    (folder/'report.html').write_text(template,encoding='utf-8')


def decode_selection(folder, path):
    data = load(path)
    object_fields(data)
    if set(data)=={'run','ids'}:
        object_fields(data,{'run':str,'ids':list})
        require_items(data['ids'])
        require_equal(data['run'],folder.name,'Wrong run')
        allowed=load(folder/'audit.json')['actions']
        selected,items=set(),[]
        for key in data['ids']:
            nonempty_text(key,1048576)
            claim_id(key,selected,allowed)
            items.append(dict(id=key,action='Archive project copy'))
        return items,[]
    report = load(folder/'findings.json')
    by_id = {f['id']:f for f in report['items']}
    object_fields(data,{'format':str,'run':str,'findings_revision':str,'purpose':str,'approval':type(None),'items':list,'comments':list})
    binding=tuple(data[k] for k in ['format','run','findings_revision','purpose','approval'])
    require_equal(binding,('codex-detox-review-v2',folder.name,report['revision'],'review-selection',None),'Wrong run/revision or purported approval')
    items,comments=data['items'],data['comments']
    selected, noted = set(), set()
    for item in items:
        object_fields(item,{'id':str,'action':str})
        claim_id(item['id'],selected,by_id)
        if item['action'] not in by_id[item['id']]['actions']:
            raise ValueError('Unknown action')
    for note in comments:
        object_fields(note,{'id':str,'text':str})
        claim_id(note['id'],noted,by_id)
        nonempty_text(note['text'])
    return items, comments


def annotate(run, notes):
    folder=run_path(run)
    notes=load(notes)
    if not isinstance(notes,list) or len(notes) > 1000:
        raise ValueError('Expected bounded observation list')
    staged = []
    for note in notes:
        object_fields(note,{'area':str,'title':str,'detail':str})
        for value in note.values():
            bounded_text(value,20000)
        area = {'Instructions':'Memory','Chats':'Interface'}.get(note['area'],note['area'])
        if area not in AREAS:
            raise ValueError('Unknown area')
        staged.append(dict(note,area=area,id=digest(note),source='Codex supplied note',folder='Review notes',actions=['Keep','Manual review'],origin='user-note',observed_at=now(),coverage='agent/user annotation; not independent live state'))
    current = load(folder/'findings.json')['items']
    render(folder,current+staged)
    print(folder/'report.html')


def ingest(run, notes):
    """Accept metadata only, preserving supplied provenance without certifying it."""
    folder=run_path(run)
    observations=load(notes)
    require_equal(type(observations),list,'Expected observations array')
    require_bound(len(observations),1000,'Observations exceed bound')
    allowed = {'area','id','title','origin','source','observed_at','window','coverage','metadata'}
    fields = {'status','updated_at','project','scheduled','enabled','model','run_counts','last_use','category','loaded','tool_count','recurring_tokens','deferred_tokens','input_tokens','cached_tokens','output_tokens','permissions','estimate_method'}
    staged = []
    schema=dict.fromkeys(allowed,str)
    schema['metadata']=dict
    for item in observations:
        object_fields(item,schema)
        require_equal(item['area'] in AREAS,True,'Unknown area')
        require_equal(item['origin'] in ORIGINS,True,'Unknown origin')
        for key in allowed-{'metadata'}:
            nonempty_text(item[key],1048576)
        meta = item['metadata']
        require_equal(bool(set(meta)-fields),False,'Only redacted metadata fields are accepted; no prompts/bodies/commands')
        require_bound(len(json.dumps(meta)),20000,'Metadata exceeds bound')
        row = {k:v for k,v in item.items() if k!='metadata'}
        row.update(id=digest([item['area'],item['source'],item['id']]),folder=meta.get('project') or 'Personal setup',actions=['Keep','Manual review'],detail=json.dumps(meta,ensure_ascii=False)+'\nSupplied provenance; current authority and semantic conclusions require Codex review.')
        staged.append(row)
    existing = load(folder/'observations.json') if (folder/'observations.json').exists() else []
    combined=load(folder/'findings.json')['items']+staged
    require_equal(len({f['id'] for f in combined}),len(combined),'Repeated observation IDs; refresh through a new audit')
    render(folder,combined)
    save(folder/'observations.json',existing+observations)
    print(folder/'report.html')
