"""Demonstrate audit, selection, preview, archive and undo on disposable data."""
import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode=True
SCRIPT=Path(__file__).with_name('detox.py')


def demonstrate(root):
    root=root.resolve(strict=True)
    home,project=root/'Demo home',root/'Demo project'
    home.mkdir();project.mkdir()
    env={k:v for k,v in os.environ.items() if not k.startswith('GIT_')}
    env.update(HOME=str(home),USERPROFILE=str(home),CODEX_HOME=str(home/'.codex'),PYTHONDONTWRITEBYTECODE='1')
    for base in [home,project]:
        skill=base/'.agents/skills/demo-rule';skill.mkdir(parents=True)
        (skill/'SKILL.md').write_text('---\nname: demo-rule\n---\nReview the demo inputs.\n')
        (skill/'helper.txt').write_text('Disposable fixture asset.\n')
    transcript=[]
    def call(*args):
        result=subprocess.run([sys.executable,'-B',str(SCRIPT),*map(str,args)],env=env,capture_output=True,text=True,check=True)
        transcript.append(dict(args=list(map(str,args)),stdout=result.stdout,stderr=result.stderr))
        return result.stdout.strip()
    report=Path(call('scan','--project',project));run=report.parent.name
    selection=call('select','--run',run,'--item',1)
    token=call('preview','--run',run,'--selection',selection).split()[-1]
    call('apply','--run',run,'--selection',selection,'--confirm',token)
    if (project/'.agents/skills/demo-rule').exists():
        raise RuntimeError('Demo archive did not remove project copy')
    call('undo','--run',run,'--confirm',token)
    if (project/'.agents/skills/demo-rule/helper.txt').read_text()!='Disposable fixture asset.\n':
        raise RuntimeError('Demo restoration lost fixture asset')
    summary=dict(fixture=True,report=str(report),run=run,result='archive and undo verified',transcript=transcript)
    (root/'demo-result.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in summary.items() if k!='transcript'},indent=2))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--keep',type=Path,help='Create a NEW directory retaining disposable fixture/report/evidence')
    args=parser.parse_args()
    if args.keep:
        root=args.keep.absolute()
        root.mkdir(parents=True,exist_ok=False)
        demonstrate(root)
    else:
        with tempfile.TemporaryDirectory(prefix='codex-detox-demo-') as directory:
            demonstrate(Path(directory))


if __name__=='__main__':
    main()
