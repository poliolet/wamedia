"""Invented native smoke fixture only; never accepts a personal source."""
import importlib.util
import json
from pathlib import Path
import sys
import base64
import sqlite3
import hashlib
import plistlib
from contextlib import closing

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'preview'))
from worker import receive,checks
config=receive();checks(config)
work=Path(config['work'])
sys.path.insert(0,str(ROOT/'.tools/macos-deps'))
sys.path.insert(0,str(ROOT/'tools'))
spec=importlib.util.spec_from_file_location('fixture',ROOT/'tools/minimal_probe.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
def mapped(value):
    text=str(value)
    if text.startswith('/work/'): return work/text.removeprefix('/work/')
    if text.startswith('/oracle/'): return work/'oracle'/text.removeprefix('/oracle/')
    raise ValueError('UNEXPECTED_FIXTURE_PATH')
m.Path=mapped
result=m.generate(True)
# A conflicting uppercase domain sorts before the validated domain in the
# upstream LIKE query. Its invalid payload must never be selected.
from Crypto.Cipher import AES
plain=work/'collision.sqlite'
key=bytes([102])*32
plain.write_bytes(AES.new(key,AES.MODE_CBC,iv=bytes(16)).decrypt(base64.b64decode(result['fixture']['Manifest.db'])))
with closing(sqlite3.connect(plain)) as db,db:
    if config.get('wal'):
        domain=m.DOMAIN
        fid=hashlib.sha1((domain+'-ChatStorage.sqlite').encode()).hexdigest()
        encoded=result['fixture'][fid[:2]+'/'+fid]
        content=AES.new(bytes([103])*32,AES.MODE_CBC,iv=bytes(16)).decrypt(base64.b64decode(encoded))
        chat=work/'wal-chat.sqlite';chat.write_bytes(content[:-content[-1]])
        with closing(sqlite3.connect(chat)) as live:
            live.execute("UPDATE ZWAMEDIAITEM SET ZMEDIALOCALPATH='Media/absent-unless-wal.png' WHERE Z_PK=1");live.commit()
            live.execute('PRAGMA journal_mode=WAL');live.execute('PRAGMA wal_autocheckpoint=0')
            if config.get('scenario')=='retry-mp4':
                live.execute('INSERT INTO ZWAMEDIAITEM VALUES (3,1,?,?)',
                             ('Media/invented-video.mp4','INVENTED_PRIVATE_KEY'))
            if config.get('scenario') in ('large-chat','unsafe-paths'):
                live.executemany('INSERT INTO ZWAMEDIAITEM VALUES (?,1,?,?)',
                    ((i,'Media/probe-absent.png','INVENTED_PRIVATE_KEY') for i in range(3,10006)))
                live.execute("UPDATE ZWAMEDIAITEM SET ZMEDIALOCALPATH='Media/probe-present.png' WHERE Z_PK=10005")
                if config.get('scenario')=='unsafe-paths':
                    live.executemany('UPDATE ZWAMEDIAITEM SET ZMEDIALOCALPATH=? WHERE Z_PK=?',
                        [(value,i) for i,value in enumerate((
                            '../INVENTED_PRIVATE.png','/private/tmp/INVENTED_PRIVATE.png',
                            'Media//INVENTED_PRIVATE.png','Media/INVENTED_PRIVATE\x00.png',
                            b'Media/INVENTED_PRIVATE.png'),3)])
            live.execute("UPDATE ZWAMEDIAITEM SET ZMEDIALOCALPATH='Media/probe-present.png' WHERE Z_PK=1");live.commit()
            family={suffix:Path(str(chat)+suffix).read_bytes() for suffix in ('','-wal','-shm')}
        for suffix,data in family.items():
            relative='ChatStorage.sqlite'+suffix
            fid=hashlib.sha1((domain+'-'+relative).encode()).hexdigest()
            metadata=plistlib.loads(db.execute("SELECT file FROM Files WHERE relativePath='ChatStorage.sqlite'").fetchone()[0])
            metadata['$objects'][1]['Size']=len(data)
            db.execute('DELETE FROM Files WHERE domain=? AND relativePath=?',(domain,relative))
            db.execute('INSERT INTO Files VALUES (?,?,?,?,?)',(fid,domain,relative,1,plistlib.dumps(metadata,fmt=plistlib.FMT_BINARY)))
            padding=16-len(data)%16
            result['fixture'][fid[:2]+'/'+fid]=base64.b64encode(AES.new(bytes([103])*32,AES.MODE_CBC,iv=bytes(16)).encrypt(data+bytes([padding])*padding)).decode()
        chat.unlink()
    db.execute("INSERT INTO Files SELECT ?,upper(domain),relativePath,flags,file FROM Files WHERE relativePath='ChatStorage.sqlite'",('0'*40,))
    scenario=config.get('scenario')
    if scenario=='retry-mp4':
        # Invented container signature, not a playable video fixture. The
        # explicit MP4 compatible brand lies beyond the old 32-byte read.
        brands=b'X002'*8+b'isommp42'
        body=b'X001'+bytes(4)+brands
        data=(len(body)+8).to_bytes(4,'big')+b'ftyp'+body+b'INVENTED_VIDEO_PAYLOAD'
        relative='Message/Media/invented-video.mp4'
        fid=hashlib.sha1((m.DOMAIN+'-'+relative).encode()).hexdigest()
        metadata=plistlib.loads(db.execute("SELECT file FROM Files WHERE relativePath='Message/Media/probe-present.png'").fetchone()[0])
        metadata['$objects'][1]['Size']=len(data)
        db.execute('INSERT INTO Files VALUES (?,?,?,?,?)',(fid,m.DOMAIN,relative,1,plistlib.dumps(metadata,fmt=plistlib.FMT_BINARY)))
        padding=16-len(data)%16
        result['fixture'][fid[:2]+'/'+fid]=base64.b64encode(AES.new(bytes([103])*32,AES.MODE_CBC,iv=bytes(16)).encrypt(data+bytes([padding])*padding)).decode()
    if scenario and scenario not in ('large-chat','unsafe-paths','retry-mp4'):
        relative=('ChatStorage.sqlite-wal' if scenario=='sidecar-size' else
                  'Message/Media/probe-present.png' if scenario=='media-size' else 'ChatStorage.sqlite')
        fid,raw=db.execute('SELECT fileID,file FROM Files WHERE domain=? AND relativePath=?',(m.DOMAIN,relative)).fetchone()
        metadata=plistlib.loads(raw)
        if scenario in ('size-smaller','size-larger','sidecar-size','media-size'):
            metadata['$objects'][1]['Size']+=(-4096 if scenario=='size-smaller' else 4096)
        elif scenario in ('bad-padding','zero-padding','corrupt-sqlite'):
            path=fid[:2]+'/'+fid
            content=bytearray(AES.new(bytes([103])*32,AES.MODE_CBC,iv=bytes(16)).decrypt(base64.b64decode(result['fixture'][path])))
            if scenario=='bad-padding':content[-2]=0  # final byte still claims 16
            elif scenario=='zero-padding':content[-1]=0
            else:content[:16]=b'NOT A SQLITE DB!'
            result['fixture'][path]=base64.b64encode(AES.new(bytes([103])*32,AES.MODE_CBC,iv=bytes(16)).encrypt(bytes(content))).decode()
        else:raise ValueError('UNKNOWN_SYNTHETIC_SCENARIO')
        db.execute('UPDATE Files SET file=? WHERE domain=? AND relativePath=?',
                   (plistlib.dumps(metadata,fmt=plistlib.FMT_BINARY),m.DOMAIN,relative))
result['fixture']['Manifest.db']=base64.b64encode(AES.new(key,AES.MODE_CBC,iv=bytes(16)).encrypt(plain.read_bytes())).decode()
plain.unlink()
print(json.dumps(result))
