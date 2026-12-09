"""macOS local-only execution boundary, verified with disposable canaries."""
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
DEPS=ROOT/'.tools/macos-deps'

def profile(source,work,guard,code=ROOT,deps=DEPS):
    python_root=Path(sys.base_prefix).resolve()
    roots={Path('/System'),Path('/usr'),python_root,source,work,guard,code,deps}
    # Legacy developer builds may use Homebrew dylibs; bundled builds never do.
    if python_root.is_relative_to(Path('/opt/homebrew')):roots.add(Path('/opt/homebrew'))
    blocked=[p for p in (Path('/opt'),Path('/usr/local'),Path('/Library/Frameworks/Python.framework')) if not python_root.is_relative_to(p)]
    exclusions='(deny file-read* '+' '.join('(subpath '+json.dumps(str(p))+')' for p in blocked)+' (literal "/usr/bin/python3"))'
    ancestors={p for root in roots for p in root.parents}
    reads=' '.join('(subpath '+json.dumps(str(p))+')' for p in sorted(roots))
    reads+=' '+' '.join('(literal '+json.dumps(str(p))+')' for p in sorted(ancestors))
    reads+=' '+' '.join('(literal '+json.dumps(p)+')' for p in ('/dev/null','/dev/random','/dev/urandom'))
    return ('(version 1)(deny default)(allow process*)(allow sysctl-read)'
            '(allow file-read* '+reads+')'
            '(allow file-write* (literal "/dev/null") (subpath '+json.dumps(str(work))+'))'+exclusions)

def spawn(source,work,guard,command,pass_fds=()):
    return subprocess.Popen(['/usr/bin/sandbox-exec','-p',profile(source,work,guard),
        sys.executable,'-B','-I','-S',*command],stdin=subprocess.PIPE,stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,close_fds=True,start_new_session=True,pass_fds=pass_fds,
        env={'PATH':'/usr/bin:/bin','LANG':'en_US.UTF-8','TMPDIR':str(work/'tmp')})
