"""Build a local ad-hoc signed PhotoKit reader. No publication or library access."""
from pathlib import Path
import os
import plistlib
import subprocess
import sys
import tempfile


def build(destination):
    os.umask(0o077)
    destination.mkdir(mode=0o700,parents=True,exist_ok=False)
    contents=destination/'Contents';(contents/'MacOS').mkdir(parents=True)
    executable=contents/'MacOS/WamediaPhotosCompare'
    with tempfile.TemporaryDirectory(prefix='wamedia-swift-',dir='/private/tmp') as cache:
        subprocess.run(['xcrun','swiftc','-swift-version','5','-O','-module-cache-path',cache,
                        str(Path(__file__).with_name('PhotosCore.swift')),str(Path(__file__).with_name('Compare.swift')),'-o',str(executable)],check=True)
    plist={'CFBundleIdentifier':'local.wamedia.photoscompare','CFBundleName':'Wamedia Photos Compare',
           'CFBundleDisplayName':'Wamedia Photos Compare','CFBundleExecutable':executable.name,
           'CFBundlePackageType':'APPL','CFBundleVersion':'1','CFBundleShortVersionString':'0.1',
           'NSPhotoLibraryUsageDescription':'Compara fitxers amb Fotos en només lectura. No importa, modifica ni esborra elements i no activa descàrregues d’iCloud.'}
    (contents/'Info.plist').write_bytes(plistlib.dumps(plist))
    subprocess.run(['/usr/bin/codesign','--force','--sign','-',str(destination)],check=True)
    subprocess.run([str(executable),'--self-test'],check=True)


if __name__=='__main__':build(Path(sys.argv[1]))
