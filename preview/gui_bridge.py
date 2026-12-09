"""Local JSONL UI broker. Secrets use stdin only; extraction stays confined."""
from contextlib import closing
import json
import os
from pathlib import Path
import re
import resource
import selectors
import shutil
import signal
import socket
import sqlite3
import sys
import tempfile
import uuid

# The broker also runs outside the worker sandbox. Never let Python imports
# add cache files to the signed application bundle, even for direct callers.
sys.dont_write_bytecode=True
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'preview'))
from launcher import runtime_check,send
from batch_launcher import lock_archive,cleanup_scratch
from confinement import spawn


def emit(kind,**data):
    print(json.dumps(dict(type=kind,data=data)),flush=True)


def private_directory(path):
    if any(p.is_symlink() for p in (path,*path.parents)):raise ValueError('UNSAFE_DIRECTORY')
    path.mkdir(mode=0o700,parents=True,exist_ok=True)
    if path.resolve()!=path or path.stat().st_uid!=os.getuid() or path.stat().st_mode&0o077:
        raise ValueError('UNSAFE_DIRECTORY')
    return path


def roots():
    # An explicit root also supports disposable integration fixtures. The app
    # always supplies its private Application Support storage, never a backup.
    base=Path(sys.argv[1]) if len(sys.argv)==2 else Path.home()/'Library/Application Support/Wamedia Preview'
    private_directory(base)
    return private_directory(base/'Jobs'),private_directory(base/'Comparisons')


def selected_archive(value,jobs):
    path=Path(value)
    if path.parent!=jobs or not re.fullmatch(r'batch-[a-z0-9_]+',path.name):raise ValueError('INVALID_ARCHIVE_SELECTION')
    if path.resolve()!=path or path.is_symlink() or not path.is_dir():raise ValueError('INVALID_ARCHIVE_SELECTION')
    return path


def list_archives(jobs,comparisons):
    archives=[];reports=[]
    for path in sorted(jobs.iterdir(),key=lambda p:p.name):
        if not re.fullmatch(r'batch-[a-z0-9_]+',path.name) or path.is_symlink() or not path.is_dir():continue
        if path.stat().st_uid!=os.getuid() or path.stat().st_mode&0o077:continue
        entry=dict(path=str(path),name=path.name,verified=0,pending=0,failed=0,skipped=0,assets=0)
        catalog=path/'catalog.sqlite'
        if catalog.is_file() and not catalog.is_symlink():
            try:
                with closing(sqlite3.connect(catalog.as_uri()+'?mode=ro',uri=True,timeout=1)) as db:
                    db.execute('PRAGMA query_only=ON');db.execute('PRAGMA trusted_schema=OFF')
                    entry.update(dict(db.execute('SELECT phase,count(*) FROM archive_entries GROUP BY phase')))
                    entry['assets']=db.execute('SELECT count(*) FROM assets').fetchone()[0]
            except sqlite3.Error:entry['unavailable']=True
        archives.append(entry)
    for path in sorted(comparisons.iterdir(),key=lambda p:(p.lstat().st_mtime_ns,p.name),reverse=True):
        if path.is_symlink() or not path.is_dir():continue
        try:
            if (path/'private-context.json').is_symlink():continue
            context=json.loads((path/'private-context.json').read_text())
            selected_archive(context['archive'],jobs)
            if (path/'review.json').is_file() and not (path/'review.json').is_symlink():
                reports.append(dict(path=str(path),name=path.name,archive=context['archive']))
        except (OSError,ValueError,KeyError):continue
    emit('archives',archives=archives,reports=reports)


class Lines:
    def __init__(self,limit):self.data=bytearray();self.limit=limit
    def feed(self,data):
        self.data.extend(data);result=[]
        while b'\n' in self.data:
            at=self.data.index(b'\n')
            if at>self.limit:raise ValueError('MESSAGE_LIMIT')
            line=bytes(self.data[:at]);del self.data[:at+1]
            value=json.loads(line)
            if not isinstance(value,dict):raise ValueError('INVALID_MESSAGE')
            result.append(value)
        if len(self.data)>self.limit:raise ValueError('MESSAGE_LIMIT')
        return result


