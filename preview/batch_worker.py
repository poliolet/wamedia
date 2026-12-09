"""Offline batch worker: only aggregate protocol events leave the sandbox."""
from contextlib import redirect_stdout, redirect_stderr
from datetime import datetime, timezone
import gc
import json
import os
from pathlib import Path
import shutil
import sys
import uuid

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'preview'))
from worker import receive,checks
from core import Stop

protocol=sys.stdout
sequence=0
run=uuid.uuid4().hex

def emit(kind,code=None,**data):
    global sequence
    sequence+=1
    print(json.dumps(dict(protocol_version='1.0',run_id=run,seq=sequence,
        emitted_at=datetime.now(timezone.utc).isoformat(),type=kind,phase='archive',
        level='error' if kind=='error' else 'info',code=code,
        message_key='archive.'+(code or kind).lower(),message=code or kind,data=data)),file=protocol,flush=True)

def main():
    os.umask(0o077)
    session=None;config=None;result={};code=1
    try:
        config=receive()
        # The inherited descriptor keeps the archive lease alive if the parent
        # is killed while this worker is still running.
        fd=config['lock_fd'];st=os.fstat(fd);lock=Path(config['work'])/'.lock'
        if lock.is_symlink() or st.st_ino!=lock.stat().st_ino or st.st_dev!=lock.stat().st_dev:
            raise Stop('ARCHIVE_LOCK_INVALID',5)
        checks(config,archive=True)
        sys.path.insert(0,str(ROOT/'.tools/macos-deps'))
        from batch import BatchSession
        emit('run_started')
        with open('/dev/null','w') as sink,redirect_stdout(sink),redirect_stderr(sink):
            session=BatchSession(Path(config['source']),Path(config['work'])/'tmp',config.pop('password'),
                                 Path(config['work']),lambda **data:emit('progress',**data))
            result=session.inventory_all()
        emit('source_checked',**result)
        emit('action_required',code='CHOOSE_BATCH')
        request=receive()
        if request.get('operation')=='cancel':code=130
        else:
            limit=request.get('limit');retry=request.get('retry_failed',False)
            if request.get('operation')!='plan' or type(limit) is not int or not 0<=limit<=1000 or type(retry) is not bool:
                raise Stop('INVALID_LOCAL_INPUT',2)
            phases="('pending','failed')" if retry else "('pending')"
            planned=session.catalog.execute('SELECT count(*),coalesce(sum(size_bytes),0) FROM (SELECT size_bytes FROM archive_entries WHERE phase IN '+phases+' ORDER BY ref_id LIMIT ?)',(limit or -1,)).fetchone()
            emit('action_required',code='CONFIRM_EXPORT',files=planned[0],bytes_upper_bound=planned[1])
            confirmation=receive()
            if confirmation.get('operation')!='export':code=130
            else:
                first=True
                with open('/dev/null','w') as sink,redirect_stdout(sink),redirect_stderr(sink):
                    while True:
                        result=session.export_batch(limit or 100,retry_failed=retry and first)
                        first=False
                        emit('progress',stage='batch_committed',**result)
                        if limit or not result['pending']:break
                emit('copy_verified',**result)
                code=6 if result['state']=='partial' else 0
    except Stop as e:code=e.exit_code;emit('error',code=e.code)
    except (KeyboardInterrupt,EOFError):code=130
    except BrokenPipeError:code=130
    except Exception:code=1;emit('error',code='BATCH_LOCAL_FAILURE')
    finally:
        cleanup_failed=False
        try:
            with open('/dev/null','w') as sink,redirect_stdout(sink),redirect_stderr(sink):
                if session is not None:session.close()
                gc.collect()
        except Exception:cleanup_failed=True
        try:
            if config:
                tmp=Path(config['work'])/'tmp'
                if tmp.exists():shutil.rmtree(tmp)
        except Exception:cleanup_failed=True
        if cleanup_failed:
            code=6
            try:emit('error',code='TEMPORARY_CLEANUP_FAILED')
            except BrokenPipeError:pass
        try:emit('summary',exit_code=code,**result)
        except BrokenPipeError:pass
    return code

if __name__=='__main__':raise SystemExit(main())
