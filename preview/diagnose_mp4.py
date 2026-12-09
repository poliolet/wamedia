"""Read-only failed-header diagnostic using the installed, pinned runtime.

Run once interactively. Catalog access is preflighted before secret entry.
No export, repair, recursive retry or terminal-window creation is performed.
"""
from collections import Counter
from contextlib import closing,redirect_stdout,redirect_stderr
import hashlib,json,os
from pathlib import Path
import shutil,signal,socket,sqlite3,subprocess,sys,tempfile
APP=Path(sys.argv[2]) if len(sys.argv)==3 and sys.argv[1] in ('worker','preflight','parent') else Path(__file__).resolve().parents[1]
sys.path.insert(0,str(APP/'preview'))
from core import Stop,fingerprint,padded_plaintext_size,regular
from batch import BatchSession,MAX_ASSET
from launcher import runtime_check,source_picker,private_base,password_prompt,send
from batch_launcher import lock_archive
from confinement import profile

BRANDS={v.encode():v for v in ('isom','iso2','iso3','iso4','iso5','iso6','iso7','iso8','iso9','mp41','mp42','avc1','M4V ','M4A ','M4VP','qt  ','MSNV','3gp4','3gp5','3gp6','3gp7','3gp8','3gp9','3g2a','3g2b','3g2c','3ge6','3gg6','dash','cmfc','cmfs','heic','heix','hevc','hevx','mif1','msf1','avif','avis')}
BOXES={v.encode():v for v in ('ftyp','styp','free','skip','wide','mdat','moov','moof','uuid')}

def diagnostic_policy(source,work,guard,archive,script):
    # SQLite resolves ancestors before opening the database. The archive may
    # sit outside every other permitted root. Grant metadata only on ancestors,
    # never their contents and never archive writes.
    parents=' '.join('(literal '+json.dumps(str(p))+')' for p in archive.parents)
    return (profile(source,work,guard)+
            '(allow file-read* (subpath '+json.dumps(str(archive))+') '
            '(literal '+json.dumps(str(script))+'))'+
            '(allow file-read-metadata '+parents+')')

def sqlite_stop(stage,error):
    name=getattr(error,'sqlite_errorname','SQLITE_ERROR')
    allowed={'SQLITE_ERROR','SQLITE_CANTOPEN','SQLITE_READONLY','SQLITE_IOERR',
             'SQLITE_BUSY','SQLITE_LOCKED','SQLITE_AUTH','SQLITE_CORRUPT','SQLITE_FULL'}
    if name not in allowed:name='SQLITE_OTHER'
    return Stop('DIAG_'+stage+'_'+name,6)

def catalog_check(config):
    archive=Path(config['archive']);catalog=archive/'catalog.sqlite'
    a=os.fstat(config['lock_fd']);b=(archive/'.lock').stat()
    if (a.st_ino,a.st_dev)!=(b.st_ino,b.st_dev):raise Stop('ARCHIVE_LOCK_INVALID',5)
    regular(catalog,archive,MAX_ASSET)
    if any(Path(str(catalog)+s).is_symlink() for s in ('-journal','-wal','-shm')):
        raise Stop('UNSAFE_CATALOG',5)
    before=fingerprint(catalog)
    try:
        with closing(sqlite3.connect(catalog.as_uri()+'?mode=ro',uri=True)) as db:
            db.execute('PRAGMA trusted_schema=OFF');db.execute('PRAGMA query_only=ON')
            if db.execute("SELECT value FROM archive_meta WHERE key='source_signature'").fetchone() is None:
                raise Stop('DIAG_SOURCE_SIGNATURE_MISSING',6)
            # Exercise exactly the columns used later without returning paths.
            rows=db.execute("SELECT relative_path,size_bytes FROM archive_entries WHERE phase='failed' AND failure_code='UNSUPPORTED_MEDIA_CONTENT' AND kind='mp4' ORDER BY ref_id LIMIT 1001").fetchall()
            if len(rows)>1000:raise Stop('DIAGNOSTIC_LIMIT',7)
    except sqlite3.Error as error:raise sqlite_stop('CATALOG_PREFLIGHT',error) from None
    if fingerprint(catalog)!=before:raise Stop('CATALOG_CHANGED',6)
    return dict(result='catalog_preflight_complete',eligible=len(rows))

def child_result(proc,timeout):
    try:output,err=proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:raise Stop('DIAGNOSTIC_TIMEOUT',6) from None
    finally:
        if proc.poll() is None:os.killpg(proc.pid,signal.SIGKILL);proc.wait()
    if err:raise Stop('DIAGNOSTIC_STDERR_BLOCKED',6)
    try:result=json.loads(output)
    except (ValueError,TypeError):raise Stop('DIAGNOSTIC_INVALID_RESULT',6) from None
    if proc.returncode:
        code=result.get('code','DIAGNOSTIC_WORKER_FAILED')
        if not isinstance(code,str) or not code.replace('_','').isascii() or not code.replace('_','').isalnum() or len(code)>80:
            code='DIAGNOSTIC_WORKER_FAILED'
        raise Stop(code,6)
    return result