def extract(request,jobs):
    source=Path(request['source'])
    if source.resolve()!=source or not source.is_dir() or not all((source/n).is_file() for n in ('Manifest.db','Manifest.plist','Status.plist','Info.plist')):
        raise ValueError('SELECT_BACKUP_FOLDER_CONTAINING_MANIFEST')
    if source==jobs or source in jobs.parents or jobs in source.parents:raise ValueError('SOURCE_OUTPUT_OVERLAP')
    if shutil.disk_usage(jobs).free<4*1024**3:raise ValueError('NEED_4_GIB_FREE')
    if request.get('archive'):
        archive=selected_archive(request['archive'],jobs)
    else:
        archive=Path(tempfile.mkdtemp(prefix='batch-',dir=jobs));(archive/'.batch-v1').write_bytes(b'wamedia-batch-v1\n')
    lock=lock_archive(archive);proc=None
    try:
        cleanup_scratch(archive)
        emit('archive_selected',path=str(archive))
        with tempfile.TemporaryDirectory(prefix='controls-',dir=jobs.parent) as folder,socket.socket() as server:
            controls=Path(folder);guard=controls/'guard';guard.mkdir();(guard/'read-marker').write_bytes(b'INVENTED_READ_ONLY')
            outside=controls/'outside';outside.write_bytes(b'INVENTED_PRIVATE_CONTROL')
            server.bind(('127.0.0.1',0));server.listen(2)
            with socket.create_connection(server.getsockname(),timeout=1):peer,_=server.accept();peer.close()
            proc=spawn(source,archive,guard,[str(ROOT/'preview/batch_worker.py')],pass_fds=(lock,))
            send(proc,dict(source=str(source),work=str(archive),guard=str(guard),outside=str(outside),port=server.getsockname()[1],password=request.pop('password'),lock_fd=lock))
            with selectors.DefaultSelector() as selector:
                selector.register(sys.stdin.fileno(),selectors.EVENT_READ,'input')
                selector.register(proc.stdout.fileno(),selectors.EVENT_READ,'output')
                selector.register(proc.stderr.fileno(),selectors.EVENT_READ,'error')
                buffers={'input':Lines(16384),'output':Lines(65536)}
                seq=1;run=None;phase='working'
                while True:
                    for key,_ in selector.select(timeout=1):
                        data=os.read(key.fd,4096)
                        if key.data=='error':
                            if data:raise ValueError('WORKER_DIAGNOSTIC_REDACTED')
                            selector.unregister(key.fd);continue
                        if not data:
                            if key.data=='input':raise KeyboardInterrupt
                            raise ValueError('WORKER_TERMINATED')
                        for message in buffers[key.data].feed(data):
                            if key.data=='input':
                                operation=message.get('operation')
                                if operation=='stop':raise KeyboardInterrupt
                                if (operation=='plan' and phase!='CHOOSE_BATCH') or (operation=='export' and phase!='CONFIRM_EXPORT') or operation not in ('plan','export'):
                                    raise ValueError('INVALID_UI_STATE')
                                send(proc,message);phase='working'
                            else:
                                if run is None:run=message.get('run_id')
                                if message.get('protocol_version')!='1.0' or message.get('seq')!=seq or message.get('run_id')!=run:
                                    raise ValueError('INVALID_EVENT_SEQUENCE')
                                seq+=1
                                if message['type']=='action_required':phase=message['code']
                                if message['type']=='summary':
                                    if proc.wait(timeout=10)!=message['data']['exit_code']:raise ValueError('WORKER_EXIT_MISMATCH')
                                    print(json.dumps(message),flush=True);return
                                print(json.dumps(message),flush=True)
    finally:
        # A second pause/termination signal must not interrupt worker reaping
        # or leave the inherited archive lease behind during cleanup.
        for sig in (signal.SIGTERM,signal.SIGHUP):signal.signal(sig,signal.SIG_IGN)
        if proc is not None:
            if proc.poll() is None:
                os.killpg(proc.pid,signal.SIGTERM)
                try:proc.wait(timeout=5)
                except Exception:os.killpg(proc.pid,signal.SIGKILL);proc.wait()
            for stream in (proc.stdin,proc.stdout,proc.stderr):stream.close()
        try:cleanup_scratch(archive)
        finally:os.close(lock)


