"""Local duplicate candidates, explicit confirmation and resolution ranking.

Visual similarity is not identity. Only confirmed groups affect review/save.
No original, review decision or Photos receipt is changed by a scan.
"""
import hashlib
import json
from pathlib import Path
import subprocess

VERSION='rgb16-dhash64-v1'
MAX_GROUP=40


def schema(db):
    db.execute('CREATE TABLE IF NOT EXISTS duplicate_scan(id INTEGER PRIMARY KEY CHECK(id=1),summary TEXT NOT NULL)')
    db.execute('CREATE TABLE IF NOT EXISTS duplicate_features(asset TEXT PRIMARY KEY,payload TEXT NOT NULL)')
    db.execute("CREATE TABLE IF NOT EXISTS duplicate_groups(id TEXT PRIMARY KEY,members TEXT NOT NULL,representative TEXT NOT NULL,state TEXT NOT NULL CHECK(state IN ('proposed','confirmed','dismissed')))")


def best(members,features):
    # Pixel area first; shorter edge resolves ties, asset ID is stable. Byte
    # size is deliberately not used to rank resolution.
    return max(members,key=lambda a:(features[a]['width']*features[a]['height'],min(features[a]['width'],features[a]['height']),a))


def similar(a,b):
    if abs(a['width']/a['height']-b['width']/b['height'])>0.003:return False
    if (int(a['dhash'],16)^int(b['dhash'],16)).bit_count()>3:return False
    x=a['rgb'];y=b['rgb']
    if len(x)!=768 or len(y)!=768:return False
    # Uniform cards, tiny thumbnails and animation are never candidates.
    if min(a['width'],a['height'],b['width'],b['height'])<128:return False
    contrast=lambda rgb:max(max(rgb[c::3])-min(rgb[c::3]) for c in range(3))
    if min(contrast(x),contrast(y))<40:return False
    diffs=[abs(u-v) for u,v in zip(x,y)]
    return sum(diffs)/768<=6 and max(sum(diffs[i:i+12])/12 for i in range(0,768,12))<=24


def candidates(features):
    """Four hash bands give a bounded candidate search; complete-link avoids
    merging chains A~B~C when A and C differ. Overflow stays ungrouped."""
    buckets={};groups=[];membership={};overflow=0
    for asset in sorted(features):
        f=features[asset];h=int(f['dhash'],16);keys=[(band,(h>>(band*16))&65535) for band in range(4)]
        neighbors=set()
        for k in keys:neighbors.update(buckets.get(k,[]))
        if len(neighbors)>2000:overflow+=1
        else:
            for index in sorted({membership[n] for n in neighbors}):
                g=groups[index]
                if len(g)<MAX_GROUP and all(similar(f,features[n]) for n in g):
                    g.append(asset);membership[asset]=index;break
        if asset not in membership:membership[asset]=len(groups);groups.append([asset])
        for k in keys:
            bucket=buckets.setdefault(k,[])
            if len(bucket)<=2000:bucket.append(asset)
    return [g for g in groups if len(g)>1],overflow


def group_id(members):return hashlib.sha256('\n'.join(sorted(members)).encode()).hexdigest()


def records(db):
    return [dict(id=i,members=json.loads(m),representative=r,state=s) for i,m,r,s in db.execute('SELECT id,members,representative,state FROM duplicate_groups ORDER BY id')]


def decorate(db,items):
    by_id={i['asset']:i for i in items}
    for g in records(db):
        if g['state']!='confirmed' or any(a not in by_id for a in g['members']):continue
        members=[by_id[a] for a in g['members']]
        votes={i['decision'] for i in members if i['decision']!='pending'}
        conflict=len(votes)>1
        decision='doubt' if conflict else next(iter(votes),'pending')
        for i in members:
            i['individual_decision']=i['decision'];i['decision']=decision
            i['keep']=decision=='keep' and i['asset']==g['representative']
            i['duplicate']=dict(id=g['id'],count=len(members),representative=g['representative'],conflict=conflict)
    return items


def members_for(db,asset):
    for g in records(db):
        if g['state']=='confirmed' and asset in g['members']:return g['members']
    return [asset]


