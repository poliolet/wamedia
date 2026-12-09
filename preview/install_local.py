"""Install the reviewed private preview offline; never downloads or reads backups."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[1]

def launcher_text(executable,entry):
    def quote(value):return "'"+str(value).replace("'","'\\''")+"'"
    return '#!/bin/zsh\n'+quote(executable)+' -I -S '+quote(entry)+'\npreview_exit=$?\necho "Preview finished (exit $preview_exit). Press Enter to close."\nread -r reply\nexit "$preview_exit"\n'


def main():
    os.umask(0o077)
    base=Path.home()/'Library/Application Support/Wamedia Preview'
    if any(p.is_symlink() for p in (base,*base.parents)):raise RuntimeError('INSTALL_ROOT_REDIRECTED')
    base.mkdir(mode=0o700,parents=True,exist_ok=True)
    if base.stat().st_uid!=os.getuid():raise RuntimeError('INSTALL_OWNER')
    destination=base/'app'
    if destination.exists() or destination.is_symlink():raise RuntimeError('EXISTING_INSTALL_REQUIRES_REVIEW')
    launcher=base/'Launch Wamedia.command'
    if launcher.exists() or launcher.is_symlink():raise RuntimeError('LAUNCHER_EXISTS')
    stage=Path(tempfile.mkdtemp(prefix='install-',dir=base))
    try:
        for relative in ('preview/core.py','preview/worker.py','preview/confinement.py','preview/launcher.py',
                'preview/batch.py','preview/batch_worker.py','preview/batch_launcher.py',
                'preview/diagnose_mp4.py',
                'src/wamedia_spike/migrations/001_initial.sql','src/wamedia_spike/migrations/002_preview_scope.sql',
                'src/wamedia_spike/migrations/003_batch_archive.sql',
                'locks/macos-preview-dependencies.json'):
            target=stage/relative;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/relative,target)
        shutil.copytree(ROOT/'.tools/macos-deps',stage/'.tools/macos-deps',ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
        hashes={str(p.relative_to(stage)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(stage.rglob('*')) if p.is_file()}
        lock={'python_sha256':hashlib.sha256(Path(sys.executable).resolve().read_bytes()).hexdigest(),
              'python_version':sys.version.split()[0],'files':hashes}
        (stage/'locks/macos-preview-installed.json').write_text(json.dumps(lock,indent=2)+'\n')
        # Reserve both destinations exclusively before promoting owned files.
        with launcher.open('x') as launch_file:
            try:
                destination.mkdir(mode=0o700)
                stage.rename(destination)
                launch_file.write(launcher_text(sys.executable,destination/'preview/batch_launcher.py'))
                launch_file.flush();os.fsync(launch_file.fileno())
            except Exception:
                launcher.unlink()
                raise
        launcher.chmod(0o700)
    finally:
        if stage.exists():shutil.rmtree(stage)
    print('Installed private local preview:',launcher)

if __name__=='__main__':main()
