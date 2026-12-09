"""Interactive persistent archive UI. No crypto imports or stored passwords."""
import fcntl
import os
from pathlib import Path
import re
import shutil
import signal
import socket
import stat
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'preview'))
from launcher import runtime_check,source_picker,private_base,password_prompt,event,send
from confinement import spawn


def lock_archive(archive):
    if archive.resolve()!=archive or not archive.is_dir() or archive.stat().st_uid!=os.getuid() or archive.stat().st_mode&0o077:
        raise RuntimeError('UNSAFE_ARCHIVE')
    marker=archive/'.batch-v1'
    if marker.is_symlink() or not marker.is_file() or marker.stat().st_size!=17 or marker.read_bytes()!=b'wamedia-batch-v1\n':
        raise RuntimeError('NOT_A_BATCH_ARCHIVE')
    fd=os.open(archive/'.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    try:
        st=os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_nlink!=1 or st.st_uid!=os.getuid() or st.st_mode&0o077:
            raise RuntimeError('UNSAFE_ARCHIVE_LOCK')
        try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise RuntimeError('ARCHIVE_ALREADY_OPEN') from None
    except BaseException:os.close(fd);raise
    return fd


def cleanup_scratch(archive):
    scratch=archive/'tmp'
    if scratch.is_symlink():raise RuntimeError('UNSAFE_SCRATCH')
    if scratch.exists():
        if not shutil.rmtree.avoids_symlink_attacks:raise RuntimeError('SAFE_CLEANUP_UNAVAILABLE')
        shutil.rmtree(scratch)


def choose_archive(base):
    mode=input('Type NEW for a complete inventory, or RESUME for an existing archive: ').strip()
    if mode=='NEW':
        archive=Path(tempfile.mkdtemp(prefix='batch-',dir=base))
        (archive/'.batch-v1').write_bytes(b'wamedia-batch-v1\n')
        return archive
    if mode!='RESUME':raise KeyboardInterrupt
    archives=sorted(p for p in base.iterdir() if re.fullmatch('batch-[a-z0-9_]+',p.name) and p.is_dir() and not p.is_symlink())
    if not archives:raise RuntimeError('NO_BATCH_ARCHIVES')
    for i,path in enumerate(archives,1):print(i,path.name)
    choice=int(input('Archive number to resume: '))
    if not 1<=choice<=len(archives):raise RuntimeError('INVALID_ARCHIVE_SELECTION')
    return archives[choice-1]


def main():
    os.umask(0o077)
    def cancel(signum,frame):raise KeyboardInterrupt
    for sig in (signal.SIGHUP,signal.SIGTERM):signal.signal(sig,cancel)
    runtime_check()
    print('Wamedia — complete inventory and resumable batch export\n')
    print('Select the same completed encrypted Finder backup when resuming. Source files are read-only; processing is local and offline.')
    print('The whole manifest and WhatsApp database family are decrypted privately. Only attachment IDs/paths are inventoried; no message export.')
    print('All reference rows are counted, including missing/unsupported entries. Photos/videos/GIFs: up to 8 GiB per file; larger files are explicitly excluded.')
    print('Manifest cap: 1 GiB; chat-family cap: 512 MiB each. The catalog retains attachment paths and verification evidence locally for resumption.')
    print('Verified files/catalog survive pause or failure. Temporary decrypted databases are removed on normal exit; abrupt OS failure may leave private scratch until resume.')
    source=source_picker();base=private_base(Path.home())
    if not all((source/name).is_file() for name in ('Manifest.db','Manifest.plist','Info.plist','Status.plist')):
        raise RuntimeError('SELECT_BACKUP_FOLDER_CONTAINING_MANIFEST')
    if source==base or source in base.parents or base in source.parents:raise RuntimeError('SOURCE_OUTPUT_OVERLAP')
    if shutil.disk_usage(base).free<4*1024**3:raise RuntimeError('NEED_4_GIB_FREE')
    archive=choose_archive(base);lock=lock_archive(archive)
    proc=None
    try:
        cleanup_scratch(archive)
        print('Local archive:',archive)
        print('Existing sample exports remain separate. Resume rechecks previously verified files before continuing.')
        if input('Type START to inventory/resume this source: ').strip()!='START':return 130
        password=password_prompt()
        with tempfile.TemporaryDirectory(prefix='controls-',dir=base) as folder,socket.socket() as server:
            controls=Path(folder);guard=controls/'read-only';guard.mkdir();(guard/'read-marker').write_bytes(b'INVENTED_READ_ONLY')
            outside=controls/'outside';outside.write_bytes(b'INVENTED_PRIVATE_CONTROL')
            server.bind(('127.0.0.1',0));server.listen(2)
            with socket.create_connection(server.getsockname(),timeout=1):peer,_=server.accept();peer.close()
            proc=spawn(source,archive,guard,[str(ROOT/'preview/batch_worker.py')],pass_fds=(lock,))
            send(proc,dict(source=str(source),work=str(archive),guard=str(guard),outside=str(outside),port=server.getsockname()[1],password=password,lock_fd=lock))
            del password
            seq=1;run=None
            while True:
                message=event(proc)
                if run is None:run=message['run_id']
                if message.get('protocol_version')!='1.0' or message['seq']!=seq or message['run_id']!=run:raise RuntimeError('INVALID_EVENT_SEQUENCE')
                seq+=1;kind=message['type'];data=message['data']
                if kind=='progress':
                    print('\r'+str(data.get('stage','working'))+': '+str(data.get('processed',data.get('verified',0)))+
                          '  inventoried: '+str(data.get('total',0))+'  pending: '+str(data.get('pending',0))+'  failed: '+str(data.get('failed',0))+' '*12,end='',flush=True)
                elif kind=='source_checked':
                    print('\nComplete inventory:',data['total'],'references;',data['outcomes'])
                    print('Verified:',data['verified'],'Pending:',data['pending'],'Failed:',data['failed'],'Skipped:',data['skipped'])
                    print('Pending bytes before deduplication:',data['pending_bytes'])
                elif kind=='action_required' and message['code']=='CHOOSE_BATCH':
                    choice=input('Export next N files (1–1000), ALL pending, RETRY pending+failed, or PAUSE: ').strip()
                    if choice=='PAUSE' or not choice:send(proc,{'operation':'cancel'})
                    else:
                        limit=0 if choice in ('ALL','RETRY') else int(choice)
                        if choice not in ('ALL','RETRY') and not 1<=limit<=1000:raise RuntimeError('INVALID_BATCH_SIZE')
                        send(proc,dict(operation='plan',limit=limit,retry_failed=choice=='RETRY'))
                elif kind=='action_required' and message['code']=='CONFIRM_EXPORT':
                    print('Plan:',data['files'],'references;',data['bytes_upper_bound'],'bytes before exact deduplication.')
                    print('Ctrl-C pauses; verified files are kept. Resume requires the same backup and its password again.')
                    send(proc,{'operation':'export' if input('Type EXPORT to start: ').strip()=='EXPORT' else 'cancel'})
                elif kind=='error':print('\nStopped:',message['code'])
                elif kind=='summary':
                    code=data['exit_code']
                    if proc.wait(timeout=10)!=code:raise RuntimeError('WORKER_EXIT_MISMATCH')
                    print('\nArchive state:',data.get('state','stopped'),'Verified:',data.get('verified',0),
                          'Pending:',data.get('pending',0),'Failed:',data.get('failed',0),'Skipped:',data.get('skipped',0))
                    print('Local archive retained:',archive)
                    print('Use RESUME to continue or retry failures. Only one copy is verified; keep originals on the iPhone.')
                    return code
    finally:
        if proc is not None:
            try:os.killpg(proc.pid,signal.SIGKILL)
            except ProcessLookupError:pass
            proc.wait(timeout=10)
            for stream in (proc.stdin,proc.stdout,proc.stderr):stream.close()
        try:cleanup_scratch(archive)
        finally:os.close(lock)


if __name__=='__main__':
    try:raise SystemExit(main())
    except KeyboardInterrupt:print('\nPaused. Verified files and catalog retained; choose RESUME next time.');raise SystemExit(130)
    except Exception as e:
        allowed={'ARCHIVE_ALREADY_OPEN','NOT_A_BATCH_ARCHIVE','NO_BATCH_ARCHIVES','UNSAFE_ARCHIVE','UNSAFE_ARCHIVE_LOCK',
                 'UNSAFE_SCRATCH','SAFE_CLEANUP_UNAVAILABLE','NEED_4_GIB_FREE','SELECT_BACKUP_FOLDER_CONTAINING_MANIFEST',
                 'SOURCE_OUTPUT_OVERLAP','INVALID_BATCH_SIZE','INVALID_ARCHIVE_SELECTION','INSTALLED_FILE_CHANGED',
                 'PYTHON_CHANGED','WORKER_TIMEOUT','WORKER_TERMINATED'}
        print('\nStopped:',str(e) if str(e) in allowed else 'BATCH_LAUNCHER_FAILURE')
        print('Archive retained; no complete-export claim. Check the selected archive/source before resuming.')
        raise SystemExit(1)
