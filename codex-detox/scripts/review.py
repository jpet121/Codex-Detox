"""Bind review data to findings and render private offline reports."""
import hashlib
import html
import re
import json
import shutil
import sys
import tempfile
from pathlib import Path

from brief import load_findings
from core import exclusive_move, run_writer, guarded, ASSETS, digest, load, save, now, run_path, object_fields, require_equal, require_items, require_bound, claim_id, nonempty_text, bounded_text

AREAS = {'Interface','Memory','Skills','Connectors','Schedules'}
ORIGINS = {'local','config','live','cache','export','user-note'}


PUBLICATION = '.publication.json'
REPORT_FILES = {'findings.json', 'observations.json', 'report.html'}


def checksum(path):
    path = guarded(path)
    if not path.exists():
        return None
    if not path.is_file() or path.stat().st_nlink != 1:
        raise ValueError(f'Expected an unlinked regular file: {path}')
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def clean_stage(stage):
    try:
        shutil.rmtree(stage)
    except OSError as error:
        print(f'Warning: could not remove report staging directory {stage}: {error}', file=sys.stderr)


def recover_publication(folder, cleanup=True):
    """With the run lock held, undo a publication that never reached commit."""
    marker = guarded(folder/PUBLICATION)
    journal = load(marker)
    name = journal['stage']
    files = journal['files']
    if not re.fullmatch(r'\.publish-[a-z0-9_]+', name) or set(files) not in (
            REPORT_FILES, REPORT_FILES - {'observations.json'}):
        raise ValueError('Invalid report recovery journal. Preserve the run for inspection')
    stage = guarded(folder/name)
    conflict = f'Conflicting report edit. Preserve {stage}'
    for filename, (before, after) in files.items():
        target = folder/filename
        captured = stage/('live-'+filename)
        withdrawn = stage/('withdrawn-'+filename)
        for saved, expected in ((captured,before),(withdrawn,after)):
            if saved.exists():
                require_equal(checksum(saved), expected, conflict)
        current = checksum(target)
        if current == before:
            continue
        if current is not None:
            require_equal(current, after, conflict)
            exclusive_move(target, withdrawn)
            require_equal(checksum(withdrawn), after, conflict)
        elif not (captured.exists() or withdrawn.exists()):
            raise ValueError(conflict)
        if before is not None:
            old = stage/('old-'+filename)
            require_equal(checksum(old), before, f'Invalid recovery copy. Preserve {stage}')
            exclusive_move(old, target)
    for filename, (before, _) in files.items():
        require_equal(checksum(folder/filename), before, conflict)
    marker.unlink()
    if not cleanup:
        return
    # Only delete known staging files. Never sweep an interrupted directory.
    for filename, (_, after) in files.items():
        for prefix in ('', 'old-', 'live-', 'withdrawn-'):
            item = stage/(prefix+filename)
            expected = files[filename][0] if prefix in ('old-', 'live-') else after
            if expected is not None and checksum(item) == expected:
                item.unlink()
    try:
        stage.rmdir()
    except OSError:
        print(f'Warning: inspect remaining recovery files in {stage}', file=sys.stderr)


def generation(folder):
    return {name: checksum(folder/name) for name in REPORT_FILES}


def publish(folder, report, findings, observations, expected):
    """Removing the journal commits the generation. Until then backups survive exit."""
    stage = Path(tempfile.mkdtemp(dir=folder, prefix='.publish-'))
    marker = folder/PUBLICATION
    try:
        files = [stage/'findings.json']
        save(files[0], findings)
        if observations is not None:
            files.append(stage/'observations.json')
            save(files[-1], observations)
        files.append(stage/'report.html')
        files[-1].write_text(report, encoding='utf-8')
        versions = {}
        for file in files:
            target = folder/file.name
            before = expected[file.name]
            require_equal(checksum(target), before, f"Conflicting report edit at {target}")
            if before is not None:
                old = stage/('old-'+file.name)
                shutil.copy(target, old)
                require_equal(checksum(old), before, f'Conflicting report edit at {target}')
            versions[file.name] = [before, checksum(file)]
        save(marker, dict(stage=stage.name, files=versions), overwrite=False)
        for file in files:
            target = folder/file.name
            if expected[file.name] is not None:
                exclusive_move(target, stage/('live-'+file.name))
                require_equal(checksum(stage/('live-'+file.name)), expected[file.name],
                              f'Conflicting report edit. Preserve {stage}')
            exclusive_move(file, target)
        for name, (before, after) in versions.items():
            require_equal(checksum(folder/name), after, f'Conflicting report edit. Preserve {stage}')
            require_equal(checksum(stage/('live-'+name)), before, f'Conflicting report edit. Preserve {stage}')
        marker.unlink()
    except BaseException:
        if marker.exists():
            recover_publication(folder, cleanup=False)
        raise
    finally:
        if not marker.exists() and stage.exists():
            clean_stage(stage)


def render(folder, findings, observations=None, *, expected=None):
    require_equal(len({f['id'] for f in findings}),len(findings),'Unknown or repeated identifier')
    revision = digest(findings)
    data = json.dumps({'run':folder.name,'revision':revision,'findings':findings},ensure_ascii=True)
    data = data.replace('<','\\u003c').replace('>','\\u003e').replace('&','\\u0026')
    template = (ASSETS/'report.html').read_text(encoding='utf-8')
    for marker, content in [
        ('STYLE','<style>'+(ASSETS/'report.css').read_text(encoding='utf-8')+'</style>'),
        ('DATA','<script type="application/json" id="data">'+data+'</script>'),
        ('CODE','<script>'+(ASSETS/'report.js').read_text(encoding='utf-8')+'</script>'),
        ('SUMMARY',html.escape('\n'.join(f['title']+'\n'+f['detail'] for f in findings)))]:
        template = template.replace('<!--'+marker+'-->',content)
    publish(folder, template, {'revision': revision, 'items': findings}, observations, expected or dict.fromkeys(REPORT_FILES))


