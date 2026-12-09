"""Interactive local preview. This process never imports backup/crypto dependencies."""
import getpass
import hashlib
import json
import os
from pathlib import Path
import select
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import warnings

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'preview'))
from confinement import spawn

def runtime_check():
    lock=json.loads((ROOT/'locks/macos-preview-installed.json').read_text())
    for relative,digest in lock['files'].items():
        path=ROOT/relative
        if path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest()!=digest:
            raise RuntimeError('INSTALLED_FILE_CHANGED')
    if hashlib.sha256(Path(sys.executable).resolve().read_bytes()).hexdigest()!=lock['python_sha256']:
        raise RuntimeError('PYTHON_CHANGED')
    if 'python_files' in lock:
        home=ROOT.parent/'python'
        for relative,digest in lock['python_files'].items():
            path=home/relative
            if path.is_symlink() or not path.resolve().is_relative_to(home.resolve()) or hashlib.sha256(path.read_bytes()).hexdigest()!=digest:
                raise RuntimeError('BUNDLED_PYTHON_CHANGED')
        for relative,target in lock['python_links'].items():
            path=home/relative
            if not path.is_symlink() or os.readlink(path)!=target or not path.resolve().is_relative_to(home.resolve()):
                raise RuntimeError('BUNDLED_PYTHON_CHANGED')

def source_picker():
    script='POSIX path of (choose folder with prompt "Select one completed encrypted Finder backup folder (contains Manifest.db).")'
    r=subprocess.run(['/usr/bin/osascript','-e',script],capture_output=True,text=True)
    if r.returncode: raise KeyboardInterrupt
    p=Path(r.stdout.strip()).absolute()
    if p!=p.resolve() or not p.is_dir(): raise RuntimeError('SOURCE_SYMLINK_OR_MISSING')
    return p

def event(proc,timeout=1800):
    deadline=time.monotonic()+timeout
    # Unbuffered pipe + byte reads avoid hidden buffered lines after select().
    raw=bytearray()
    while time.monotonic()<deadline:
        ready,_,_=select.select([proc.stdout,proc.stderr],[],[],1)
        for stream in ready:
            data=os.read(stream.fileno(),1 if stream is proc.stdout else 4096)
            if stream is proc.stderr and data: raise RuntimeError('WORKER_DIAGNOSTIC_REDACTED')
            if stream is proc.stdout:
                if not data: raise RuntimeError('WORKER_TERMINATED')
                raw.extend(data)
                if len(raw)>65536: raise RuntimeError('EVENT_LIMIT')
                if data==b'\n': return json.loads(raw)
        if proc.poll() is not None and not ready: raise RuntimeError('WORKER_TERMINATED')
    raise RuntimeError('WORKER_TIMEOUT')

def send(proc,payload):
    proc.stdin.write(json.dumps(payload).encode()+b'\n');proc.stdin.flush()

def private_base(home):
    base=home/'Library/Application Support/Wamedia Preview/Jobs'
    if any(p.is_symlink() for p in (base,*base.parents)):
        raise RuntimeError('PRIVATE_STORAGE_REDIRECTED')
    base.mkdir(mode=0o700,parents=True,exist_ok=True)
    if base!=base.resolve() or base.stat().st_uid!=os.getuid() or base.stat().st_mode & 0o077:
        raise RuntimeError('PRIVATE_STORAGE_PERMISSIONS')
    return base

def password_prompt():
    if not sys.stdin.isatty() or not sys.stderr.isatty():
        raise RuntimeError('INTERACTIVE_TERMINAL_REQUIRED')
    with warnings.catch_warnings():
        warnings.simplefilter('error',getpass.GetPassWarning)
        return getpass.getpass('Backup password (not stored): ')

def verified_exit(summary,actual):
    if actual!=summary['exit_code']: raise RuntimeError('WORKER_EXIT_MISMATCH')
    return actual==0 and summary['exported']>0

