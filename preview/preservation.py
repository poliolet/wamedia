"""Persistent keep choices and verified, no-clobber destination copies.

The extraction catalog and exports are read-only. All decisions/plans/receipts
live in a separate private store. A folder plan does not write its destination.
"""
from contextlib import contextmanager, closing, nullcontext
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import stat
import uuid
import duplicates

RELATIVE=re.compile(r'unknown-date/([0-9a-f]{64})\.(png|jpg|gif|webp|heic|avif|mov|mp4)\Z')
MAX_FILES=1000000


def fail(code):raise ValueError(code)
def now():return datetime.now(timezone.utc).isoformat()
def identity(st):return (st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns)


def canonical(path):
    path=Path(path)
    if not path.is_absolute() or path.resolve()!=path or any(p.is_symlink() for p in (path,*path.parents)):fail('UNSAFE_PRESERVATION_PATH')
    return path


def private(path):
    canonical(path);path.mkdir(mode=0o700,parents=True,exist_ok=True)
    st=path.stat()
    if st.st_uid!=os.getuid() or st.st_mode&0o077:fail('UNSAFE_PRESERVATION_PATH')
    return path


@contextmanager
def lease(path,create=False):
    fd=os.open(path,os.O_RDWR|os.O_NOFOLLOW|(os.O_CREAT if create else 0),0o600)
    try:
        st=os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_nlink!=1 or st.st_uid!=os.getuid():fail('UNSAFE_PRESERVATION_PATH')
        try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:fail('PRESERVATION_BUSY')
        yield fd
    finally:os.close(fd)


def atomic_json(path,value):
    canonical(path)
    tmp=path.with_name('.'+uuid.uuid4().hex+'.tmp')
    try:
        with tmp.open('x',encoding='utf8') as f:
            os.chmod(tmp,0o600);json.dump(value,f);f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
        fd=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY)
        try:os.fsync(fd)
        finally:os.close(fd)
    finally:
        if tmp.exists():tmp.unlink()


def hashed_fd(fd):
    before=os.fstat(fd)
    if not stat.S_ISREG(before.st_mode):fail('UNSAFE_PRESERVATION_PATH')
    h=hashlib.sha256();size=0
    while block:=os.read(fd,1024**2):h.update(block);size+=len(block)
    if identity(before)!=identity(os.fstat(fd)):fail('PRESERVATION_FILE_CHANGED')
    return h.hexdigest(),size,before


def hashed(path):
    canonical(path)
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    try:return hashed_fd(fd)
    finally:os.close(fd)


def check_item(archive,item):
    m=RELATIVE.fullmatch(item['relative'])
    if not m or m[1]!=item['sha256'] or m[2]!=item['kind'] or type(item['size']) is not int or item['size']<1:fail('INVALID_PRESERVATION_ITEM')
    path=archive/'exports'/item['relative']
    digest,size,st=hashed(path)
    if (digest,size)!=(item['sha256'],item['size']):fail('OUTPUT_DIGEST')
    return path,st


def catalog_items(archive):
    catalog=canonical(archive/'catalog.sqlite')
    with closing(sqlite3.connect(catalog.as_uri()+'?mode=ro',uri=True)) as db:
        db.execute('PRAGMA query_only=ON');db.execute('PRAGMA trusted_schema=OFF')
        if db.execute('PRAGMA integrity_check').fetchall()!=[('ok',)]:fail('CATALOG_INTEGRITY')
        rows=db.execute('''SELECT a.sha256,a.size_bytes,a.media_type,v.relative_path FROM assets a
            JOIN copy_verifications v ON a.id=v.asset_id WHERE v.status='verified'
            AND a.sha256=v.expected_sha256 AND a.sha256=v.reread_sha256
            AND a.size_bytes=v.expected_size AND a.size_bytes=v.reread_size ORDER BY v.relative_path''').fetchall()
        if len(rows)!=db.execute('SELECT count(*) FROM assets').fetchone()[0]:fail('INCOMPLETE_VERIFICATION')
    items=[dict(sha256=h,size=s,kind=k,relative=r) for h,s,k,r in rows]
    for item in items:
        match=RELATIVE.fullmatch(item['relative'])
        if not match or match[1]!=item['sha256'] or match[2]!=item['kind']:fail('INVALID_PRESERVATION_ITEM')
    return items


