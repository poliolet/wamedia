"""Pinned, offline image-only experimental worker; labels never imply retention."""
import importlib.metadata
import json
import os
from pathlib import Path
import re
import socket
import sys
import time
import warnings
sys.path.insert(0,str(Path(__file__).resolve().parent))
from common import atomic, digest, prediction
from worker import PROMPT

def main(model,work):
    with socket.socket() as sock:
        try:sock.bind(('127.0.0.1',0))
        except PermissionError:pass
        else:raise ValueError('NETWORK_SANDBOX_REQUIRED')
    canary=Path(os.environ['WAMEDIA_CANARY'])
    try:canary.read_bytes()
    except PermissionError:pass
    else:raise ValueError('READ_SANDBOX_REQUIRED')
    try:canary.write_text('forbidden')
    except PermissionError:pass
    else:raise ValueError('WRITE_SANDBOX_REQUIRED')
    code=Path(__file__).parent
    for name,version in re.findall(r'^([A-Za-z0-9_.-]+)==([^\s\\]+)',(code/'requirements.lock').read_text(),re.M):
        if importlib.metadata.version(name)!=version:raise ValueError('RUNTIME_VERSION_CHANGED')
    from PIL import Image,ImageOps
    Image.MAX_IMAGE_PIXELS=40_000_000
    warnings.simplefilter('error',Image.DecompressionBombWarning)
    import mlx.core as mx
    from mlx_vlm import load,generate
    from mlx_vlm.prompt_utils import apply_chat_template
    mx.set_memory_limit(6*1024**3);mx.set_cache_limit(128*1024**2)
    engine,processor=load(str(model),trust_remote_code=False)
    config=json.loads((model/'config.json').read_text());results={}
    for item in json.loads((work/'inputs.json').read_text()):
        source=work/item['image'];start=time.monotonic()
        if digest(source)!=item['image_sha256']:raise ValueError('INPUT_CHANGED')
        derivative=work/'preview.jpg'
        phase='AI_IMAGE_ERROR'
        try:
            with Image.open(source) as image:
                if getattr(image,'is_animated',False):
                    results[item['id']]=dict(state='unsupported',reason='animated');atomic(work/'results.json',results);continue
                image=ImageOps.exif_transpose(image);image.thumbnail((768,768));clean=image.convert('RGB');clean.info.clear();clean.save(derivative,quality=88)
            phase='AI_INFERENCE_ERROR'
            prompt=apply_chat_template(processor,config,PROMPT,num_images=1,enable_thinking=False)
            response=generate(engine,processor,prompt,image=[str(derivative)],max_tokens=180,temperature=0.0,verbose=False,enable_thinking=False)
            phase='AI_INVALID_MODEL_JSON'
            results[item['id']]=dict(state='complete',prediction=prediction(response.text.strip()),seconds=time.monotonic()-start,peak_metal_bytes=mx.get_peak_memory())
        except Exception:
            results[item['id']]=dict(state='error',reason=phase,seconds=time.monotonic()-start)
        finally:
            derivative.unlink(missing_ok=True);mx.clear_cache()
        atomic(work/'results.json',results)
if __name__=='__main__':main(Path(sys.argv[1]),Path(sys.argv[2]))