def main():
    os.umask(0o077)
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    for sig in (signal.SIGTERM,signal.SIGHUP):signal.signal(sig,lambda *_:(_ for _ in ()).throw(KeyboardInterrupt()))
    runtime_check()
    # Unbuffered initial read avoids prefetching later UI commands away from
    # the selector. No password is ever saved, logged or put in argv/env.
    raw=bytearray()
    while not raw.endswith(b'\n'):
        part=os.read(sys.stdin.fileno(),1)
        if not part:raise KeyboardInterrupt
        raw.extend(part)
        if len(raw)>16*1024*1024:raise ValueError('MESSAGE_LIMIT')
    request=json.loads(raw);del raw
    jobs,comparisons=roots();operation=request.get('operation')
    if operation=='list':list_archives(jobs,comparisons)
    elif operation=='extract':extract(request,jobs)
    elif operation.startswith('preservation_'):
        from preservation import dispatch
        dispatch(request,selected_archive(request['archive'],jobs),jobs.parent/'Preservation',emit)
    elif operation=='prepare_comparison':
        archive=selected_archive(request['archive'],jobs)
        sys.path.insert(0,str(ROOT/'preview/photos'));import report
        output=comparisons/('photos-'+uuid.uuid4().hex)
        result=report.prepare(archive,output,lambda done,total:emit('verification_progress',done=done,total=total))
        emit('comparison_prepared',path=str(output),**result)
    elif operation=='render_comparison':
        path=Path(request['path'])
        if path.parent!=comparisons or path.resolve()!=path:raise ValueError('INVALID_COMPARISON')
        sys.path.insert(0,str(ROOT/'preview/photos'));import report
        emit('comparison_rendered',path=str(path),**report.render(path,request.get('language','ca')))
    else:raise ValueError('INVALID_OPERATION')


if __name__=='__main__':
    try:main()
    except (KeyboardInterrupt,BrokenPipeError):
        try:emit('paused',code='PAUSED')
        except BrokenPipeError:pass
        raise SystemExit(130)
    except Exception as e:
        allowed={'UNSAFE_DIRECTORY','INVALID_ARCHIVE_SELECTION','INVALID_COMPARISON','MESSAGE_LIMIT','INVALID_MESSAGE','SELECT_BACKUP_FOLDER_CONTAINING_MANIFEST',
                 'SOURCE_OUTPUT_OVERLAP','NEED_4_GIB_FREE','WORKER_DIAGNOSTIC_REDACTED','WORKER_TERMINATED','INVALID_UI_STATE','INVALID_EVENT_SEQUENCE',
                 'WORKER_EXIT_MISMATCH','ARCHIVE_ALREADY_OPEN','INSTALLED_FILE_CHANGED','PYTHON_CHANGED','INVALID_OPERATION',
                 'OUTPUT_DIGEST','OUTPUT_CHANGED','INCOMPLETE_VERIFICATION','CATALOG_INTEGRITY'}
        allowed.update({'UNSAFE_PRESERVATION_PATH','PRESERVATION_BUSY','PRESERVATION_FILE_CHANGED','INVALID_PRESERVATION_ITEM',
                        'NOTHING_SELECTED','INVALID_DESTINATION','SOURCE_DESTINATION_OVERLAP','DESTINATION_SCAN_INCOMPLETE',
                        'DESTINATION_SCAN_LIMIT','INVALID_SAVE_PLAN','DESTINATION_CHANGED','SAVE_PLAN_CHANGED','DESTINATION_SPACE',
                        'DESTINATION_DIGEST','UNSAFE_DESTINATION','DESTINATION_NAME_OCCUPIED','DESTINATION_CONFLICT','SAVE_CONFIRMATION_REQUIRED'})
        allowed.update({'DUPLICATE_DECISION_CONFLICT','INVALID_DUPLICATE_GROUP','DUPLICATE_GROUP_OVERLAP','DUPLICATE_GROUP_CONFIRMATION_REQUIRED','DUPLICATE_SCAN_CONFIRMATION_REQUIRED','NOTHING_TO_UNDO','REVIEW_CURSOR_CHANGED','REVIEW_ITEM_MISSING','NEWER_REVIEW_SCHEMA','AI_CONFIRMATION_REQUIRED',
            'AI_REVIEWED_RUNTIME_REQUIRED','AI_MODEL_NOT_INSTALLED','AI_MODEL_HASH_MISMATCH','AI_APPLE_SILICON_REQUIRED','AI_MEMORY_LIMIT',
            'AI_DOWNLOAD_SPACE','AI_DOWNLOAD_PART_INVALID','AI_DOWNLOAD_RANGE','AI_DOWNLOAD_HTTP','AI_DOWNLOAD_SIZE','AI_TIME_LIMIT','AI_WORKER_FAILED','AI_BATCH_LIMIT','AI_RESULT_MISSING','AI_INVALID_OUTPUT'})
        emit('error',code=str(e) if str(e) in allowed else 'LOCAL_OPERATION_FAILED');raise SystemExit(1)