class Store:
    def __init__(self,archive,base):
        self.archive=canonical(archive);self.base=private(base)
        self.directory=private(base/hashlib.sha256(str(archive).encode()).hexdigest())
        self.database=self.directory/'choices.sqlite';self.plans=private(self.directory/'plans')

    @contextmanager
    def locked(self):
        with lease(self.archive/'.lock'),lease(self.directory/'.lock',True):
            canonical(self.database)
            with closing(sqlite3.connect(self.database)) as db:
                db.execute('PRAGMA trusted_schema=OFF');db.execute('PRAGMA synchronous=FULL')
                db.execute('CREATE TABLE IF NOT EXISTS choices(relative TEXT PRIMARY KEY,keep INTEGER NOT NULL CHECK(keep IN (0,1)),updated TEXT NOT NULL)')
                db.commit();self.upgrade(db);yield db

    def upgrade(self,db):
        version=db.execute('PRAGMA user_version').fetchone()[0]
        if version>2:fail('NEWER_REVIEW_SCHEMA')
        if version==2:return
        if version==1:
            self.upgrade_duplicates(db);return
        backup=canonical(self.directory/'choices-before-review-v1.sqlite')
        if not backup.exists():
            temporary=backup.with_suffix('.tmp')
            if temporary.exists():temporary.unlink()
            with closing(sqlite3.connect(temporary)) as target:db.backup(target)
            os.chmod(temporary,0o600)
            with temporary.open('rb') as f:os.fsync(f.fileno())
            os.replace(temporary,backup)
            fd=os.open(self.directory,os.O_RDONLY|os.O_DIRECTORY)
            try:os.fsync(fd)
            finally:os.close(fd)
        known={i['relative']:i for i in catalog_items(self.archive)}
        with db:
            db.execute("CREATE TABLE IF NOT EXISTS review(asset TEXT PRIMARY KEY,relative TEXT NOT NULL,decision TEXT NOT NULL CHECK(decision IN ('pending','keep','reject','doubt')),updated TEXT NOT NULL)")
            db.execute('CREATE TABLE IF NOT EXISTS review_session(id INTEGER PRIMARY KEY CHECK(id=1),queue TEXT NOT NULL,cursor INTEGER NOT NULL,source TEXT NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS review_actions(id TEXT PRIMARY KEY,before_json TEXT NOT NULL,session_json TEXT NOT NULL,undone INTEGER NOT NULL DEFAULT 0,created TEXT NOT NULL)')
            for relative,keep,updated in db.execute('SELECT relative,keep,updated FROM choices').fetchall():
                if relative in known:
                    item=known[relative]
                    db.execute('INSERT OR IGNORE INTO review VALUES (?,?,?,?)',(self.asset(item),relative,'keep' if keep else 'pending',updated))
            # Older binaries fail closed rather than silently losing new decisions.
            for action in ('INSERT','UPDATE','DELETE'):
                db.execute(f"CREATE TRIGGER IF NOT EXISTS legacy_review_{action.lower()} BEFORE {action} ON choices BEGIN SELECT RAISE(ABORT,'REVIEW_UPGRADE_REQUIRED'); END")
            db.execute('PRAGMA user_version=1')
        self.upgrade_duplicates(db)

    def upgrade_duplicates(self,db):
        backup=canonical(self.directory/'choices-before-duplicates-v2.sqlite')
        if not backup.exists():
            temporary=canonical(backup.with_suffix('.tmp'))
            if temporary.exists():temporary.unlink()
            with closing(sqlite3.connect(temporary)) as target:db.backup(target)
            os.chmod(temporary,0o600)
            with temporary.open('rb') as f:os.fsync(f.fileno())
            os.replace(temporary,backup)
            fd=os.open(self.directory,os.O_RDONLY|os.O_DIRECTORY)
            try:os.fsync(fd)
            finally:os.close(fd)
        with db:
            duplicates.schema(db)
            db.execute('PRAGMA user_version=2')

    @staticmethod
    def asset(item):return item['sha256']+':'+str(item['size'])

    def items(self,db):
        choices=dict(db.execute('SELECT asset,decision FROM review'))
        journal_path=canonical(self.directory/'photos/journal.json')
        journal=json.loads(journal_path.read_text()) if journal_path.exists() else {}
        ai_path=canonical(self.directory/'ai/results.json')
        ai=json.loads(ai_path.read_text()) if ai_path.exists() else {}
        proof_path=canonical(self.directory/'folder-proofs.json')
        folder_proofs=json.loads(proof_path.read_text()) if proof_path.exists() else {}
        result=[]
        for i in catalog_items(self.archive):
            proof=journal.get(str(i['size'])+':'+i['sha256'],{})
            result.append(dict(i,asset=self.asset(i),decision=choices.get(self.asset(i),'pending'),keep=choices.get(self.asset(i))=='keep',
                photos_receipt_state=proof.get('state','none'),photos_verified_at=proof.get('verified_at',''),ai=ai.get(self.asset(i),{}),folder_proof=folder_proofs.get(self.asset(i),{})))
        return duplicates.decorate(db,result)

    def session(self,db):
        row=db.execute('SELECT queue,cursor,source FROM review_session WHERE id=1').fetchone()
        return dict(queue=json.loads(row[0]),cursor=row[1],source=row[2]) if row else dict(queue=[],cursor=0,source='')

    def set_session(self,db,value):
        db.execute('INSERT INTO review_session VALUES (1,?,?,?) ON CONFLICT(id) DO UPDATE SET queue=excluded.queue,cursor=excluded.cursor,source=excluded.source',
                   (json.dumps(value['queue']),value['cursor'],value['source']))

    def start_review(self,db,queue,source):
        known={i['asset'] for i in self.items(db)}
        if not isinstance(queue,list) or not queue or len(queue)>MAX_FILES or any(not isinstance(a,str) or a not in known for a in queue) or len(set(queue))!=len(queue):fail('INVALID_REVIEW_QUEUE')
        if not isinstance(source,str) or len(source)>200:fail('INVALID_REVIEW_SOURCE')
        with db:self.set_session(db,dict(queue=duplicates.collapse(self.items(db),queue),cursor=0,source=source))
        return self.session(db)

    def review_action(self,db,request):
        action=request.get('action');operation_id=request.get('id')
        if not isinstance(operation_id,str) or not re.fullmatch(r'[0-9a-f-]{36}',operation_id):fail('INVALID_REVIEW_ACTION')
        # Idempotent replay covers a lost response after the durable commit.
        if db.execute('SELECT 1 FROM review_actions WHERE id=?',(operation_id,)).fetchone():return self.session(db)
        items={i['asset']:i for i in self.items(db)};session=self.session(db);before_session=dict(session)
        if 'queue' in request:
            queue=request['queue'];source=request.get('source','')
            if action!='range' or not isinstance(queue,list) or not queue or len(queue)>MAX_FILES or any(not isinstance(a,str) or a not in items for a in queue) or len(set(queue))!=len(queue):fail('INVALID_REVIEW_QUEUE')
            if not isinstance(source,str) or len(source)>200:fail('INVALID_REVIEW_SOURCE')
            session=dict(queue=queue,cursor=0,source=source)
        queue=session['queue'];cursor=session['cursor'];changes={}
        if action=='decide':
            asset=request.get('asset');decision=request.get('decision')
            if asset not in items or decision not in ('pending','keep','reject','doubt'):fail('INVALID_REVIEW_DECISION')
            if request.get('advance'):
                if cursor>=len(queue) or queue[cursor]!=asset:fail('REVIEW_CURSOR_CHANGED')
                session=dict(session,cursor=cursor+1)
            changes.update({a:decision for a in duplicates.members_for(db,asset)})
        elif action=='move':
            target=request.get('cursor')
            if type(target) is not int or not 0<=target<=len(queue):fail('INVALID_REVIEW_CURSOR')
            session=dict(session,cursor=target)
        elif action=='range':
            end=request.get('end')
            if request.get('confirm') is not True or type(end) is not int or not cursor<=end<len(queue):fail('INVALID_REVIEW_RANGE')
            if any(a not in items for a in queue[cursor:end+1]):fail('REVIEW_ITEM_MISSING')
            changes={member:'reject' for a in queue[cursor:end+1] if items[a]['decision']=='pending' for member in duplicates.members_for(db,a)}
            session=dict(session,cursor=end+1)
        else:fail('INVALID_REVIEW_ACTION')
        if request.get('advance') and changes:
            session=dict(session,queue=queue[:session['cursor']]+[a for a in queue[session['cursor']:] if a not in changes])
        previous={a:items[a].get('individual_decision',items[a]['decision']) for a in changes}
        with db:
            for asset,decision in changes.items():
                db.execute('INSERT INTO review VALUES (?,?,?,?) ON CONFLICT(asset) DO UPDATE SET decision=excluded.decision,updated=excluded.updated',(asset,items[asset]['relative'],decision,now()))
            self.set_session(db,session)
            db.execute('INSERT INTO review_actions VALUES (?,?,?,0,?)',(operation_id,json.dumps(previous),json.dumps(before_session),now()))
        return session

    def undo_review(self,db):
        row=db.execute("SELECT id,before_json,session_json FROM review_actions WHERE undone=0 AND before_json!='{}' ORDER BY rowid DESC LIMIT 1").fetchone()
        if not row:fail('NOTHING_TO_UNDO')
        with db:
            for asset,decision in json.loads(row[1]).items():db.execute('UPDATE review SET decision=?,updated=? WHERE asset=?',(decision,now(),asset))
            self.set_session(db,json.loads(row[2]))
            db.execute('UPDATE review_actions SET undone=1 WHERE id=?',(row[0],))
        return self.session(db)

    def choose(self,db,relative,keep):
        if type(keep) is not bool:fail('INVALID_PRESERVATION_ITEM')
        item=next((i for i in self.items(db) if i['relative']==relative),None)
        if item is None:fail('INVALID_PRESERVATION_ITEM')
        self.review_action(db,dict(id=str(uuid.uuid4()),action='decide',asset=item['asset'],decision='keep' if keep else 'pending'))

    def selected(self,db,progress,photos_pending=False):
        all_items=self.items(db)
        if any(i.get('duplicate',{}).get('conflict') for i in all_items):fail('DUPLICATE_DECISION_CONFLICT')
        items=[i for i in all_items if i['keep'] and (not photos_pending or not i['photos_receipt_state'].startswith('verified_'))]
        if not items:fail('NOTHING_SELECTED')
        for n,item in enumerate(items,1):
            check_item(self.archive,item);progress('verifying_selection',n,len(items))
        return items

    def plan_folder(self,db,destination,progress=lambda *a:None):
        destination=check_destination(destination,self.archive,self.base)
        items=self.selected(db,progress)
        matches=scan_destination(destination,items,progress)
        root_st=destination.stat()
        plan=dict(version=1,id=uuid.uuid4().hex,kind='folder',archive=str(self.archive),destination=str(destination),
                  destination_identity=[root_st.st_dev,root_st.st_ino],created=now(),items=items,
                  existing={i['relative']:str(matches[key(i)]) for i in items if key(i) in matches})
        plan['new_files']=sum(key(i) not in matches for i in items)
        plan['new_bytes']=sum(i['size'] for i in items if key(i) not in matches)
        atomic_json(self.plans/(plan['id']+'.json'),plan)
        return plan

    def photo_input(self,db,progress=lambda *a:None,pending_only=False):
        items=self.selected(db,progress,photos_pending=pending_only)
        # One reusable journal per archive prevents a fresh plan from forgetting
        # an interrupted Photos transaction whose commit outcome is unknown.
        folder=private(self.directory/'photos')
        atomic_json(folder/'input.json',dict(items=items))
        atomic_json(folder/'context.json',dict(archive=str(self.archive)))
        return folder,len(items)

    def execute_folder(self,db,plan_id,progress=lambda *a:None):
        if not re.fullmatch('[0-9a-f]{32}',plan_id):fail('INVALID_SAVE_PLAN')
        path=canonical(self.plans/(plan_id+'.json'))
        plan=json.loads(path.read_text())
        if plan.get('id')!=plan_id or plan.get('kind')!='folder' or plan.get('archive')!=str(self.archive):fail('INVALID_SAVE_PLAN')
        destination=check_destination(Path(plan['destination']),self.archive,self.base)
        rootfd=os.open(destination,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:
            def stable_root():
                canonical(destination);a=os.fstat(rootfd);b=destination.stat()
                if [a.st_dev,a.st_ino]!=plan['destination_identity'] or (a.st_dev,a.st_ino)!=(b.st_dev,b.st_ino):fail('DESTINATION_CHANGED')
            stable_root();items=plan['items']
            known={i['relative']:(i['sha256'],i['size']) for i in catalog_items(self.archive)}
            for i in items:
                if known.get(i['relative'])!=(i['sha256'],i['size']):fail('INVALID_SAVE_PLAN')
                check_item(self.archive,i)
            matches=scan_destination(destination,items,progress)
            # A previously promised reuse must not silently become a new write.
            if any(key(i) not in matches for i in items if i['relative'] in plan['existing']):fail('SAVE_PLAN_CHANGED')
            needed=sum(i['size'] for i in items if key(i) not in matches)
            if shutil.disk_usage(destination).free<needed+64*1024**2:fail('DESTINATION_SPACE')
            stable_root()
            receipts=[];copied=0;reused=0
            with (output_directory(destination,rootfd) if needed else nullcontext(None)) as outfd:
                for n,item in enumerate(items,1):
                    stable_root();source,_=check_item(self.archive,item)
                    if outfd is not None:
                        sub=canonical(destination/'Wamedia').stat();opened=os.fstat(outfd)
                        if (sub.st_dev,sub.st_ino)!=(opened.st_dev,opened.st_ino):fail('DESTINATION_CHANGED')
                    if key(item) in matches:
                        target=matches[key(item)];digest,size,st=hashed(target);method='existing'
                    else:
                        name=item['sha256']+'.'+item['kind']
                        digest,size,st=copy_verified(source,item,outfd,name)
                        target=destination/'Wamedia'/name;method='copied'
                        # Verify through the final visible path too, not only
                        # the anchored directory descriptor used for writing.
                        digest,size,st=hashed(target)
                    if (digest,size)!=(item['sha256'],item['size']):fail('DESTINATION_DIGEST')
                    stable_root()
                    receipts.append(dict(relative=item['relative'],destination=str(target),sha256=digest,size=size,
                                         destination_device=st.st_dev,verified_at=now(),method=method))
                    copied+=method=='copied';reused+=method=='existing'
                    atomic_json(self.plans/(plan_id+'-receipt.json'),dict(plan_id=plan_id,state='partial',verified=n,total=len(items),items=receipts,independent_storage_verified=False))
                    proof_path=canonical(self.directory/'folder-proofs.json')
                    proofs=json.loads(proof_path.read_text()) if proof_path.exists() else {}
                    proofs[self.asset(item)]=dict(plan_id=plan_id,destination=str(target),verified_at=receipts[-1]['verified_at'])
                    atomic_json(proof_path,proofs)
                    progress('saving_folder',n,len(items))
                result=dict(plan_id=plan_id,state='verified',verified=len(items),copied=copied,reused=reused,
                            items=receipts,independent_storage_verified=False)
                atomic_json(self.plans/(plan_id+'-receipt.json'),result)
            return result
        finally:os.close(rootfd)


def key(item):return (item['sha256'],item['size'])


def check_destination(destination,archive,base):
    destination=canonical(destination)
    if not destination.is_dir():fail('INVALID_DESTINATION')
    for protected in (archive,base.parent,Path.home()/'Library/Application Support/MobileSync/Backup'):
        if destination==protected or destination in protected.parents or protected in destination.parents:fail('SOURCE_DESTINATION_OVERLAP')
    if any(p.suffix.lower()=='.photoslibrary' or (p/'Manifest.db').exists() for p in (destination,*destination.parents)):fail('INVALID_DESTINATION')
    return destination


def scan_destination(destination,items,progress):
    sizes={i['size'] for i in items};wanted={key(i) for i in items};matches={};count=0
    def error(_):fail('DESTINATION_SCAN_INCOMPLETE')
    for parent,dirs,files in os.walk(destination,followlinks=False,onerror=error):
        for name in dirs:
            if (Path(parent)/name).is_symlink():fail('DESTINATION_SCAN_INCOMPLETE')
        for name in files:
            p=Path(parent)/name;st=p.lstat();count+=1
            if count>MAX_FILES:fail('DESTINATION_SCAN_LIMIT')
            if not stat.S_ISREG(st.st_mode):fail('DESTINATION_SCAN_INCOMPLETE')
            if Path(parent)==destination/'Wamedia' and re.fullmatch(r'\.[0-9a-f]{32}\.partial',name) and (Path(parent)/'.wamedia-v1').is_file():continue
            if st.st_size in sizes:
                digest,size,_=hashed(p)
                if (digest,size) in wanted:matches.setdefault((digest,size),p)
            if count%100==0:progress('checking_destination',count,0)
    return matches


@contextmanager
def output_directory(destination,rootfd):
    created=False
    try:os.mkdir('Wamedia',0o700,dir_fd=rootfd);created=True
    except FileExistsError:pass
    fd=os.open('Wamedia',os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=rootfd)
    lock=None
    try:
        st=os.fstat(fd)
        if st.st_uid!=os.getuid():fail('UNSAFE_DESTINATION')
        if created:
            marker=os.open('.wamedia-v1',os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600,dir_fd=fd)
            try:os.write(marker,b'wamedia-preservation-v1\n');os.fsync(marker)
            finally:os.close(marker)
        marker=os.open('.wamedia-v1',os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=fd)
        try:
            if not stat.S_ISREG(os.fstat(marker).st_mode):fail('DESTINATION_NAME_OCCUPIED')
            if os.read(marker,128)!=b'wamedia-preservation-v1\n':fail('DESTINATION_NAME_OCCUPIED')
        finally:os.close(marker)
        lock=os.open('.lock',os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600,dir_fd=fd)
        lock_st=os.fstat(lock)
        if not stat.S_ISREG(lock_st.st_mode) or lock_st.st_nlink!=1 or lock_st.st_uid!=os.getuid():fail('UNSAFE_DESTINATION')
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:fail('PRESERVATION_BUSY')
        yield fd
    finally:
        if lock is not None:os.close(lock)
        os.close(fd)


def copy_verified(source,item,outfd,name):
    temporary='.'+uuid.uuid4().hex+'.partial'
    dst=None;src=None
    try:
        src=os.open(source,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK);before=os.fstat(src)
        if not stat.S_ISREG(before.st_mode):fail('UNSAFE_PRESERVATION_PATH')
        dst=os.open(temporary,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600,dir_fd=outfd)
        digest=hashlib.sha256();size=0
        while block:=os.read(src,1024**2):
            digest.update(block);size+=len(block);view=memoryview(block)
            while view:view=view[os.write(dst,view):]
        os.fsync(dst);os.close(dst);dst=None
        if identity(before)!=identity(os.fstat(src)) or (digest.hexdigest(),size)!=key(item):fail('OUTPUT_DIGEST')
        check=os.open(temporary,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=outfd)
        try:actual=hashed_fd(check)
        finally:os.close(check)
        if actual[:2]!=key(item):fail('DESTINATION_DIGEST')
        try:os.link(temporary,name,src_dir_fd=outfd,dst_dir_fd=outfd,follow_symlinks=False)
        except FileExistsError:pass  # Never replace: independently validate it.
        os.fsync(outfd)
        final=os.open(name,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=outfd)
        try:actual=hashed_fd(final)
        finally:os.close(final)
        if actual[:2]!=key(item):fail('DESTINATION_CONFLICT')
        return actual
    finally:
        if src is not None:os.close(src)
        if dst is not None:os.close(dst)
        try:os.unlink(temporary,dir_fd=outfd)
        except FileNotFoundError:pass


def dispatch(request,archive,base,emit):
    store=Store(archive,base)
    def progress(stage,done,total):emit('preservation_progress',stage=stage,done=done,total=total)
    def send_session(session):
        emit('review_queue_reset')
        for start in range(0,len(session['queue']),200):emit('review_queue',items=session['queue'][start:start+200])
        return {k:v for k,v in session.items() if k!='queue'}
    def send_items(items):
        batch=[];size=0
        for item in items:
            length=len(json.dumps(item).encode('utf8'))+2
            if length>48000:fail('MESSAGE_LIMIT')
            if batch and size+length>48000:emit('preservation_items',items=batch);batch=[];size=0
            batch.append(item);size+=length
        if batch:emit('preservation_items',items=batch)
    operation=request['operation']
    if operation.startswith('preservation_ai_'):
        from ai_review import dispatch as ai_dispatch
        # AI writes only its own state. One global worker/model lease, no
        # choices lease during inference: personal review can continue.
        with lease(store.base/'.ai-worker.lock',True):ai_dispatch(store,None,request,emit)
        return
    with store.locked() as db:
        if operation in ('preservation_duplicates_scan','preservation_duplicates_list','preservation_duplicates_confirm','preservation_duplicates_merge'):
            summary={}
            if operation=='preservation_duplicates_scan':
                if request.get('confirm') is not True:fail('DUPLICATE_SCAN_CONFIRMATION_REQUIRED')
                summary=duplicates.scan(store,db,progress)
            elif operation=='preservation_duplicates_confirm':
                if request.get('confirm') is not True:fail('DUPLICATE_GROUP_CONFIRMATION_REQUIRED')
                duplicates.confirm(db,request.get('group'),request.get('enabled'),request.get('representative'))
            elif operation=='preservation_duplicates_merge':
                if request.get('confirm') is not True:fail('DUPLICATE_GROUP_CONFIRMATION_REQUIRED')
                duplicates.merge(db,request.get('groups'),store.items(db),request.get('representative'))
            saved=db.execute('SELECT summary FROM duplicate_scan WHERE id=1').fetchone()
            if not summary and saved:summary=json.loads(saved[0])
            groups=duplicates.describe(db,store.items(db))
            for group in groups:emit('preservation_duplicate_group',**group)
            emit('preservation_duplicates_ready',count=len(groups),summary=summary)
        elif operation=='preservation_load':
            items=store.items(db)
            send_items(items)
            config=canonical(store.directory/'ai/config.json')
            enabled=json.loads(config.read_text()).get('enabled',False) if config.exists() else False
            emit('preservation_loaded',count=len(items),selected=sum(i['keep'] for i in items),session=send_session(store.session(db)),ai_enabled=enabled)
        elif operation in ('preservation_review_start','preservation_review_action','preservation_review_undo','preservation_review_range'):
            before={i['asset']:i for i in store.items(db)}
            if operation=='preservation_review_range':
                session=store.review_action(db,dict(request,action='range',end=len(request['queue'])-1))
            elif operation=='preservation_review_start':session=store.start_review(db,request['queue'],request['source'])
            elif operation=='preservation_review_undo':session=store.undo_review(db)
            else:session=store.review_action(db,request)
            items=[i for i in store.items(db) if before.get(i['asset'])!=i]
            send_items(items)
            emit('preservation_review_saved',session=send_session(session))
        elif operation=='preservation_select':
            before={i['asset']:i for i in store.items(db)}
            store.choose(db,request['relative'],request['keep'])
            send_items([i for i in store.items(db) if before.get(i['asset'])!=i])
            emit('preservation_review_saved',session=send_session(store.session(db)))
        elif operation=='preservation_plan_folder':
            plan=store.plan_folder(db,Path(request['destination']),progress)
            emit('preservation_plan',id=plan['id'],count=len(plan['items']),new_files=plan['new_files'],existing=len(plan['items'])-plan['new_files'],bytes=plan['new_bytes'],destination=plan['destination'])
        elif operation=='preservation_execute_folder':
            if request.get('confirm') is not True:fail('SAVE_CONFIRMATION_REQUIRED')
            result=store.execute_folder(db,request['plan_id'],progress)
            emit('preservation_saved',**{k:v for k,v in result.items() if k!='items'})
        elif operation=='preservation_receipts':
            receipts=[]
            for path in sorted(store.plans.glob('*-receipt.json'),key=lambda p:p.stat().st_mtime,reverse=True)[:10]:
                value=json.loads(canonical(path).read_text())
                receipts.append(dict(kind='folder',state=value['state'],verified=value['verified'],total=value.get('total',value['verified'])))
            journal=store.directory/'photos/journal.json'
            if journal.exists():
                values=json.loads(canonical(journal).read_text()).values()
                receipts.insert(0,dict(kind='photos',verified=sum(v.get('state','').startswith('verified_') for v in values),total=len(values)))
            emit('preservation_receipts',receipts=receipts,path=str(store.directory))
        elif operation=='preservation_prepare_photos':
            folder,count=store.photo_input(db,progress,pending_only=request.get('pending_only') is True);emit('preservation_photos_ready',path=str(folder),count=count)
        else:fail('INVALID_OPERATION')