def classify(data,total):
    first=BOXES.get(data[4:8],'other');pos=0
    for _ in range(256):
        if pos+8>len(data):return (first,'no_ftyp_in_prefix','unknown','none')
        length=int.from_bytes(data[pos:pos+4],'big');kind=data[pos+4:pos+8];header=8
        if length==1:
            if pos+16>len(data):return (first,'truncated_header','unknown','none')
            length=int.from_bytes(data[pos+8:pos+16],'big');header=16
        if length==0:length=total-pos
        if length<header or pos+length>total:return (first,'invalid_box_length','unknown','none')
        if kind==b'ftyp':
            if length<header+8 or (length-header-8)%4:return (first,'invalid_ftyp_length','unknown','none')
            if pos+length>len(data):return (first,'ftyp_exceeds_prefix','unknown','none')
            major=BRANDS.get(data[pos+header:pos+header+4],'other')
            compatible=sorted({BRANDS.get(data[i:i+4],'other') for i in range(pos+header+8,pos+length,4)})
            return (first,'ftyp_at_start' if pos==0 else 'ftyp_after_box',major,','.join(compatible) or 'none')
        if kind not in BOXES:return (first,'unrecognized_top_level','unknown','none')
        pos+=length
    return (first,'box_limit','unknown','none')

def diagnose(config):
    sys.path.insert(0,str(APP/'.tools/macos-deps'))
    from Crypto.Cipher import AES
    from worker import checks
    checks(config,archive=True)
    archive=Path(config['archive']);work=Path(config['work']);source=Path(config['source'])
    fd=config['lock_fd'];a=os.fstat(fd);b=(archive/'.lock').stat()
    if (a.st_ino,a.st_dev)!=(b.st_ino,b.st_dev):raise Stop('ARCHIVE_LOCK_INVALID',5)
    catalog=archive/'catalog.sqlite';regular(catalog,archive,MAX_ASSET)
    if any(Path(str(catalog)+suffix).is_symlink() for suffix in ('-journal','-wal','-shm')):raise Stop('UNSAFE_CATALOG',5)
    before_catalog=fingerprint(catalog)
    groups=Counter();session=None;stage="OPEN_SOURCE"
    try:
        session=BatchSession(source,work/'tmp',config.pop('password'),archive)
        stage="PREPARE_CHAT"
        with session.chat_database():
            signature=hashlib.sha256(json.dumps(sorted((str(p.relative_to(source)),v[1],v[-1]) for p,v in session.evidence.items())).encode()).hexdigest()
        stage='OPEN_CATALOG'
        with closing(sqlite3.connect(catalog.as_uri()+'?mode=ro',uri=True)) as db:
            db.execute('PRAGMA trusted_schema=OFF');db.execute('PRAGMA query_only=ON')
            if db.execute("SELECT value FROM archive_meta WHERE key='source_signature'").fetchone()!=(signature,):raise Stop('RESUME_SOURCE_MISMATCH',6)
            stage='SELECT_FAILED'
            rows=db.execute("SELECT relative_path,size_bytes FROM archive_entries WHERE phase='failed' AND failure_code='UNSUPPORTED_MEDIA_CONTENT' AND kind='mp4' ORDER BY ref_id LIMIT 1001").fetchall()
            if len(rows)>1000:raise Stop('DIAGNOSTIC_LIMIT',7)
            for relative,size in rows:
                stage='MANIFEST_LOOKUP'
                found=session.record(relative,MAX_ASSET)
                if found is None:raise Stop('SELECTED_MEDIA_MISSING',6)
                _,meta,path=found;before=fingerprint(path)
                key=session.backup._keybag.unwrapKeyForClass(meta.protection_class,meta.encryption_key)
                try:
                    stage='READ_HEADER'
                    actual=padded_plaintext_size(path,source,key,limit=MAX_ASSET)
                    if actual!=size or meta.filesize!=size:raise Stop('SIZE_MISMATCH',6)
                    with path.open('rb') as stream:encrypted=stream.read(min(65536,((size+15)//16)*16))
                    plaintext=AES.new(key,AES.MODE_CBC,iv=bytes(16)).decrypt(encrypted)[:min(size,65536)]
                    groups[classify(plaintext,size)]+=1
                finally:del key
                if fingerprint(path)!=before:raise Stop('SOURCE_CHANGED',6)
        session.stable()
        if fingerprint(catalog)!=before_catalog:raise Stop('CATALOG_CHANGED',6)
        return dict(result='failed_header_diagnostic_complete',examined=len(rows),catalog_unchanged=True,verified_exports_opened=False,
            groups=[dict(first_atom=k[0],layout=k[1],major_brand=k[2],compatible_brands=k[3],count=v) for k,v in sorted(groups.items())])
    except sqlite3.Error as e:
        raise sqlite_stop(stage,e) from None
    finally:
        if session is not None:session.close()
        if (work/'tmp').exists():shutil.rmtree(work/'tmp')

def parent():
    os.umask(0o077);runtime_check()
    def cancel(*args):raise KeyboardInterrupt
    for sig in (signal.SIGHUP,signal.SIGTERM):signal.signal(sig,cancel)
    print('Wamedia — read-only diagnostic of rejected MP4 references')
    print('Reads only bounded decrypted headers of failed references. Existing catalog and exports are sandboxed read-only.')
    source=source_picker();base=private_base(Path.home())
    archives=sorted(p for p in base.iterdir() if p.name.startswith('batch-') and p.is_dir() and not p.is_symlink())
    for n,p in enumerate(archives,1):print(n,p.name)
    n=int(input('Archive number: '))
    if not 1<=n<=len(archives):raise Stop('INVALID_ARCHIVE_SELECTION',2)
    archive=archives[n-1];fd=lock_archive(archive);proc=None
    try:
        if (archive/'tmp').exists():raise Stop('ARCHIVE_NOT_FINALIZED',6)
        if input('Type START to diagnose failed headers only: ').strip()!='START':return
        with tempfile.TemporaryDirectory(prefix='wamedia-header-diag-',dir='/private/tmp') as d,socket.socket() as server:
            root=Path(d);work=root/'work';work.mkdir();guard=root/'guard';guard.mkdir();(guard/'read-marker').write_bytes(b'INVENTED_READ_ONLY');outside=root/'outside';outside.write_bytes(b'INVENTED_PRIVATE_CONTROL')
            server.bind(('127.0.0.1',0));server.listen(2)
            with socket.create_connection(server.getsockname(),timeout=1):peer,_=server.accept();peer.close()
            policy=diagnostic_policy(source,work,guard,archive,Path(__file__).resolve())
            proc=subprocess.Popen(['/usr/bin/sandbox-exec','-p',policy,sys.executable,'-I','-S',str(Path(__file__).resolve()),'preflight',str(APP)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,start_new_session=True,pass_fds=(fd,),env={'PATH':'/usr/bin:/bin','LANG':'en_US.UTF-8','TMPDIR':str(work)})
            send(proc,dict(archive=str(archive),lock_fd=fd))
            preflight=child_result(proc,60)
            if preflight.get('result')!='catalog_preflight_complete':raise Stop('DIAGNOSTIC_INVALID_RESULT',6)
            if not preflight['eligible']:
                print('No eligible rejected MP4 references. Nothing to diagnose.');return
            if shutil.disk_usage(work).free<4*1024**3:raise Stop('NEED_4_GIB_FREE',7)
            print('Read-only catalog preflight passed. Rejected MP4 references:',preflight['eligible'])
            password=password_prompt()
            proc=subprocess.Popen(['/usr/bin/sandbox-exec','-p',policy,sys.executable,'-I','-S',str(Path(__file__).resolve()),'worker',str(APP)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,start_new_session=True,pass_fds=(fd,),env={'PATH':'/usr/bin:/bin','LANG':'en_US.UTF-8','TMPDIR':str(work/'tmp')})
            send(proc,dict(source=str(source),archive=str(archive),work=str(work),guard=str(guard),outside=str(outside),port=server.getsockname()[1],lock_fd=fd,password=password));del password
            result=child_result(proc,1800)
            if result.get('result')!='failed_header_diagnostic_complete':raise Stop('DIAGNOSTIC_INVALID_RESULT',6)
            # Exclusive, private local report; a previous attempt cannot cause
            # a late failure or be silently overwritten after secret entry.
            report_fd,report=tempfile.mkstemp(prefix='wamedia-mp4-diagnostic-',suffix='.json',dir='/private/tmp')
            with os.fdopen(report_fd,'w') as f:json.dump(result,f,indent=2);f.write('\n')
            print(json.dumps(result,indent=2));print('Diagnostic finished. Existing exports/catalog were not modified.')
            print('Private local report:',report)
    finally:
        if proc is not None and proc.poll() is None:os.killpg(proc.pid,signal.SIGKILL);proc.wait()
        os.close(fd)

if __name__=='__main__':
    try:
        if len(sys.argv)==3 and sys.argv[1] in ('worker','preflight'):
            from worker import receive
            config=receive()
            with open('/dev/null','w') as sink,redirect_stdout(sink),redirect_stderr(sink):
                result=catalog_check(config) if sys.argv[1]=='preflight' else diagnose(config)
            print(json.dumps(result))
        else:parent()
    except KeyboardInterrupt:print('Cancelled.');raise SystemExit(130)
    except Exception as e:
        print(json.dumps({'result':'diagnostic_failed','code':e.code if isinstance(e,Stop) else ('LOCAL_'+type(e).__name__.upper() if type(e).__name__ in {'ValueError','TypeError','PermissionError','OperationalError','DatabaseError','FileNotFoundError','RuntimeError','KeyError','AttributeError'} else 'LOCAL_DIAGNOSTIC_FAILURE')}));raise SystemExit(1)
