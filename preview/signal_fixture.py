"""Exercise launcher shutdown using only the native smoke test's invented source."""
import builtins
import os
from pathlib import Path
import sys
import time
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'preview'))
import launcher

base=Path(sys.argv[1]).resolve()
if base.parent!=Path('/private/tmp') or not base.name.startswith('wamedia-native-smoke-'):
    raise SystemExit('INVENTED_ROOT_REQUIRED')
case=base/sys.argv[2];case.mkdir()
original_spawn=launcher.spawn
def spawn(*args):
    child=original_spawn(*args)
    (case/'worker-pid').write_text(str(child.pid))
    return child
def answer(prompt):
    if 'START' in prompt:return 'START'
    if 'Choose up to' in prompt:
        (case/'ready').write_text('INVENTED_READY')
        while True:time.sleep(0.1)
    raise AssertionError('UNEXPECTED_PROMPT')
launcher.spawn=spawn
launcher.runtime_check=lambda:None
launcher.source_picker=lambda:base/'source'
launcher.password_prompt=lambda:(bytes(range(33,65))+b'fixture').decode()
try:
    with patch.object(Path,'home',return_value=case),patch.object(builtins,'input',side_effect=answer):
        raise SystemExit(launcher.main())
except KeyboardInterrupt:raise SystemExit(130)