def main():
    os.umask(0o077)
    def cancel(signum,frame): raise KeyboardInterrupt
    for sig in (signal.SIGHUP,signal.SIGTERM): signal.signal(sig,cancel)
    runtime_check()
    print('Wamedia — local extraction preview\n')
    print('This preview reads one completed encrypted backup. It decrypts the whole manifest and WhatsApp database, but queries only attachment IDs and paths.')
    print('Preview sample: up to 100 references with media paths, highest row IDs first; not a complete inventory or guaranteed date order.')
    print('Limits: 5 selected photos/videos/GIFs; 128 MiB each. No source/device changes, uploads or cleanup guidance.')
    print('Database/WAL/SHM are read from private derivatives. Incomplete families or rollback journals stop explicitly.')
    source=source_picker()
    base=private_base(Path.home())
    if source==base or source in base.parents or base in source.parents: raise RuntimeError('SOURCE_OUTPUT_OVERLAP')
    if shutil.disk_usage(base).free<4*1024**3: raise RuntimeError('NEED_4_GIB_FREE')
    print('Index limits: 1 GiB manifest; 512 MiB per chat database-family file. Reading a large index can take several minutes.')
    print('Selected source:',source)
    print('Verified exports and catalog remain in a new private local job under:',base)
    print('Decrypted working databases are removed when the process ends. Export files/catalog remain only after verified success.')
    if input('Type START to inventory this source: ').strip()!='START': return 130
    password=password_prompt()
    work=Path(tempfile.mkdtemp(prefix='run-',dir=base))
    proc=None;successful=False
    try:
        with tempfile.TemporaryDirectory(prefix='controls-',dir=base) as controls, socket.socket() as server:
            controls=Path(controls);guard=controls/'read-only';guard.mkdir()
            (guard/'read-marker').write_bytes(b'INVENTED_READ_ONLY')
            outside=controls/'outside';outside.write_bytes(b'INVENTED_PRIVATE_CONTROL')
            server.bind(('127.0.0.1',0));server.listen(2)
            with socket.create_connection(server.getsockname(),timeout=1):
                peer,_=server.accept();peer.close()
            proc=spawn(source,work,guard,[str(ROOT/'preview/worker.py')])
            send(proc,{'source':str(source),'work':str(work),'guard':str(guard),'outside':str(outside),'port':server.getsockname()[1],'password':password})
            del password
            items=[];expected_seq=1;run_id=None
            while True:
                msg=event(proc)
                if run_id is None: run_id=msg['run_id']
                if msg['seq']!=expected_seq or msg.get('protocol_version')!='1.0' or msg['run_id']!=run_id:
                    raise RuntimeError('INVALID_EVENT_SEQUENCE')
                expected_seq+=1
                kind=msg['type'];data=msg['data']
                if kind=='occurrence_found': items.append(data)
                elif kind=='source_checked':
                    if data.get('chat_manifest_size_mismatch'):
                        print('Chat database: manifest size differs; encrypted length, padding and SQLite integrity checks passed.')
                    print('Sample only:',data['candidates'],'references with media paths;',data['counts'])
                    print('More references outside this sample:', 'yes' if data.get('more_references') else 'no')
                    print('Counts apply only to this sample. Rows without media paths were not inventoried.')
                elif kind=='action_required':
                    available=[i for i in items if i['status']=='available']
                    print('Available candidates (type inferred from filename until extraction):')
                    for i in available: print(f"{i['ordinal']:5d}  {i['kind']:6s}  {i['size']/1024/1024:.2f} MiB")
                    text=input('Choose up to 5 numbers separated by commas, or press Enter to cancel: ').strip()
                    if not text: send(proc,{'operation':'cancel'});continue
                    ordinals=[int(v.strip()) for v in text.split(',')]
                    chosen=[i for i in available if i['ordinal'] in ordinals]
                    if len(set(ordinals))!=len(ordinals) or len(chosen)!=len(ordinals) or not 1<=len(chosen)<=5:
                        raise RuntimeError('INVALID_SELECTION')
                    print('Export plan:',len(chosen),'files,',sum(i['size'] for i in chosen),'bytes maximum.')
                    if input('Type EXPORT to write and verify this plan: ').strip()!='EXPORT': send(proc,{'operation':'cancel'})
                    else: send(proc,{'operation':'export','ids':[i['id'] for i in chosen]})
                elif kind=='error': print('Stopped:',msg['code'])
                elif kind=='copy_verified': print('Verified:',data['exported'],'selected files;',data['unique_assets'],'unique assets.')
                elif kind=='summary':
                    code=data['exit_code']
                    actual=proc.wait(timeout=10)
                    successful=verified_exit(data,actual)
                    if successful:
                        print('Verified exports:',work/'exports')
                        print('Local catalog:',work/'catalog.sqlite')
                        print('Only one archive copy is verified. Keep the originals on the iPhone.')
                    return code
    finally:
        if proc is not None:
            try: os.killpg(proc.pid,signal.SIGKILL)
            except ProcessLookupError: pass
            proc.wait(timeout=10)
            for stream in (proc.stdin,proc.stdout,proc.stderr): stream.close()
        if successful:
            for child in work.iterdir():
                if child.name not in ('exports','catalog.sqlite'):
                    if child.is_dir(): shutil.rmtree(child)
                    else: child.unlink()
        else: shutil.rmtree(work)

if __name__=='__main__':
    try: raise SystemExit(main())
    except KeyboardInterrupt: print('\nCancelled.');raise SystemExit(130)
    except Exception: print('Stopped safely. No successful export was recorded. Retry only after checking the selected backup and local setup.');raise SystemExit(1)