def decode_selection(folder, data):
    object_fields(data)
    if set(data)=={'run','ids'}:
        object_fields(data,'run', ids=list)
        require_items(data['ids'])
        require_equal(data['run'],folder.name,'Wrong run')
        allowed=load(folder/'audit.json')['actions']
        selected,items=set(),[]
        for key in data['ids']:
            nonempty_text(key,1048576)
            claim_id(key,selected,allowed)
            items.append(dict(id=key,action='Archive project copy'))
        return items,[]
    report = load_findings(folder)
    by_id = {f['id']:f for f in report['items']}
    object_fields(data,'format run findings_revision purpose', approval=type(None), items=list, comments=list)
    binding=tuple(data[k] for k in ['format','run','findings_revision','purpose','approval'])
    require_equal(binding,('codex-detox-review-v2',folder.name,report['revision'],'review-selection',None),'Wrong run/revision or purported approval')
    items,comments=data['items'],data['comments']
    selected, noted = set(), set()
    for item in items:
        object_fields(item,'id action')
        claim_id(item['id'],selected,by_id)
        if item['action'] not in by_id[item['id']]['actions']:
            raise ValueError('Unknown action')
    for note in comments:
        object_fields(note,'id text')
        claim_id(note['id'],noted,by_id)
        nonempty_text(note['text'])
        try:
            note['text'].encode('utf-8')
        except UnicodeEncodeError:
            raise ValueError('Invalid Unicode in review comment') from None
    return items, comments


@run_writer
def annotate(run, notes):
    folder=run_path(run)
    notes=load(notes)
    if not isinstance(notes,list) or len(notes) > 1000:
        raise ValueError('Expected bounded observation list')
    staged = []
    for note in notes:
        object_fields(note,'area title detail')
        for value in note.values():
            bounded_text(value,20000)
        area = {'Instructions':'Memory','Chats':'Interface'}.get(note['area'],note['area'])
        if area not in AREAS:
            raise ValueError('Unknown area')
        staged.append(dict(note,area=area,id=digest(note),source='Codex supplied note',folder='Review notes',actions=['Keep','Manual review'],origin='user-note',observed_at=now(),coverage='agent/user annotation; not independent live state'))
    expected = generation(folder)
    current = load_findings(folder)['items']
    render(folder,current+staged,expected=expected)
    print(folder/'report.html')


TEXT_FIELDS = {'status','updated_at','project','model','last_use','category','estimate_method'}
FLAGS = {'scheduled','enabled','loaded'}
COUNTS = {'tool_count','recurring_tokens','deferred_tokens','input_tokens','cached_tokens','output_tokens'}
RUN_FIELDS = {'total','succeeded','failed','skipped','pending','cancelled','success','failure','completed','errors'}


def validate_metadata(meta):
    require_bound(len(json.dumps(meta)), 20000, 'Metadata exceeds bound')
    for name, value in meta.items():
        if name in TEXT_FIELDS:
            valid = isinstance(value, str)
        elif name in FLAGS:
            valid = type(value) is bool
        elif name in COUNTS:
            valid = type(value) is int and value >= 0
        elif name == 'run_counts':
            valid = (type(value) is int and value >= 0) or (
                isinstance(value, dict) and value.keys() <= RUN_FIELDS
                and all(type(n) is int and n >= 0 for n in value.values()))
        elif name == 'permissions':
            valid = isinstance(value, str) or (
                isinstance(value, list) and all(isinstance(v, str) for v in value))
        else:
            valid = False
        if not valid:
            raise ValueError('Expected typed redacted metadata. No prompts, bodies or commands')


@run_writer
def ingest(run, notes):
    """Accept metadata only; retain supplied provenance without certifying it."""
    folder=run_path(run)
    observations=load(notes)
    require_equal(type(observations),list,'Expected observations array')
    require_bound(len(observations),1000,'Observations exceed bound')
    staged = []
    schema=dict.fromkeys(['area','id','title','origin','source','observed_at','window','coverage'],str)
    schema['metadata']=dict
    for item in observations:
        object_fields(item,schema)
        require_equal(item['area'] in AREAS,True,'Unknown area')
        require_equal(item['origin'] in ORIGINS,True,'Unknown origin')
        for key in schema.keys()-{'metadata'}:
            nonempty_text(item[key],1048576)
        meta = item['metadata']
        validate_metadata(meta)
        project = meta.get('project', '')
        row = {k:v for k,v in item.items() if k!='metadata'}
        row.update(id=digest([item['area'],item['source'],item['id']]),folder=project or 'Personal setup',actions=['Keep','Manual review'],detail=json.dumps(meta,ensure_ascii=False)+'\nSupplied provenance; current authority and semantic conclusions require Codex review.')
        staged.append(row)
    expected = generation(folder)
    existing = load(folder/'observations.json') if (folder/'observations.json').exists() else []
    combined=load_findings(folder)['items']+staged
    require_equal(len({f['id'] for f in combined}),len(combined),'Repeated observation IDs; refresh through a new audit')
    render(folder, combined, existing+observations, expected=expected)
    print(folder/'report.html')