def collapse(items,queue):
    known={i['asset']:i for i in items};result=[];seen=set()
    for a in queue:
        representative=known[a].get('duplicate',{}).get('representative',a)
        if representative not in seen:seen.add(representative);result.append(representative)
    return result


def describe(db,items):
    known={i['asset']:i for i in items};features={a:json.loads(p) for a,p in db.execute('SELECT asset,payload FROM duplicate_features')}
    result=[]
    for g in records(db):
        if g['state']=='dismissed' or any(a not in known for a in g['members']):continue
        row=dict(g);row['items']=[dict(asset=a,relative=known[a]['relative'],kind=known[a]['kind'],decision=known[a].get('individual_decision',known[a]['decision']),width=features.get(a,{}).get('width',0),height=features.get(a,{}).get('height',0)) for a in g['members']]
        row.pop('members');result.append(row)
    return result


def confirm(db,group,enabled,representative=None):
    from preservation import fail
    rows=records(db);g=next((x for x in rows if x['id']==group),None)
    if not g or type(enabled) is not bool:fail('INVALID_DUPLICATE_GROUP')
    if representative is not None and (not enabled or not isinstance(representative,str) or representative not in g['members']):
        fail('INVALID_DUPLICATE_REPRESENTATIVE')
    representative=g['representative'] if representative is None else representative
    if enabled and any(x['state']=='confirmed' and x['id']!=group and set(x['members'])&set(g['members']) for x in rows):fail('DUPLICATE_GROUP_OVERLAP')
    with db:
        db.execute('UPDATE duplicate_groups SET state=?,representative=? WHERE id=?',('confirmed' if enabled else 'dismissed',representative,group))
        if enabled:collapse_session(db,g['members'],representative)


def collapse_session(db,members,representative):
    # Keep the visited prefix and cursor; only collapse the unvisited tail.
    session=db.execute('SELECT queue,cursor FROM review_session WHERE id=1').fetchone()
    if session:
        queue=json.loads(session[0]);cursor=session[1];tail=[];seen=set()
        for a in queue[cursor:]:
            value=representative if a in members else a
            if value not in seen:seen.add(value);tail.append(value)
        db.execute('UPDATE review_session SET queue=? WHERE id=1',(json.dumps(queue[:cursor]+tail),))


def merge(db,groups,items,representative=None):
    """Explicit visual confirmation can join groups missed by the heuristic.

    This changes grouping only, never raw decisions, receipts or source files.
    Both current groups must still exist. Fail closed on a stale/invalid plan.
    """
    from preservation import fail
    if not isinstance(groups,list) or len(groups)!=2 or any(not isinstance(g,str) for g in groups) or len(set(groups))!=2:
        fail('INVALID_DUPLICATE_MERGE')
    all_groups=records(db);chosen=[g for g in all_groups if g['id'] in groups and g['state']!='dismissed']
    if len(chosen)!=2:fail('DUPLICATE_MERGE_CHANGED')
    members=sorted({a for g in chosen for a in g['members']})
    if len(members)>100:fail('DUPLICATE_MERGE_LIMIT')
    if any(set(g['members'])&set(members) for g in all_groups if g['id'] not in groups and g['state']!='dismissed'):
        fail('DUPLICATE_GROUP_OVERLAP')
    known={i['asset']:i for i in items}
    features={a:json.loads(p) for a,p in db.execute('SELECT asset,payload FROM duplicate_features') if a in members}
    if any(a not in known or a not in features or features[a].get('state')!='complete' or
           type(features[a].get('width')) is not int or type(features[a].get('height')) is not int or
           min(features[a]['width'],features[a]['height'])<=0 for a in members):fail('DUPLICATE_MERGE_CHANGED')
    # Bound the subsequent group response before changing any persistent state.
    if sum(len(json.dumps(known[a]).encode()) for a in members)>40000:fail('DUPLICATE_MERGE_LIMIT')
    if representative is not None and (not isinstance(representative,str) or representative not in members):
        fail('INVALID_DUPLICATE_REPRESENTATIVE')
    representative=best(members,features) if representative is None else representative
    gid=group_id(members)
    with db:
        db.executemany('DELETE FROM duplicate_groups WHERE id=?',[(g,) for g in groups])
        db.execute('INSERT OR REPLACE INTO duplicate_groups VALUES (?,?,?,?)',(gid,json.dumps(members),representative,'confirmed'))
        collapse_session(db,members,representative)
    return gid


