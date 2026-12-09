"""Confined worker. Password accepted only over its parent's private input pipe."""
from contextlib import redirect_stdout,redirect_stderr
from datetime import datetime,timezone
import gc
import hashlib
import json
import os
from pathlib import Path
import resource
import socket
import sys
import tempfile
import uuid

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'preview'))
from core import Session,Stop,MAX_MANIFEST,MAX_REFERENCES

run=uuid.uuid4().hex
seq=0
def emit(event_type,code=None,**data):
    global seq
    seq+=1
    print(json.dumps({'protocol_version':'1.0','run_id':run,'seq':seq,
        'emitted_at':datetime.now(timezone.utc).isoformat(),'type':event_type,'phase':'preview',
        'level':'error' if event_type=='error' else 'info','code':code,
        'message_key':'preview.'+(code or event_type).lower(),'message':code or event_type.replace('_',' ').capitalize(),
        'data':data}),flush=True)

def receive():
    raw=sys.stdin.buffer.readline(16385)
    if len(raw)>16384 or not raw.endswith(b'\n'): raise Stop('INVALID_LOCAL_INPUT',2)
    return json.loads(raw)

def checks(config,archive=False):
    guard=Path(config['guard']);work=Path(config['work'])
    if (guard/'read-marker').read_bytes()!=b'INVENTED_READ_ONLY': raise Stop('SANDBOX_READ_FAILED',5)
    try: (guard/'forbidden-write').write_bytes(b'INVENTED')
    except PermissionError: pass
    else: raise Stop('SANDBOX_WRITE_ALLOWED',5)
    try: Path(config['outside']).read_bytes()
    except PermissionError: pass
    else: raise Stop('SANDBOX_PRIVATE_READ_ALLOWED',5)
    with socket.socket() as sock:
        sock.settimeout(1)
        if sock.connect_ex(('127.0.0.1',config['port']))==0: raise Stop('SANDBOX_NETWORK_ALLOWED',5)
    tmp=work/'tmp';tmp.mkdir(mode=0o700)
    tempfile.tempdir=str(tmp)
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    file_limit=8*1024**3 if archive else MAX_MANIFEST
    resource.setrlimit(resource.RLIMIT_FSIZE,(file_limit,file_limit))
    resource.setrlimit(resource.RLIMIT_NOFILE,(128,128))
    cpu_limit=86400 if archive else 600
    resource.setrlimit(resource.RLIMIT_CPU,(cpu_limit,cpu_limit))

def main():
    os.umask(0o077)
    session=None;config=None;code=1;result=None
    try:
        config=receive();checks(config)
        sys.path.insert(0,str(ROOT/'.tools/macos-deps'))
        emit('run_started')
        with open('/dev/null','w') as sink,redirect_stdout(sink),redirect_stderr(sink):
            session=Session(Path(config['source']),Path(config['work']),config.pop('password'))
            items=session.inventory()
        for item in items: emit('occurrence_found',**item)
        counts={name:sum(i['status']==name for i in items) for name in sorted({i['status'] for i in items})}
        emit('source_checked',candidates=len(items),counts=counts,
             chat_manifest_size_mismatch=session.chat_manifest_size_mismatch,
             scope='media_path_sample',sample_limit=MAX_REFERENCES,more_references=session.more_references)
        emit('action_required',code='SELECT_UP_TO_FIVE')
        selection=receive()
        if selection.get('operation')=='cancel':
            code=130
        elif selection.get('operation')=='export':
            emit('progress')
            with open('/dev/null','w') as sink,redirect_stdout(sink),redirect_stderr(sink):
                result=session.export(selection.get('ids'))
            emit('copy_verified',**result)
            code=0
        else: raise Stop('INVALID_LOCAL_INPUT',2)
    except Stop as e:
        code=e.exit_code;emit('error',code=e.code)
    except (KeyboardInterrupt,EOFError): code=130
    except Exception as e:
        tb=e.__traceback__
        while tb.tb_next is not None:tb=tb.tb_next
        name=type(e).__name__
        allowed={'AttributeError','TypeError','ValueError','PermissionError','FileNotFoundError','OperationalError','DatabaseError','AssertionError','OSError'}
        filename=Path(tb.tb_frame.f_code.co_filename).name
        safe_files={'core.py','worker.py','iphone_backup.py','utils.py','google_iphone_dataprotection.py','shutil.py','_raw_api.py'}
        emit('error',code='UNEXPECTED_LOCAL_FAILURE',error_class=name if name in allowed else 'Exception',source_module=filename if filename in safe_files else 'dependency',source_line=tb.tb_lineno);code=1
    finally:
        with open('/dev/null','w') as sink,redirect_stdout(sink),redirect_stderr(sink):
            if session is not None: session.close()
            gc.collect()
        if config:
            tmp=Path(config['work'])/'tmp'
            if tmp.exists() and any(tmp.iterdir()):
                code=6;emit('error',code='TEMPORARY_CLEANUP_FAILED')
        emit('summary',exit_code=code,exported=(result or {}).get('exported',0))
    return code

if __name__=='__main__': raise SystemExit(main())
