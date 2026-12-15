"""Codex Detox public entry point; no account client or background execution."""
import argparse
import json
import sys
import uuid
from pathlib import Path

sys.dont_write_bytecode = True
from core import STATE, guarded, load, load_receipt, save, digest, run_path, now, require_equal, require_items
from inventory import skill_inventory, instruction_inventory, connector_inventory, finding
from review import render, annotate, ingest, decode_selection
from journal import archive, observed


def scan(project):
    project = guarded(project)
    if not project.is_dir():
        raise ValueError('Select an existing project folder')
    run = uuid.uuid4().hex
    folder = guarded(STATE/run)
    if folder.is_relative_to(project):
        raise ValueError('Private run storage must be outside the audited project; set CODEX_HOME')
    folder.mkdir(parents=True,mode=0o700)
    rows, actions = skill_inventory(project,run)
    rows += instruction_inventory(project) + connector_inventory(project)
    for area, detail in [('Interface','Chat/sidebar/artifact/mod metadata not supplied; no idle/unused inference.'),
                         ('Skills','Standard personal/project/ancestor stores inspected; host effective/plugin/custom inventory and use remain unknown.'),
                         ('Memory','Codex must assess meaning, conflicts, stale facts and important missing folder routes.'),
                         ('Schedules','Provider task/history/model evidence not supplied; no failing/stale inference.'),
                         ('Connectors','Configuration is not a live connection; loading/use/permission evidence unavailable.')]:
        rows.append(finding(area,'Coverage',detail,project))
    save(folder/'audit.json',dict(version=3,project=str(project),actions=actions))
    save(folder/'run.json',dict(run=run,project=str(project),observed_at=now(),host=sys.platform,scope=[str(project)],next='Review findings in Codex; no changes approved'))
    save(folder/'observations.json',[])
    render(folder,rows)
    save(STATE/'latest.json',{'run':run,'project':str(project)})
    print(folder/'report.html')


def list_actions(run):
    audit=load(run_path(run)/'audit.json')
    for index,action in enumerate(audit['actions'].values(),1):
        print(f'{index}. Archive {action["source"]}')
    if not audit['actions']:
        print('No eligible project archives. Review the five-area report for other outcomes.')


def select(run, item):
    folder=run_path(run)
    keys=list(load(folder/'audit.json')['actions'])
    require_items(item)
    require_equal(len(set(item)),len(item),'Use distinct listed item numbers')
    require_equal(set(item).issubset(range(1,len(keys)+1)),True,'Use listed item numbers')
    path=folder/('selection-'+uuid.uuid4().hex+'.json')
    save(path,dict(run=run,ids=[keys[n-1] for n in item]))
    print(path)


def status(run):
    folder=run_path(run)
    print(json.dumps(load(folder/'run.json'),indent=2))
    for file in ['receipt.json','fence.json']:
        if (folder/file).exists():
            print(file,json.dumps(load_receipt(folder/file),indent=2))
    receipt=folder/'receipt.json'
    if receipt.exists():
        record=load_receipt(receipt)
        if 'ids' in record:
            audit=load(folder/'audit.json')
            current={key:observed(audit['actions'][key],audit.get('version',1)==1) for key in record['ids']}
            print('Current paths: '+json.dumps(current,indent=2))


def latest():
    print(json.dumps(load(STATE/'latest.json'),indent=2))


def bind_archive(run, selection=None, undo=False):
    folder=run_path(run)
    audit=load(folder/'audit.json')
    binding=None
    if undo:
        receipt=load_receipt(folder/'receipt.json')
        ids=receipt['ids']
        binding=receipt.get('review_binding')
        comments=[]
    else:
        items,comments=decode_selection(folder,selection)
        ids=[item['id'] for item in items if item['action']=='Archive project copy']
        if load(selection).get('format')=='codex-detox-review-v2':
            binding=dict(revision=load(folder/'findings.json')['revision'],items=items,comments=comments)
    require_equal(set(ids).issubset(audit['actions']),True,'Unknown archive action')
    require_equal(len(set(ids)),len(ids),'Repeated archive action')
    plan=[audit['actions'][key] for key in ids]
    token=digest([run,ids,plan]+([binding] if binding else []))
    return dict(folder=folder,audit=audit,ids=ids,binding=binding,comments=comments,plan=plan,token=token)


def preview(run, selection):
    data=bind_archive(run,selection)
    audit,folder=data['audit'],data['folder']
    require_equal(audit.get('version'),3,'Old audit supports recovery only; scan again for new changes')
    current=skill_inventory(Path(audit['project']),run)[1]
    if any(current.get(key)!=audit['actions'][key] for key in data['ids']):
        raise ValueError('Sources changed; perform a fresh audit')
    print(json.dumps(dict(actions=data['plan'],all_comments=data['comments'],effect='Project-local availability removed; retained personal scope may differ. Backups support undo.'),indent=2))
    print('Confirmation:',data['token'])


def apply(run, selection, confirm):
    data=bind_archive(run,selection)
    require_items(data['ids'])
    require_equal(confirm,data['token'],'Preview exact plan and supply its confirmation')
    if data['audit'].get('version')!=3:
        require_equal(data['audit'].get('version'),2,'Old audit supports undo only')
        require_equal((data['folder']/'receipt.json').is_file(),True,'Old audit requires an existing bound receipt to resume')
    archive(data['folder'],data['audit'],data['ids'],confirm,binding=data['binding'])


def undo(run, confirm):
    data=bind_archive(run,undo=True)
    require_items(data['ids'])
    require_equal(confirm,data['token'],'Supply the original plan confirmation')
    archive(data['folder'],data['audit'],data['ids'],confirm,undo=True,binding=data['binding'])


COMMANDS={
    'scan':(scan,{'--project':dict(type=Path,default=Path.cwd())}),
    'latest':(latest,{}),
    'list':(list_actions,{}),
    'select':(select,{'--item':dict(type=int,action='append',required=True)}),
    'annotate':(annotate,{'--notes':dict(type=Path,required=True)}),
    'observe':(ingest,{'--notes':dict(type=Path,required=True)}),
    'status':(status,{}),
    'preview':(preview,{'--selection':dict(type=Path,required=True)}),
    'apply':(apply,{'--selection':dict(type=Path,required=True),'--confirm':dict(required=True)}),
    'undo':(undo,{'--confirm':dict(required=True)})}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    commands=parser.add_subparsers(required=True)
    for name,(callback,flags) in COMMANDS.items():
        command=commands.add_parser(name)
        command.set_defaults(callback=callback)
        if name not in {'scan','latest'}:
            command.add_argument('--run',required=True)
        for flag,options in flags.items():
            command.add_argument(flag,**options)
    arguments=vars(parser.parse_args())
    callback=arguments.pop('callback')
    callback(**arguments)


if __name__=='__main__':
    try:
        main()
    except (ValueError,OSError,KeyError,TypeError,UnicodeError) as exc:
        sys.exit(f'Detox stopped: {exc}')