def helper_path():
    # The helper is an ad-hoc signed sibling in the built app, not an arbitrary
    # user-selected executable or shell command.
    return Path(__file__).resolve().parents[3]/'MacOS/WamediaImageFeatures'


def decoder_profile(helper,path):
    q=lambda p:json.dumps(str(p))
    reads=[Path('/System'),Path('/usr'),Path('/Library/Apple'),helper,path]
    ancestors={p for root in reads for p in root.parents}
    literals=' '.join('(literal '+q(p)+')' for p in [helper,path,*sorted(ancestors)])
    return '(version 1)(allow default)(deny network*)(deny file-write*)(allow file-write* (literal "/dev/null"))(deny file-read-data)(allow file-read-metadata)(allow file-read-data (subpath "/System") (subpath "/usr") (subpath "/Library/Apple") (literal "/dev/urandom") (literal "/dev/random") (literal "/dev/null") '+literals+')'


def fingerprint(archive,item,helper=None):
    from preservation import check_item,canonical
    if item['kind'] not in ('jpg','png','heic','avif','webp') or item['size']>64*1024**2:return dict(state='unsupported',version=VERSION)
    path,_=check_item(archive,item);helper=canonical(helper or helper_path())
    profile=decoder_profile(helper,path)
    with subprocess.Popen(['/usr/bin/sandbox-exec','-p',profile,str(helper),str(path),item['sha256']],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL) as proc:
        try:out,_=proc.communicate(timeout=20)
        except BaseException:
            proc.kill();proc.wait();raise
        if proc.returncode!=0:return dict(state='error',version=VERSION)
    try:
        f=json.loads(out)
        if f.get('state')=='complete':
            assert type(f['width']) is int and type(f['height']) is int and 0<f['width']<=100000 and 0<f['height']<=100000
            assert isinstance(f['rgb'],list) and len(f['rgb'])==768 and all(type(v) is int and 0<=v<=255 for v in f['rgb'])
            assert isinstance(f['dhash'],str) and len(f['dhash'])==16 and int(f['dhash'],16)>=0
        else:assert f.get('state')=='unsupported'
        return dict(f,version=VERSION)
    except (ValueError,TypeError,KeyError,AssertionError):return dict(state='error',version=VERSION)


def scan(store,db,progress,extract=fingerprint):
    items=store.items(db);features={};counts=dict(complete=0,unsupported=0,error=0)
    cached={a:json.loads(p) for a,p in db.execute('SELECT asset,payload FROM duplicate_features')}
    for n,item in enumerate(items,1):
        a=item['asset'];f=cached.get(a,{})
        if f.get('version')!=VERSION or f.get('state') not in ('complete','unsupported'):
            try:f=extract(store.archive,item)
            except subprocess.TimeoutExpired:f=dict(state='error',version=VERSION)
            with db:db.execute('INSERT OR REPLACE INTO duplicate_features VALUES (?,?)',(a,json.dumps(f)))
        counts[f['state']]+=1
        if f['state']=='complete':features[a]=f
        if n%25==0 or n==len(items):progress('duplicates',n,len(items))
    # Confirmed/rejected groups survive rescans. Never silently enlarge them.
    reserved={a for g in records(db) for a in g['members'] if g['state']!='proposed'}
    found,overflow=candidates({a:f for a,f in features.items() if a not in reserved})
    with db:
        db.execute("DELETE FROM duplicate_groups WHERE state='proposed'")
        for members in found:db.execute('INSERT INTO duplicate_groups VALUES (?,?,?,?)',(group_id(members),json.dumps(sorted(members)),best(members,features),'proposed'))
    result=dict(counts,proposed=len(found),candidate_overflow=overflow)
    with db:db.execute('INSERT OR REPLACE INTO duplicate_scan VALUES (1,?)',(json.dumps(result),))
    return result
