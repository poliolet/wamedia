"""Built-broker integration on generated images only. No UI or personal data."""
import hashlib,json,os,sqlite3,subprocess,sys,tempfile,uuid
from pathlib import Path
os.umask(0o077)
bundle=Path(sys.argv[1]).resolve();rootcode=Path(__file__).resolve().parents[1]
runtime=bundle/'Contents/Resources/runtime'
sys.path.insert(0,str(runtime/'preview'));import duplicates
with tempfile.TemporaryDirectory(prefix='wamedia-duplicates-smoke-',dir='/private/tmp') as folder:
 root=Path(folder);source=root/'images';cache=root/'cache';cache.mkdir()
 maker=root/'maker'
 subprocess.run(['xcrun','swiftc','-parse-as-library','-module-cache-path',str(cache),str(rootcode/'tests/MakeDuplicateFixtures.swift'),'-o',str(maker)],check=True)
 subprocess.run([str(maker),str(source)],check=True)
 storage=root/'storage';archive=storage/'Jobs/batch-invented';(archive/'exports/unknown-date').mkdir(parents=True);(archive/'.lock').touch()
 items={}
 with sqlite3.connect(archive/'catalog.sqlite') as db:
  db.executescript('CREATE TABLE assets(id,sha256,size_bytes,media_type);CREATE TABLE copy_verifications(asset_id,relative_path,status,expected_sha256,reread_sha256,expected_size,reread_size);')
  for n,file in enumerate(sorted(source.glob('*.jpg'))):
   data=file.read_bytes();sha=hashlib.sha256(data).hexdigest();relative='unknown-date/'+sha+'.jpg'
   (archive/'exports'/relative).write_bytes(data);items[file.stem]=dict(asset=sha+':'+str(len(data)),relative=relative)
   db.execute('INSERT INTO assets VALUES (?,?,?,?)',(n,sha,len(data),'jpg'));db.execute('INSERT INTO copy_verifications VALUES (?,?,?,?,?,?,?)',(n,relative,'verified',sha,sha,len(data),len(data)))
 before={str(f.relative_to(archive)):hashlib.sha256(f.read_bytes()).hexdigest() for f in archive.rglob('*') if f.is_file()}
 def call(operation,**kw):
  r=subprocess.run([sys.executable,'-B','-I','-S',str(runtime/'preview/gui_bridge.py'),str(storage)],input=json.dumps(dict(operation=operation,archive=str(archive),**kw))+'\n',capture_output=True,text=True,timeout=90)
  assert r.returncode==0 and not r.stderr,(r.returncode,r.stdout,r.stderr)
  assert all(len(line.encode())<65536 for line in r.stdout.splitlines())
  return [json.loads(line) for line in r.stdout.splitlines()]
 call('preservation_load');call('preservation_select',relative=items['small']['relative'],keep=True)
 queue=[items[x]['asset'] for x in ('edited','small','other','large')]
 call('preservation_review_start',queue=queue,source='invented frozen queue')
 call('preservation_review_action',id=str(uuid.uuid4()),action='move',cursor=1)
 events=call('preservation_duplicates_scan',confirm=True)
 groups=[e['data'] for e in events if e['type']=='preservation_duplicate_group']
 assert len(groups)==1,events
 g=groups[0];assert {i['asset'] for i in g['items']}=={items[x]['asset'] for x in ('small','medium','large','largest')}
 assert g['representative']==items['largest']['asset'] and g['state']=='proposed'
 summary=events[-1]['data']['summary'];assert summary['unsupported']==1 and summary['error']==0
 store_path=next((storage/'Preservation').glob('*/choices.sqlite'))
 from contextlib import closing
 with closing(sqlite3.connect(store_path.as_uri()+'?mode=ro',uri=True)) as db:
  rotated=json.loads(db.execute('SELECT payload FROM duplicate_features WHERE asset=?',(items['rotated']['asset'],)).fetchone()[0])
  assert (rotated['width'],rotated['height'])==(400,300)
 # Local scan never changes retention decisions.
 def loaded():
  e=call('preservation_load');return [r for x in e if x['type']=='preservation_items' for r in x['data']['items']],e[-1]['data']
 rows,_=loaded();assert [r['asset'] for r in rows if r['keep']]==[items['small']['asset']]
 call('preservation_duplicates_confirm',group=g['id'],enabled=True,confirm=True)
 rows,last=loaded();assert [r['asset'] for r in rows if r['keep']]==[items['largest']['asset']]
 assert last['session']['cursor']==1
 # Queue tail is collapsed; next decision represents the best image only.
 events=call('preservation_load');actual=[a for e in events if e['type']=='review_queue' for a in e['data']['items']]
 assert actual==[items['edited']['asset'],items['largest']['asset'],items['other']['asset']],actual
 call('preservation_review_action',id=str(uuid.uuid4()),action='decide',asset=items['largest']['asset'],decision='reject',advance=True)
 rows,_=loaded();assert sum(r['decision']=='reject' for r in rows)==4
 call('preservation_review_undo');rows,_=loaded();assert sum(r['keep'] for r in rows)==1
 dest=root/'destination';dest.mkdir()
 events=call('preservation_plan_folder',destination=str(dest));plan=events[-1]['data'];assert plan['new_files']==1
 call('preservation_execute_folder',plan_id=plan['id'],confirm=True)
 output=list((dest/'Wamedia').glob('*.jpg'));assert len(output)==1 and output[0].read_bytes()==(source/'largest.jpg').read_bytes()
 call('preservation_prepare_photos');call('preservation_duplicates_scan',confirm=True)
 rows,_=loaded();assert sum(r['keep'] for r in rows)==1
 call('preservation_duplicates_confirm',group=g['id'],enabled=False,confirm=True)
 rows,_=loaded();assert [r['asset'] for r in rows if r['keep']]==[items['small']['asset']]
 # Reproduce two independent groups of the same invented scene. Join through
 # the actual broker, then verify raw marks, receipts and best-only saving.
 with closing(sqlite3.connect(store_path)) as db:
  for names in [('small','medium'),('large','largest')]:
   members=[items[x]['asset'] for x in names]
   db.execute('INSERT INTO duplicate_groups VALUES (?,?,?,?)',(duplicates.group_id(members),json.dumps(members),members[-1],'proposed'))
  db.commit()
  raw=db.execute('SELECT * FROM review ORDER BY asset').fetchall()
 group_ids=[duplicates.group_id([items[x]['asset'] for x in names]) for names in [('small','medium'),('large','largest')]]
 receipt_files={str(f):hashlib.sha256(f.read_bytes()).hexdigest() for f in store_path.parent.rglob('*.json')}
 events=call('preservation_duplicates_merge',groups=group_ids,confirm=True)
 joined=[e['data'] for e in events if e['type']=='preservation_duplicate_group']
 assert len(joined)==1 and joined[0]['state']=='confirmed' and len(joined[0]['items'])==4
 assert joined[0]['representative']==items['largest']['asset']
 with closing(sqlite3.connect(store_path.as_uri()+'?mode=ro',uri=True)) as db:
  assert raw==db.execute('SELECT * FROM review ORDER BY asset').fetchall()
 assert receipt_files=={str(f):hashlib.sha256(f.read_bytes()).hexdigest() for f in store_path.parent.rglob('*.json')}
 rows,_=loaded();assert [r['asset'] for r in rows if r['keep']]==[items['largest']['asset']]
 events=call('preservation_plan_folder',destination=str(dest));plan=events[-1]['data']
 assert plan['new_files']==0 and plan['existing']==1
 call('preservation_execute_folder',plan_id=plan['id'],confirm=True)
 assert len(list((dest/'Wamedia').glob('*.jpg')))==1
 # An explicit smaller variant must flow through the installed broker,
 # subsequent scan, fast-review queue, Photos input and verified folder copy.
 selected=items['medium']['asset'];gid=joined[0]['id']
 receipt_files={str(f):hashlib.sha256(f.read_bytes()).hexdigest() for f in store_path.parent.rglob('*-receipt.json')}
 call('preservation_duplicates_confirm',group=gid,enabled=True,representative=selected,confirm=True)
 call('preservation_duplicates_scan',confirm=True)
 rows,_=loaded();assert [r['asset'] for r in rows if r['keep']]==[selected]
 with closing(sqlite3.connect(store_path.as_uri()+'?mode=ro',uri=True)) as db:
  assert raw==db.execute('SELECT * FROM review ORDER BY asset').fetchall()
 call('preservation_prepare_photos')
 photo_input=json.loads((store_path.parent/'photos/input.json').read_text())
 assert [i['asset'] for i in photo_input['items']]==[selected]
 events=call('preservation_plan_folder',destination=str(dest));plan=events[-1]['data']
 assert plan['new_files']==1 and plan['existing']==0
 call('preservation_execute_folder',plan_id=plan['id'],confirm=True)
 assert any(f.read_bytes()==(source/'medium.jpg').read_bytes() for f in (dest/'Wamedia').glob('*.jpg'))
 assert all(hashlib.sha256(Path(f).read_bytes()).hexdigest()==h for f,h in receipt_files.items())
 assert before=={str(f.relative_to(archive)):hashlib.sha256(f.read_bytes()).hexdigest() for f in archive.rglob('*') if f.is_file()}
 # Exercise the actual decoder policy against a compiled synthetic canary.
 canary=root/'canary';subprocess.run(['xcrun','swiftc','-parse-as-library','-module-cache-path',str(cache),str(rootcode/'tests/DuplicateSandboxCanary.swift'),'-o',str(canary)],check=True)
 allowed=source/'small.jpg';forbidden=root/'private-control';forbidden.write_bytes(b'INVENTED');outside=root/'denied-write'
 result=subprocess.run(['/usr/bin/sandbox-exec','-p',duplicates.decoder_profile(canary,allowed),str(canary),str(forbidden),str(outside)],capture_output=True,text=True,timeout=15)
 assert result.returncode==0 and not outside.exists(),(result.returncode,result.stdout,result.stderr)
 subprocess.run(['/usr/bin/codesign','--verify','--deep','--strict',str(bundle)],check=True)
 print(json.dumps(dict(invented_duplicate_broker='passed',explicit_merge=True,manual_representative=True,manual_photos_input=True,merge_receipts_unchanged=True,resized_pair=True,edited_separate=True,orientation_read=True,invalid_unsupported=True,old_choices_preserved=True,cursor_preserved=True,one_best_copy_verified=True,undo=True,unconfirmed_never_hidden=True,archive_unchanged=True,decoder_isolated=True)))
