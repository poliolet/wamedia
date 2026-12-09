"""Actual batch launcher lifetime tests on a strictly invented source."""
import builtins
from pathlib import Path
import sys
import time
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'preview'))
import batch_launcher as launcher

base=Path(sys.argv[1]).resolve()
if base.parent!=Path('/private/tmp') or not base.name.startswith('wamedia-batch-smoke-'):
    raise SystemExit('INVENTED_ROOT_REQUIRED')
mode=sys.argv[3] if len(sys.argv)>3 else 'wait'
case=base/sys.argv[2];case.mkdir(exist_ok=True)
original_spawn=launcher.spawn
def spawn(*args,**kwargs):
    child=original_spawn(*args,**kwargs)
    (case/'worker-pid').write_text(str(child.pid))
    return child
def answer(prompt):
    if 'Type NEW' in prompt:return 'RESUME' if mode=='resume-all' else 'NEW'
    if 'Archive number' in prompt:return '1'
    if 'START' in prompt:return 'START'
    if 'Export next' in prompt:
        if mode=='export-one':return '1'
        if mode=='resume-all':return 'ALL'
        (case/'ready').write_text('INVENTED_READY')
        while True:time.sleep(0.1)
    if 'Type EXPORT' in prompt:return 'EXPORT'
    raise AssertionError('UNEXPECTED_PROMPT')
launcher.spawn=spawn
launcher.runtime_check=lambda:None
launcher.source_picker=lambda:base/'source'
launcher.password_prompt=lambda:(bytes(range(33,65))+b'fixture').decode()
try:
    with patch.object(Path,'home',return_value=case),patch.object(builtins,'input',side_effect=answer):
        raise SystemExit(launcher.main())
except KeyboardInterrupt:raise SystemExit(130)
