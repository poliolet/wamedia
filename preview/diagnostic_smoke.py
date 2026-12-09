"""Invented encrypted failed-header fixture; never reads personal sources."""
import base64,hashlib,importlib.util,json,os,plistlib,socket,sqlite3,subprocess,sys,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];APP=ROOT
sys.path.insert(0,str(ROOT/'preview'));sys.path.insert(0,str(ROOT/'.tools/macos-deps'))
from confinement import spawn,profile
from launcher import event,send
from batch_launcher import lock_archive,cleanup_scratch
from Crypto.Cipher import AES
spec=importlib.util.spec_from_file_location('old',ROOT/'tools/run_minimal_probe.py');old=importlib.util.module_from_spec(spec);spec.loader.exec_module(old)
os.umask(0o077)
with tempfile.TemporaryDirectory(prefix='wamedia-header-test-',dir='/private/tmp') as d,socket.socket() as server:
 base=Path(d);source=base/'source';source.mkdir();gen=base/'gen';gen.mkdir();(gen/'oracle').mkdir();(gen/'oracle/original.png').write_bytes(old.original_png())
 guard=base/'guard';guard.mkdir();(guard/'read-marker').write_bytes(b'INVENTED_READ_ONLY');outside=base/'outside';outside.write_bytes(b'INVENTED_PRIVATE_CONTROL')
 server.bind(('127.0.0.1',0));server.listen(8)
 password=(bytes(range(33,65))+b'fixture').decode()
 def config(work):return dict(source=str(source),work=str(work),guard=str(guard),outside=str(outside),port=server.getsockname()[1],password=password,wal=True)
 p=spawn(source,gen,guard,[str(ROOT/'preview/fixture_worker.py')]);out,err=p.communicate(json.dumps(config(gen)).encode()+b'\n',timeout=60);assert p.returncode==0 and not err
 for rel,encoded in json.loads(out)['fixture'].items():
  path=source/rel;path.parent.mkdir(exist_ok=True);path.write_bytes(base64.b64decode(encoded))
 (source/'Status.plist').write_bytes(plistlib.dumps({'SnapshotState':'finished'}));(source/'Info.plist').write_bytes(plistlib.dumps({'Synthetic':True}))
 fid=hashlib.sha1(b'AppDomainGroup-group.net.whatsapp.WhatsApp.shared-Message/Media/probe-present.png').hexdigest()
 media=source/fid[:2]/fid;content=(24).to_bytes(4,'big')+b'ftypiso6'+bytes(4)+b'isommp42'+b'X'*45
 assert len(content)==69;media.write_bytes(AES.new(bytes([103])*32,AES.MODE_CBC,iv=bytes(16)).encrypt(content+bytes([11])*11))
 archive=base/'separate-parent/archive';archive.mkdir(parents=True);(archive/'.batch-v1').write_bytes(b'wamedia-batch-v1\n');fd=lock_archive(archive)
 p=spawn(source,archive,guard,[str(ROOT/'preview/batch_worker.py')],pass_fds=(fd,));cfg=config(archive);cfg['lock_fd']=fd;send(p,cfg)
 while True:
  e=event(p,60)
  if e['type']=='action_required':send(p,{'operation':'cancel'})
  if e['type']=='summary':break
 p.wait();assert p.returncode==130
 cleanup_scratch(archive)
 with sqlite3.connect(archive/'catalog.sqlite') as c:
  c.execute("UPDATE archive_entries SET phase='failed',kind='mp4',failure_code='UNSUPPORTED_MEDIA_CONTENT' WHERE phase='pending'")
 before=old.snapshot(archive);source_before=old.snapshot(source)
 work=base/'diag';work.mkdir();probe=ROOT/'preview/diagnose_mp4.py'
 from diagnose_mp4 import diagnostic_policy
 policy=diagnostic_policy(source,work,guard,archive,probe)
 attack=subprocess.run(['/usr/bin/sandbox-exec','-p',policy,sys.executable,'-I','-S','-c',"from pathlib import Path;Path("+repr(str(archive/'forbidden-write'))+").write_text('INVENTED')"],capture_output=True)
 assert attack.returncode!=0 and not (archive/'forbidden-write').exists()
 p=subprocess.Popen(['/usr/bin/sandbox-exec','-p',policy,sys.executable,'-I','-S',str(probe),'preflight',str(APP)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,pass_fds=(fd,),env={'PATH':'/usr/bin:/bin','TMPDIR':str(work)})
 out,err=p.communicate(json.dumps(dict(archive=str(archive),lock_fd=fd)).encode()+b'\n',timeout=60)
 assert p.returncode==0 and not err,(out,err)
 assert json.loads(out)==dict(result='catalog_preflight_complete',eligible=1)
 p=subprocess.Popen(['/usr/bin/sandbox-exec','-p',policy,sys.executable,'-I','-S',str(probe),'worker',str(APP)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,pass_fds=(fd,),env={'PATH':'/usr/bin:/bin','LANG':'en_US.UTF-8','TMPDIR':str(work/'tmp')})
 cfg=config(work);cfg.update(archive=str(archive),lock_fd=fd);out,err=p.communicate(json.dumps(cfg).encode()+b'\n',timeout=60)
 assert p.returncode==0 and not err,(p.returncode,out,err)
 r=json.loads(out);assert r['examined']==1 and r['groups']==[{'first_atom':'ftyp','layout':'ftyp_at_start','major_brand':'iso6','compatible_brands':'isom,mp42','count':1}],r
 assert old.snapshot(archive)==before and old.snapshot(source)==source_before
 assert not (work/'tmp').exists();os.close(fd)
 print(json.dumps({'synthetic_diagnostic':'pass','archive_read_only_canary':'pass','source_and_archive_unchanged':True,'temporary_plaintext_removed':True}))
