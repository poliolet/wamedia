"""Provision a public pinned Gemma model separately from the Qwen model."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import urllib.request


def main(root):
    os.umask(0o077)
    expected=json.loads(Path(__file__).with_name('model-gemma3-manifest.json').read_text())
    destination=root/'models/gemma3';model=destination/'model'
    model.mkdir(parents=True,exist_ok=True)
    for name,record in expected['files'].items():
        if Path(name).name!=name or name in ('.','..'):raise ValueError('INVALID_MODEL_MANIFEST')
        path=model/name
        if path.is_symlink():raise ValueError('UNSAFE_MODEL_FILE')
        if path.is_file():
            with path.open('rb') as f:sha=hashlib.file_digest(f,'sha256').hexdigest()
            if sha==record['sha256'] and path.stat().st_size==record['size']:continue
            raise ValueError('EXISTING_MODEL_CHANGED')
        temporary=model/(name+'.part')
        with temporary.open('xb') as out:
            with urllib.request.urlopen(f"https://huggingface.co/{expected['model']}/resolve/{expected['revision']}/{name}",timeout=180) as response:
                h=hashlib.sha256();size=0
                while block:=response.read(4*1024**2):
                    size+=len(block)
                    if size>record['size']:raise ValueError('MODEL_SIZE_MISMATCH')
                    out.write(block);h.update(block)
            out.flush();os.fsync(out.fileno())
        if size!=record['size'] or h.hexdigest()!=record['sha256']:raise ValueError('MODEL_HASH_MISMATCH')
        os.link(temporary,path);temporary.unlink()
    lock=destination/'model-lock.json'
    if lock.exists():
        if json.loads(lock.read_text())!=expected:raise ValueError('MODEL_LOCK_CHANGED')
    else:
        with lock.open('x') as out:json.dump(expected,out,indent=2)
    print(json.dumps(dict(state='model_verified',model=expected['model'],files=len(expected['files']))))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('root',type=Path);main(p.parse_args().root)
