"""Exercise a built app with invented review data; no windows or personal storage."""
import hashlib,json,os,sqlite3,subprocess,sys,tempfile,uuid
from pathlib import Path
os.umask(0o077)
bundle=Path(sys.argv[1]);runtime=bundle/'Contents/Resources/runtime'
with tempfile.TemporaryDirectory(prefix='wamedia-review-broker-',dir='/private/tmp') as folder:
 root=Path(folder);storage=root/'storage';archive=storage/'Jobs/batch-invented';(archive/'exports/unknown-date').mkdir(parents=True);(archive/'.lock').touch()
 with sqlite3.connect(archive/'catalog.sqlite') as db:
  db.executescript('CREATE TABLE assets(id,sha256,size_bytes,media_type);CREATE TABLE copy_verifications(asset_id,relative_path,status,expected_sha256,reread_sha256,expected_size,reread_size);')
  for index in range(600):
   data=('INVENTED-'+str(index)).encode();h=hashlib.sha256(data).hexdigest();rel='unknown-date/'+h+'.png';(archive/'exports'/rel).write_bytes(data)
   db.execute('INSERT INTO assets VALUES (?,?,?,?)',(index,h,len(data),'png'));db.execute('INSERT INTO copy_verifications VALUES (?,?,?,?,?,?,?)',(index,rel,'verified',h,h,len(data),len(data)))
 before={str(f.relative_to(archive)):hashlib.sha256(f.read_bytes()).hexdigest() for f in archive.rglob('*') if f.is_file()}
 def call(operation,**kwargs):
  result=subprocess.run([sys.executable,'-B','-I','-S',str(runtime/'preview/gui_bridge.py'),str(storage)],input=json.dumps(dict(operation=operation,archive=str(archive),**kwargs))+'\n',capture_output=True,text=True,timeout=60)
  assert result.returncode==0 and not result.stderr,(result.returncode,result.stdout,result.stderr)
  lines=result.stdout.splitlines();assert all(len(line.encode())<=65536 for line in lines)
  return [json.loads(line) for line in lines]
 events=call('preservation_load');items=[i for event in events if event['type']=='preservation_items' for i in event['data']['items']];assert len(items)==600
 queue=[i['asset'] for i in items];call('preservation_review_start',queue=queue,source='invented 600-row filter')
 action=dict(id=str(uuid.uuid4()),action='decide',asset=queue[0],decision='keep',advance=True)
 events=call('preservation_review_action',**action);assert events[-1]['data']['session']['cursor']==1
 events=call('preservation_review_action',**action);assert events[-1]['data']['session']['cursor']==1
 events=call('preservation_review_undo');assert events[-1]['data']['session']['cursor']==0
 events=call('preservation_review_range',id=str(uuid.uuid4()),queue=queue[:50],source='invented subset',confirm=True)
 events=call('preservation_load');items=[i for e in events if e['type']=='preservation_items' for i in e['data']['items']];assert sum(i['decision']=='reject' for i in items)==50
 call('preservation_review_undo')
 assert before=={str(f.relative_to(archive)):hashlib.sha256(f.read_bytes()).hexdigest() for f in archive.rglob('*') if f.is_file()}
 print(json.dumps(dict(bundled_review_integration='passed',invented_assets=600,large_queue_framing=True,durable_replay=True,range_undo=True,archive_unchanged=True)))
