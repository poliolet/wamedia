"""Relocated invented-data acceptance with external Python/Homebrew access denied.

This is an enforced isolation test on the current Mac, not a clean-OS VM test.
Only disposable fixtures are used. The installed app and its storage are untouched.
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def policy(bundle, canary):
    denied = ['/opt', '/usr/local', '/Library/Frameworks/Python.framework',
              '/Library/Developer', '/Applications/Xcode.app',
              str(Path.home() / 'Library/Application Support/Wamedia Preview'), str(canary)]
    paths = ' '.join('(subpath '+json.dumps(p)+')' for p in denied)
    # Block reads/executes of system Python too, but leave other OS tools usable.
    return ('(version 1)(allow default)(deny file-read* '+paths+
            ' (literal "/usr/bin/python3"))'
            '(deny process-exec '+paths+' (literal "/usr/bin/python3"))')


def run(bundle, evidence):
    evidence.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory(prefix='wamedia-portable-acceptance-',dir='/private/tmp') as folder:
        temp = Path(folder)
        moved = temp / 'Relocated app with spaces' / 'Wamedia.app'
        moved.parent.mkdir()
        shutil.copytree(bundle, moved, symlinks=True)
        resources = moved / 'Contents/Resources'
        config = json.loads((resources / 'runtime-config.json').read_text())
        assert config['mode'] == 'bundled' and 'python' not in config
        python = resources / config['python_relative']
        canary = temp / 'forbidden-external-runtime'
        canary.write_text('INVENTED')
        sandbox = temp / 'no-host-runtime.sb'
        sandbox.write_text(policy(moved,canary))
        home = temp / 'empty-home'; home.mkdir()
        env = dict(PATH='/usr/bin:/bin', HOME=str(home), TMPDIR=str(temp), LANG='en_US.UTF-8')
        prefix = ['/usr/bin/sandbox-exec','-f',str(sandbox)]
        check = '''import sys, pathlib, sqlite3, ssl, zlib, bz2, lzma, subprocess, json
root=pathlib.Path(sys.argv[1]);sys.path.insert(0,str(root/'runtime/.tools/macos-deps'))
import Crypto.Cipher.AES, iphone_backup_decrypt
assert pathlib.Path(sys.base_prefix).resolve()==(root/'python').resolve()
for item in sys.path:
 assert not item or pathlib.Path(item).resolve().is_relative_to(root)
try:pathlib.Path(sys.argv[2]).read_bytes()
except PermissionError:pass
else:raise AssertionError('EXTERNAL_READ_NOT_BLOCKED')
for candidate in ('/opt/homebrew/bin/python3','/usr/local/bin/python3','/usr/bin/python3'):
 try:subprocess.run([candidate,'-c','pass'],check=True,capture_output=True)
 except (OSError,subprocess.CalledProcessError):pass
 else:raise AssertionError('EXTERNAL_EXECUTION_NOT_BLOCKED')
print(json.dumps(dict(python=sys.version.split()[0],sqlite=sqlite3.sqlite_version,external_runtime_denied=True)))
'''
        probe = subprocess.run([*prefix,str(python),'-B','-I','-S','-c',check,str(resources),str(canary)],env=env,capture_output=True,text=True,timeout=60)
        (evidence/'isolation.json').write_text(probe.stdout)
        (evidence/'isolation.stderr').write_text(probe.stderr)
        if probe.returncode:raise RuntimeError('PORTABLE_ISOLATION_FAILED')
        native = subprocess.run([*prefix,str(moved/'Contents/MacOS/Wamedia'),'--runtime-smoke',str(evidence/'native-bridge.json')],
                                env=env,capture_output=True,text=True,timeout=60)
        (evidence/'native-bridge.stderr').write_text(native.stderr)
        if native.returncode:raise RuntimeError('PORTABLE_NATIVE_BRIDGE_FAILED')
        # macOS disallows sandbox-exec inside an existing Seatbelt sandbox.
        # Test the broker startup above with external runtimes denied. Run the
        # end-to-end harness without the outer profile: each extraction worker
        # uses its own deny-default profile, allowing only the bundled Python.
        smoke = subprocess.run([str(python),'-B','-I','-S',str(ROOT/'macos/smoke.py'),str(moved)],
                               env=env,capture_output=True,text=True,timeout=600)
        (evidence/'broker-smoke.json').write_text(smoke.stdout)
        (evidence/'broker-smoke.stderr').write_text(smoke.stderr)
        if smoke.returncode:raise RuntimeError('PORTABLE_BROKER_SMOKE_FAILED')
        subprocess.run(['/usr/bin/codesign','--verify','--deep','--strict',str(moved)],check=True)
        result=dict(result='passed',relocated=True,broker_external_runtime_denied=True,workers_deny_default=True,empty_home=True,
                    personal_data_accessed=False,clean_os_vm_tested=False)
        (evidence/'summary.json').write_text(json.dumps(result,indent=2)+'\n')
        print(json.dumps(result))


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('bundle',type=Path);parser.add_argument('evidence',type=Path)
    args=parser.parse_args();run(args.bundle.resolve(),args.evidence.resolve())
