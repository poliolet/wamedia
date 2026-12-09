"""Download a pinned public visual model; never reads personal archives."""
import argparse,hashlib,json,os,urllib.request
from pathlib import Path
MODEL='mlx-community/Qwen3.5-4B-MLX-4bit'
REVISION='32f3e8ecf65426fc3306969496342d504bfa13f3'
FILES={'README.md','chat_template.jinja','config.json','model.safetensors','model.safetensors.index.json','preprocessor_config.json','processor_config.json','tokenizer.json','tokenizer_config.json','video_preprocessor_config.json','vocab.json'}
def main(root):
 os.umask(0o077);root.mkdir(parents=True,exist_ok=True);model=root/'model';model.mkdir(exist_ok=True)
 with urllib.request.urlopen(f'https://huggingface.co/api/models/{MODEL}/revision/{REVISION}?blobs=true',timeout=60) as r:meta=json.load(r)
 assert meta['sha']==REVISION
 manifest={}
 for entry in meta['siblings']:
  name=entry['rfilename']
  if name not in FILES:continue
  target=model/name;temporary=model/(name+'.part');lfs=entry.get('lfs');expected=(lfs or {}).get('sha256')
  cached=None
  if target.exists() and expected:
   with target.open('rb') as f:cached=hashlib.file_digest(f,'sha256').hexdigest()
  if cached==expected and expected:
   print(json.dumps(dict(file=name,state='already_verified')),flush=True)
  else:
   print(json.dumps(dict(file=name,state='downloading')),flush=True)
   with urllib.request.urlopen(f'https://huggingface.co/{MODEL}/resolve/{REVISION}/{name}',timeout=180) as response,temporary.open('wb') as out:
    h=hashlib.sha256();count=0;report=0
    while data:=response.read(4*1024**2):
     out.write(data);h.update(data);count+=len(data)
     if count-report>=256*1024**2:print(json.dumps(dict(file=name,downloaded_mib=count//1024**2)),flush=True);report=count
    out.flush();os.fsync(out.fileno())
   if expected and h.hexdigest()!=expected:raise ValueError('MODEL_HASH_MISMATCH')
   if entry.get('size') is not None and count!=entry['size']:raise ValueError('MODEL_SIZE_MISMATCH')
   if not lfs and entry.get('blobId'):
    content=temporary.read_bytes()
    if hashlib.sha1(b'blob '+str(len(content)).encode()+b'\0'+content).hexdigest()!=entry['blobId']:raise ValueError('MODEL_GIT_BLOB_MISMATCH')
   temporary.rename(target)
  with target.open('rb') as f:sha=hashlib.file_digest(f,'sha256').hexdigest()
  manifest[name]=dict(sha256=sha,size=target.stat().st_size)
 assert set(manifest)==FILES
 config=json.loads((model/'config.json').read_text());assert config['model_type']=='qwen3_5' and 'vision_config' in config
 (root/'model-lock.json').write_text(json.dumps(dict(model=MODEL,revision=REVISION,files=manifest),indent=2))
 print(json.dumps(dict(state='model_verified',files=len(manifest),total_bytes=sum(i['size'] for i in manifest.values()))),flush=True)
if __name__=='__main__':
 parser=argparse.ArgumentParser();parser.add_argument('root',type=Path);main(parser.parse_args().root)
