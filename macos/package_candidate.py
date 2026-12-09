"""Package an already-built standalone app as a local-test DMG, never install it."""
import argparse
import json
from pathlib import Path
import plistlib
import shutil
import subprocess
import tempfile


def package(bundle, output):
    if output.exists() or output.is_symlink():raise ValueError('OUTPUT_ALREADY_EXISTS')
    resources=bundle/'Contents/Resources'
    if json.loads((resources/'runtime-config.json').read_text()).get('mode')!='bundled':
        raise ValueError('PORTABLE_BUNDLE_REQUIRED')
    subprocess.run(['/usr/bin/codesign','--verify','--deep','--strict',str(bundle)],check=True)
    version=plistlib.loads((bundle/'Contents/Info.plist').read_bytes())['CFBundleShortVersionString']
    with tempfile.TemporaryDirectory(prefix='wamedia-dmg-',dir='/private/tmp') as folder:
        stage=Path(folder)
        shutil.copytree(bundle,stage/'Wamedia.app',symlinks=True)
        (stage/'LLEGIR ABANS.txt').write_text('''Wamedia — candidat local per a Apple silicon

1. Acaba qualsevol operació i tanca la versió anterior de Wamedia.
2. Obri Wamedia.app d’aquesta imatge de disc per provar-la.
3. La teua selecció i els arxius existents continuen a Application Support.
   No s’importa ni s’esborra res automàticament.
4. No òbrigues dues versions sobre el mateix arxiu. No s’ha substituït
   l’app anterior; pots tornar-hi després de tancar aquest candidat.

El motor Python està inclòs. No cal instal·lar Python ni Homebrew.
Aquesta prova no inclou l’entorn opcional d’IA ni models.

Signatura ad hoc de desenvolupament: encara sense Developer ID ni
notarització. No és la distribució pública definitiva. No desactives
Gatekeeper ni altres proteccions si macOS la bloqueja; comunica el missatge.

Idioma / Language: Català, Español, English.
Canvia'l amb el globus o Wamedia → Idioma / Language… (⌘,).

Candidato local de prueba; todavía sin firma Developer ID ni notarización.
Cierra cualquier versión anterior antes de abrir esta copia. Los archivos,
selecciones y comprobantes siguen en Application Support. Python está incluido;
la IA opcional y sus modelos van aparte. No se importa, borra ni instala nada
automáticamente. Usa el globo o Wamedia → Idioma / Language… para elegir Español.

Local test candidate; not yet Developer ID signed or notarized.
Quit any earlier Wamedia instance before opening this copy. Existing
archives and review decisions remain in Application Support. Python is
included; optional AI runtime/models are separate. No automatic import,
deletion or installation is performed. Use the globe button or
Wamedia → Idioma / Language… to choose English.
''')
        subprocess.run(['/usr/bin/hdiutil','create','-volname','Wamedia '+version+' Local Test',
                        '-srcfolder',str(stage),'-format','UDZO',str(output)],check=True)
    subprocess.run(['/usr/bin/hdiutil','verify',str(output)],check=True)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('bundle',type=Path);p.add_argument('output',type=Path)
    a=p.parse_args();package(a.bundle.resolve(),a.output.absolute())
