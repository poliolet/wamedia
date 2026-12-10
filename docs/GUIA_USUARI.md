# Wamedia · Manual d’ús

**Conserva els records importants de WhatsApp, evita còpies exactes repetides i comprova on els has guardat.**

Guia de la versió **0.18**, revisada el 10 de desembre de 2026. Els noms en negreta són controls de l’app. Les il·lustracions són esquemes explicatius, no captures d’una biblioteca personal ni resultats d’una execució.

Wamedia prepara la conservació dels fitxers abans d’alliberar espai a l’iPhone. **Encara no esborra res de WhatsApp.** L’última etapa, la neteja al telèfon, és manual i requereix comprovar primer les còpies i les incidències.

![Recorregut: extraure, comparar, triar i guardar amb verificació. La neteja a WhatsApp és posterior i manual.](images/recorregut.svg)

## Idioma de l’app

Prem el botó del **engranatge** o **Wamedia → Configuració…** (⌘,) i tria **Idioma del sistema**, **Català**, **Español** o **English**. Es recorda l’elecció i la finestra s’actualitza en aplicar-la. Acaba o pausa les operacions i tanca els visors abans de canviar-lo. Les decisions, els grups, les cues i els comprovants es mantenen. Les tecles C/N/D no canvien.

Els informes també tenen selector d’idioma. Les dades tècniques i els continguts originals no es tradueixen ni es reescriuen. Els diàlegs de macOS poden seguir l’idioma del sistema. [Guia en castellà](GUIA_USUARIO_ES.md) · [English guide](USER_GUIDE_EN.md).

## Índex

- [Començar pel punt on estàs](#inici)
- [Preparar la còpia i extraure els fitxers](#extraccio)
- [Saber què ja tens a Fotos i a iCloud](#comparacio)
- [Triar què vols conservar](#seleccio)
- [Revisar ràpidament amb el teclat](#revisio-rapida)
- [Guardar el progrés i treballar per sessions](#progres)
- [Agrupar duplicats i triar quina versió conservar](#duplicats)
- [Guardar la selecció a Fotos](#guardar-fotos)
- [Guardar en una carpeta](#guardar-carpeta)
- [Entendre les verificacions i els comprovants](#verificacio)
- [IA local opcional](#ia)
- [Preparar l’alliberament d’espai a l’iPhone](#espai)
- [Resoldre problemes](#problemes)
- [Privacitat, dades locals i actualitzacions](#privacitat)
- [Glossari i documentació tècnica](#glossari)

<a id="inici"></a>
## Començar pel punt on estàs

**Ja tens l’arxiu i una comparació acabada?** No cal tornar a extraure ni introduir la contrasenya per continuar revisant:

1. Obri Wamedia i selecciona el teu arxiu en el selector superior.
2. Entra en **1. Triar fotos** per revisar fitxers sense còpia exacta comprovada a Fotos. Si tens una sessió començada, prem **Continuar**.
3. Decideix **Conservar**, **No conservar** o **Dubte**. Pots revisar una estona i parar.
4. Entra en **2. Revisar selecció** per comprovar què vols guardar.
5. Prem **3. Guardar a Fotos…**, comprova duplicats, revisa el pla i confirma **Importar i verificar**.
6. Revisa **Còpies guardades** i comprova una mostra en Fotos. Després pots seguir amb **Continuar**.

**És la primera vegada?** Comença per [l’extracció](#extraccio). Si ja tens un arxiu però no una comparació, ves directament a [Comparar amb Fotos](#comparacio).

**No cal acabar tota la galeria abans de guardar.** Pots conservar records en diverses sessions; el guardat a Fotos exclou per defecte els seleccionats que ja tenen un comprovant verificat a Fotos. La selecció no es buida després de guardar.

### Què necessites

- Una instal·lació de Wamedia preparada per al teu Mac. La 0.12 és una versió de desenvolupament local; encara no hi ha un instal·lador públic universal. Descarregar el codi no equival a tindre l’app instal·lada. Per compilar, consulta la [guia tècnica](../macos/README.md#offline-developer-build-and-tests).
- Per extraure: una còpia **local, completada i xifrada** de Finder i la seua contrasenya.
- Espai al Mac per a la còpia, els fitxers extrets i el treball temporal. El requisit inicial de 4 GiB lliures no significa que tota l’extracció càpia en 4 GiB; revisa el pla i l’espai de destinació.
- Per comparar amb Fotos: permís complet a Fotos. Si alguns originals són només a iCloud, connexió i autorització expressa per llegir-los.
- Per conservar en una carpeta: una destinació accessible amb espai suficient.

<a id="extraccio"></a>
## 1. Preparar la còpia i extraure els fitxers

### Crear la còpia amb Finder

Connecta l’iPhone al Mac, selecciona’l en Finder, accepta la confiança si es demana, activa el xifrat de la còpia local i inicia la còpia. Guarda la contrasenya de manera segura i espera que Finder confirme que ha acabat. Apple explica el procés i com comprovar l’última còpia en [Fer una còpia amb el Mac](https://support.apple.com/en-us/108796).

La contrasenya de la còpia no té per què coincidir amb el codi de l’iPhone ni amb la contrasenya del compte d’Apple. Introdueix-la només en el camp local de Wamedia; no l’envies en missatges o captures.

### Seleccionar la carpeta correcta

1. En Wamedia, tria **Nou arxiu** i entra en **Extraure de WhatsApp**.
2. Prem **Triar còpia de Finder…**.
3. Si no trobes la carpeta, en el selector prem **⌘⇧G** i introdueix:

   ```text
   ~/Library/Application Support/MobileSync/Backup/
   ```

4. Dins de `Backup`, selecciona **la carpeta de la còpia concreta que conté `Manifest.db`**. No tries la carpeta pare `Backup` ni el fitxer `Manifest.db` per separat.
5. Introdueix la contrasenya i prem **Llegir còpia / reprendre**.

Wamedia llig la font sense modificar-la. Desxifra temporalment el manifest i la família de bases de WhatsApp per localitzar adjunts; no exporta converses. La contrasenya no es desa.

### Inventari, pla i exportació

L’inventari compta referències d’adjunts, incloses les que no es poden exportar. Tria un lot menut per a la primera prova, o tots els pendents quan estigues preparat. Prem **Preparar exportació**, revisa el nombre i l’espai previst, i confirma **Exportar i verificar**.

Els fitxers s’extrauen amb els bytes de la còpia, sense recomprimir-los, i cada exportació es verifica. El mateix contingut exacte es guarda una sola vegada, encara que aparega en diverses referències de WhatsApp.

| Resultat | Què significa i què fer |
| --- | --- |
| Verificat | Hi ha una exportació local que ha passat les comprovacions. Ja es pot revisar. |
| Pendent | Encara falta processar-lo. Continua amb el mateix arxiu. |
| Error | L’intent ha fallat. Revisa el codi abans de reintentar pendents i errors. |
| Ometut / absent / fora d’abast | No s’ha exportat. Pot faltar a la còpia, ser un format exclòs, una miniatura o una ruta no admissible. Consulta el detall. |

**Zero pendents no implica que tingues tot el WhatsApp.** La còpia és una fotografia d’un moment concret i pot no contindre alguns originals. Aquesta versió cobreix fotos, vídeos i GIF compatibles; no tots els documents, notes de veu o altres tipus d’adjunt. El límit actual és 8 GiB per fitxer; els més grans queden exclosos explícitament.

Pots prémer **Pausar**. Per reprendre, obri el mateix arxiu, selecciona **la mateixa còpia sense canvis** i torna a introduir-ne la contrasenya. Wamedia comprova els fitxers ja verificats abans de continuar. No crees un arxiu nou per reprendre un lot interromput.

**Comprovació inicial útil:** obri una foto i un vídeo extrets, reprodueix el vídeo fins al final i comprova el so si en té. Això complementa la verificació dels bytes.

<a id="comparacio"></a>
## 2. Saber què ja tens a Fotos i a iCloud

### Fer la comparació

1. Selecciona l’arxiu i prem **Comparar amb Fotos**.
2. Si vols comprovar originals que només estan a iCloud, activa **Incloure originals d’iCloud (permetre descàrregues)**. Està desactivat per defecte.
3. Prem **Comparar en només lectura**.
4. Concedeix l’accés complet a Fotos si macOS el demana. Espera el resultat i consulta la cobertura en **Informe detallat**.

Aquesta operació no importa ni esborra elements. Si has autoritzat iCloud, Fotos pot descarregar originals i ocupar espai local per poder llegir-los. El permís de descàrrega és per a aquesta comprovació; no activa totes les operacions futures.

### Donar accés complet a Fotos

En **Configuració del Sistema → Privacitat i seguretat → Fotos**, busca Wamedia i permet l’accés complet quan el sistema oferisca aquesta opció. L’accés a només algunes fotos, o només per afegir-ne, no permet una comprovació completa. Si Wamedia no apareix, inicia **Comparar amb Fotos** perquè l’app faça la petició. Després del canvi, fes una comparació nova; l’informe antic no s’actualitza sol. Vegeu [Controlar l’accés a les fotos al Mac](https://support.apple.com/en-gb/guide/mac-help/mchl244f2895/mac) d’Apple.

### Interpretar les tres situacions

| Vista / estat | Què pots concloure |
| --- | --- |
| **Ja són a Fotos** | S’ha llegit una còpia amb la mateixa mida i el mateix contingut complet. |
| **1. Triar fotos** / **Absència exacta comprovada** | No s’ha trobat una còpia exacta dins dels recursos que la comprovació ha pogut cobrir. Pot existir una versió editada o recomprimida. |
| **Pendents de comprovar** | No hi ha prou evidència per decidir. Pot ser un original d’iCloud inaccessible, un permís insuficient, un error de lectura o un canvi de biblioteca. |

**Sense coincidència trobada** inclou tant absències exactes comprovades com casos pendents. És útil per explorar, però no certifica que tots falten a Fotos.

Si **1. Triar fotos** està buit i hi ha pendents, no significa que ja ho tingues tot. Consulta l’informe, revisa el permís i repeteix la comparació amb originals d’iCloud si els necessites. Evita editar o importar a Fotos durant la passada; un canvi detectat pot impedir concloure absències.

La comparació cobreix la biblioteca sincronitzada que Fotos exposa a l’app en aquell moment. No és una cerca global de tot el compte d’iCloud, d’altres biblioteques o de col·leccions inaccessibles. El nom del fitxer, la miniatura o el fet de tindre’l en el núvol no proven que els bytes siguen iguals.

<a id="seleccio"></a>
## 3. Triar què vols conservar

En la galeria, fes clic en una miniatura per veure’n el detall; doble clic o **Veure** obri la previsualització. **Mostrar al Finder** revela l’exportació local. El nom amigable de la galeria no canvia el contingut del fitxer.

El punt de llibre o **Conservar** serveix per preparar el guardat. Per revisar amb tres decisions explícites, utilitza la revisió ràpida:

| Decisió | Efecte |
| --- | --- |
| **Conservar** | Inclou el fitxer en la selecció que vols guardar. Encara no l’ha copiat a Fotos. |
| **No conservar** | El marca com a revisat i descartat per a la selecció. No esborra l’exportació, ni res de WhatsApp o Fotos. |
| **Dubte** | El deixa en una llista pròpia per tornar-hi després. No s’importa com a seleccionat. |
| **Pendent** | Encara no hi ha una decisió explícita. |

**2. Revisar selecció** mostra els seleccionats. Les vistes **Dubte**, **No conservar** i **Pendents de revisar** permeten tornar a cada grup. **Pendents de revisar** parla de les teues decisions; **Pendents de comprovar** parla de la comparació amb Fotos. Són coses diferents.

La cerca i els filtres ajuden a navegar, però no esborren marques. **Guardar** treballa amb la selecció completa de l’arxiu, no només amb les miniatures visibles després de filtrar. Revisa sempre el pla abans de confirmar.

<a id="revisio-rapida"></a>
## 4. Revisar ràpidament amb el teclat

Obri la vista que vols revisar i prem **Revisió ràpida**. Veuràs un element gran cada vegada. En una vista ordinària, la nova cua inclou els pendents de revisar; si entres expressament en selecció, dubtes, descartats o suggeriments, pots tornar a revisar decisions.

![Targeta de tecles: C conserva, N no conserva, D dubte; fletxes naveguen, Cmd-Z desfà i Esc torna a la galeria.](images/tecles.svg)

| Tecla / botó | Acció |
| --- | --- |
| **C** | Conservar i avançar després de desar la decisió. |
| **N** | No conservar i avançar després de desar la decisió. |
| **D** | Dubte i avançar després de desar la decisió. |
| **← / →** | Navegar sense prendre una decisió nova. |
| **⌘Z** / **Desfer** | Desfer l’última acció de revisió; no elimina una còpia guardada. |
| **Espai** | Controlar la previsualització/reproducció del vídeo en el visor. |
| **Esc** / **Galeria** | Tornar a la galeria. |
| **Veure còpies** | Inspeccionar les variants si l’element pertany a un grup de duplicats. |

Per reprendre el punt anterior, usa **Continuar**. **Revisió ràpida** crea una cua nova a partir de la vista actual; **Continuar** recupera la sessió existent. Canviar de filtre o rebre suggeriments d’IA no reordena la cua que ja estàs revisant.

Si et costa decidir, prem **D** i continua. Si passes amb la fletxa, l’element continua pendent; haver-lo vist no equival a haver-lo descartat.

<a id="progres"></a>
## 5. Guardar el progrés i treballar per sessions

Les decisions, la cua, la posició i l’historial de desfer es guarden localment. La revisió ràpida avança després de confirmar el desament de la decisió. No cal importar per guardar el progrés.

Una sessió pràctica pot ser:

1. **Continuar** i revisar durant una estona amb C/N/D.
2. **Esc → 2. Revisar selecció**.
3. Guardar a Fotos els seleccionats encara sense comprovant, o guardar-los en una carpeta.
4. Comprovar el resultat i tornar a **Continuar**, ara o un altre dia.

No cal desmarcar els que acabes de guardar. La marca explica què vols conservar; el comprovant explica què s’ha copiat i verificat. Si canvies després a **No conservar**, la còpia ja guardada roman al seu lloc.

### «Revisat fins ací…»

És útil si ja has revisat visualment un tram sencer de la galeria i només has marcat els que vols conservar:

1. Situa’t en la vista i ordre que has revisat; comprova també el filtre i la cerca.
2. Selecciona l’últim element del tram realment revisat.
3. Prem **Revisat fins ací…** i llig el primer element, l’últim i el recompte del diàleg.
4. Confirma només si tot el tram és correcte. Els pendents d’eixe interval passen a **No conservar**; les decisions **Conservar** i **Dubte** es mantenen. Pots desfer el lot.

L’app no dedueix automàticament que tot allò anterior a l’última foto conservada està revisat. Això podria descartar records que t’has saltat.

### Parar i reprendre operacions

Per a una extracció, comparació o guardat, usa **Pausar** i espera que s’ature. En un guardat a Fotos, una transacció ja iniciada pot haver d’acabar abans de la pausa. El següent intent comprovarà què ha passat; no pressuposa que tot s’ha cancel·lat.

Tancar normalment l’app conserva el progrés local; no és una còpia de seguretat contra la pèrdua del disc. Evita executar versions antigues sobre dades migrades o moure les carpetes internes mentre l’app treballa.

<a id="duplicats"></a>
## 6. Agrupar duplicats i triar quina versió conservar

Hi ha dues funcions diferents:

- **Duplicats exactes:** l’extracció ja guarda una sola còpia de bytes idèntics. La comparació amb Fotos i el guardat també comproven contingut exacte.
- **Variants visuals:** **Buscar duplicats…** proposa fotos semblants que poden ser la mateixa imatge a una altra resolució o compressió. Necessiten confirmació humana.

### Iniciar la cerca i confirmar grups

1. Si estàs en revisió ràpida, prem **Esc** per tornar a la galeria.
2. Prem **Buscar duplicats…** i confirma la cerca local. Pots pausar-la; una passada posterior reutilitza el treball desat.
3. Obri **Veure grups** i compara totes les variants del grup. **Criteri…** explica com es proposen.
4. Si tenen el mateix contingut, prem **Són la mateixa imatge · Agrupar**. Si són fotos diferents, retalls, edicions o tens dubtes, usa **Mantindre separades** o deixa el grup pendent de decisió.
5. En galeria i revisió ràpida veuràs **una sola representant per grup confirmat**, amb el recompte de còpies i **Veure còpies**.

Després de **Són la mateixa imatge · Agrupar**, **Grup confirmat · Següent** o **Mantindre separades**, la finestra avança al següent grup només quan s’ha guardat la decisió. Si falla, es queda en el mateix grup. En l’últim mostra que has arribat al final; **← Grup anterior** permet tornar enrere. No cal prémer també «Grup següent».

### Triar una altra versió per conservar

1. En **Veure grups**, fes **un clic sobre la foto que prefereixes**. L’estrela es mou a eixa variant; pots ampliar-la amb doble clic.
2. Prem **Confirmar aquesta versió · Següent** per guardar l’elecció i confirmar el grup. La finestra avança després de guardar. La variant triada té prioritat encara que tinga menys resolució.
3. La galeria, la revisió ràpida i els nous plans de guardat utilitzen eixa variant. Si el grup encara no té decisió, marca’l **Conservar** en la revisió habitual; triar la variant no canvia les decisions anteriors ni resol conflictes.

Un clic només prepara el canvi: navegar a un altre grup o tancar sense confirmar el descarta. Pots canviar també un grup ja confirmat. L’elecció confirmada persisteix en reobrir i tornar a buscar duplicats. **Mantindre separades** no guarda la variant preparada. Les còpies i comprovants ja existents es mantenen; guardar una variant diferent requereix comprovar els seus propis bytes. La tria no importa ni esborra res.

### La mateixa foto està repartida entre dos grups

El detector és conservador: totes les parelles d’un grup han de superar el criteri, hi ha un límit de mida i una cerca nova no amplia grups confirmats. Per això dues versions de la mateixa escena poden quedar en grups diferents. No s’uneixen automàticament per una semblança parcial.

1. En un dels grups, prem **Comparar amb un altre grup…**.
2. Tria l’altre grup en el selector. El número correspon a la llista actual; pot canviar després de separar o unir grups.
3. Revisa les miniatures dels dos grups, identificades amb el seu número i resolució. Fes doble clic per ampliar qualsevol variant.
4. Només si totes són la mateixa imatge, confirma **Són la mateixa imatge · Unir grups**. **Cancel·lar** no canvia res.
5. Queda un únic grup confirmat amb la variant marcada amb ★. La unió parteix de la versió del grup actual; pots clicar-ne una altra abans de confirmar. Les decisions individuals, els comprovants i els fitxers es mantenen; qualsevol conflicte s’haurà de resoldre en **Dubte**. Després de guardar, continues al següent grup de la llista anterior que no haja quedat unit.

La unió manual admet fins a 100 variants, amb un límit addicional de mida de les dades de resposta. Si el supera, no es modifica cap grup. **Mantindre separades** sobre el grup unit separa totes les variants: no reconstrueix els dos subgrups anteriors ni desfà decisions posteriors. La unió no altera les coincidències exactes a Fotos ni elimina còpies ja guardades.

Per defecte, la representant és la de més píxels —amplària × altura—. **★ indica la versió que s’usarà si conserves el grup**, també quan l’has triada manualment. En empat es considera el costat curt i després un ordre estable. Més bytes no significa més resolució. Un fitxer ampliat artificialment pot tindre més píxels sense més detall: el detector no garanteix la millor qualitat fotogràfica.

### Què passa amb les seleccions que ja has fet

La cerca i la confirmació no reescriuen les decisions antigues. Si havies triat conservar una variant menuda i no hi ha conflicte, el guardat futur selecciona la representant del grup: la recomanada inicialment o la que hages triat manualment. Si hi ha decisions contradictòries dins del grup, apareix com a **Dubte/conflicte** i no es pot guardar fins que el resolgues.

En un grup confirmat, C/N/D aplica la decisió a tots els membres de manera conjunta. **Desfer** recupera les decisions anteriors. **Mantindre separades** desfà l’agrupació, però manté les decisions que hi haja en aquell moment; no desfà automàticament decisions posteriors.

Agrupar preserva la part ja visitada de la sessió ràpida i la posició; només redueix duplicats de la cua encara no visitada. Una còpia menuda ja guardada a Fotos no prova que la representant gran hi siga: aquesta haurà de passar la seua comprovació. Cap variant ni còpia anterior s’esborra.

### Límits de la cerca

Analitza fotos estàtiques compatibles, no vídeos ni animacions. Alguns formats, transparències, imatges massa menudes o grans i errors de lectura queden fora. El resum informa de les exclusions. **Zero grups no prova que no hi haja duplicats.** Les propostes no són identitat confirmada ni impliquen que una ràfega, un retall o una edició siguen prescindibles.

<a id="guardar-fotos"></a>
## 7. Guardar la selecció a Fotos

1. Entra en **2. Revisar selecció** i comprova les fotos que vols conservar. Resol els conflictes de grup abans de guardar.
2. Prem **3. Guardar a Fotos…**.
3. Deixa activat **Només seleccionats sense comprovant verificat a Fotos** per continuar guardant per sessions. Desactiva-ho només si vols tornar a verificar també els ja guardats.
4. Si cal, activa **Permetre descarregar originals d’iCloud per comprovar-los**. És una autorització nova per a aquest guardat, encara que l’hages activada en una comparació anterior.
5. Prem **Comprovar duplicats**. Encara no has confirmat la importació.
6. Llig **Revisa el pla per a Fotos**:

   | Categoria del pla | Què farà |
   | --- | --- |
   | Ja són a Fotos | Rellegir i verificar la còpia existent, sense tornar-la a importar. |
   | Sense còpia exacta en els recursos comprovats | Importar-la només després de confirmar. |
   | Pendents de comprovar o d’una importació interrompuda | No importar-los a cegues; queden sense resoldre. |

7. Confirma **Importar i verificar**. Si tot ja existeix, el botó serà **Verificar els existents**.
8. Espera el resum de còpies verificades i casos sense resoldre. Consulta **Còpies guardades** i obri una mostra en Fotos, també algun vídeo si n’has guardat.

Wamedia rellegeix el recurs de Fotos després de la importació i compara mida i contingut. Un missatge d’importació acceptada, per si sol, no és una verificació acabada.

Si hi ha un error després d’importar, **no esborres el registre ni reinicies amb un arxiu nou per forçar una altra importació**. Torna a preparar el guardat en el mateix arxiu: la comprovació intentarà reconciliar el resultat anterior. Si continua bloquejat, conserva el codi per al diagnòstic.

La prevenció de duplicats a Fotos és exacta. Una versió recomprimida, editada o amb altres bytes pot existir i no coincidir. L’agrupació visual de Wamedia compara variants dins de l’arxiu de WhatsApp; no fa una deduplicació visual de tota la biblioteca de Fotos.

<a id="guardar-carpeta"></a>
## 8. Guardar en una carpeta

1. Revisa la selecció i prem **Guardar en una carpeta…**.
2. Tria una carpeta de destinació; no selecciones la còpia de Finder ni la carpeta d’origen dels exports.
3. Wamedia busca dins de la carpeta i les subcarpetes còpies exactes, encara que tinguen un altre nom.
4. Revisa el destí, els fitxers nous, els existents i els bytes del pla.
5. Confirma **Guardar i verificar**.

Les còpies noves es guarden en una subcarpeta `Wamedia`. L’app no sobreescriu fitxers existents; rellegeix cada còpia i registra el resultat. En repetir el guardat, torna a comprovar i reutilitza coincidències exactes.

Pots triar un disc extern o una carpeta sincronitzada, però **verificat localment no significa pujat a iCloud ni còpia independent**. Una segona carpeta en el mateix disc no protegeix contra la pèrdua d’eixe disc. Un comprovant de carpeta tampoc no és un comprovant de Fotos.

<a id="verificacio"></a>
## 9. Entendre les verificacions i els comprovants

| Fet | Què acredita | Què no acredita |
| --- | --- | --- |
| **Conservar** | La teua decisió. | Que hi haja una còpia al destí. |
| Exportació verificada | El fitxer extret ha passat les comprovacions de l’arxiu. | Que tots els adjunts de WhatsApp estiguen disponibles. |
| Coincidència exacta a Fotos | Igualtat de mida i contingut del recurs llegit en la comparació. | Igualtat visual d’edicions o recompressions; presència en biblioteques no accessibles. |
| Comprovant de guardat verificat | La còpia de destinació s’ha rellegit i comprovat en la data indicada. | Que continue existint per sempre o que ja s’haja sincronitzat amb el núvol. |
| Foto visible / vídeo reproduïble | Comprovació humana del contingut i la reproducció. | Igualtat completa de bytes o còpia de tots els altres fitxers. |

**Còpies guardades** obri els **Comprovants de conservació**. Allí pots veure el resum de destins i operacions, també les incompletes. **Informe detallat** correspon a la comparació amb Fotos; no és el mateix que un comprovant d’importació.

Els comprovants són datats. Si has eliminat o canviat coses al destí, torna a verificar. Per a Fotos, desmarca l’opció que limita la preparació als seleccionats sense comprovant.

<a id="ia"></a>
## 10. IA local opcional: suggeriments, no decisions

Pots completar tot el procés sense IA. En aquesta versió és **experimental, desactivada per defecte i no validada per descartar records**. No sap què és important per a tu ni detecta reenviaments massius de manera fiable.

L’opció actual requereix Apple Silicon i un entorn MLX local ja revisat; encara no és una instal·lació automàtica general per a qualsevol Mac. Si no el tens, continua amb la revisió manual.

Amb un entorn compatible preparat:

1. **IA local…** permet seleccionar l’entorn revisat i activar la prova.
2. **Model…** mostra la descàrrega opcional de Qwen3.5-4B, la fitxa i llicència. Cal confirmar-la; els pesos no venen dins de l’app.
3. **Analitzar fins a 20** prepara un lot de la vista actual. Confirma **Analitzar localment**. La inferència no envia imatges a Internet.
4. Revisa **Suggeriments d’IA**. Si l’etiqueta visual és errònia, selecciona l’element i usa **Etiqueta incorrecta**. La decisió de conservar és independent.
5. Pots activar l’ocultació de suggeriments en la galeria per reduir soroll i desactivar-la per tornar-los a veure. No marca els ocults com a revisats ni canvia la cua ràpida en curs. Els conservats i dubtosos continuen visibles.
6. **Pausar IA** conserva els resultats acabats. Desactivar la IA no esborra les decisions humanes.

Només s’analitzen imatges estàtiques compatibles; vídeos, animacions i errors continuen disponibles per a revisió manual. Una etiqueta de possible meme no és una ordre de descartar o eliminar.

<a id="espai"></a>
## 11. Preparar l’alliberament d’espai a l’iPhone

**L’extracció i el guardat no alliberen espai de WhatsApp automàticament.** Wamedia no sincronitza «No conservar» amb una eliminació al telèfon i no ofereix encara una neteja selectiva des de l’app.

Abans de considerar una neteja manual:

- [ ] Has revisat els errors, els absents i les exclusions de l’extracció; no els has confós amb fitxers conservats.
- [ ] Has resolt els dubtes sobre records importants i els conflictes de duplicats.
- [ ] Allò que vols conservar té còpia verificada al destí triat, no només una marca.
- [ ] Has obert una mostra de les fotos i reproduït vídeos des del destí.
- [ ] Si depens d’iCloud, has comprovat la sincronització i l’accés des d’un altre dispositiu. Wamedia no certifica la pujada al servidor.
- [ ] Has considerat una còpia independent i conserves la còpia de Finder i l’arxiu mentre resols incidències.
- [ ] Has tingut en compte els missatges i adjunts nous rebuts després de la còpia: no formen part d’aquell arxiu.

Quan decidisques netejar, fes-ho manualment en la gestió d’emmagatzematge de WhatsApp i revisa la selecció al telèfon. L’ajuda oficial descriu l’accés des del perfil/configuració a **Emmagatzematge i dades → Gestionar emmagatzematge**, i també des d’un xat. Els noms poden variar segons idioma i versió. Vegeu [Com alliberar espai a WhatsApp](https://faq.whatsapp.com/5503646096388294/?cms_platform=iphone&locale=en_US).

Comença per un conjunt menut que reconegues. No interpretes «arxiu verificat» com una autorització per esborrar tot el WhatsApp. L’espai efectivament recuperat s’ha de comprovar al telèfon; el recompte de referències o bytes de l’arxiu no és una estimació exacta d’eixe espai.

<a id="problemes"></a>
## 12. Resoldre problemes sense perdre el progrés

**C i N no responen en revisió ràpida:** fes clic sobre la imatge i torna a provar, o usa els botons «Conservar» i «No conservar». En versions anteriors a 0.14, el focus en un text informatiu podia bloquejar les tecles. Des de 0.14 està corregit; les tecles continuen desactivades mentre escrius en un camp editable o hi ha un diàleg obert.

| Situació | Pas següent |
| --- | --- |
| «Triar fotos» està buit però sé que em falten fotos | Mira **Pendents de comprovar** i **Informe detallat**. Revisa accés complet, iCloud i cobertura; fes una comparació nova. |
| La mateixa foto apareix a Fotos però no coincideix | Pot ser editada, recomprimida o inaccessible. La coincidència és de bytes, no només visual. Revisa-la abans d’importar. |
| No sé on he deixat la revisió | Selecciona el mateix arxiu i prem **Continuar**, no una revisió nova. |
| He passat fotos amb les fletxes | Continuen pendents. Torna-hi o crea una nova revisió des de **Pendents de revisar** quan acabes la cua. |
| He pres una decisió equivocada | **⌘Z / Desfer**, o revisa expressament la vista de la decisió i canvia-la. Una còpia ja guardada no s’elimina. |
| Hi ha un grup amb decisions contradictòries | Entra en **Dubte**, mira les còpies i decideix C/N/D per al grup, o mantín-les separades. |
| La cerca de duplicats no troba una parella | Pot quedar fora del criteri o dels formats admesos. No força l’agrupació de casos incerts; consulta el resum. |
| No hi ha seleccionats pendents per guardar | Pot ser que tots tinguen comprovant a Fotos. Revisa **Còpies guardades**; desactiva «Només seleccionats…» si vols revalidar-los. |
| Importació interrompuda / `PHOTOS_IMPORT_UNVERIFIED` | Mantín l’arxiu i els registres. Prepara de nou el guardat per comprovar el resultat anterior; no forces una importació duplicada. |
| `PHOTOS_CHANGED_REPLAN` / `PHOTOS_RECHECK_FAILED` | Atura canvis externs a Fotos i prepara un pla nou. |
| `SELECT_BACKUP_FOLDER_CONTAINING_MANIFEST` | Entra dins de `Backup` i selecciona la carpeta que conté `Manifest.db`. |
| `RESUME_SOURCE_MISMATCH` | Tria la mateixa còpia original, sense canvis, per reprendre eixe arxiu. |
| `KEY_UNLOCK_FAILED` | Comprova localment la contrasenya de la còpia xifrada. No l’envies al suport. |
| `ARCHIVE_ALREADY_OPEN` | Hi ha un altre procés usant l’arxiu. Deixa acabar o pausa aquella operació; no l’obrigues en diversos llançadors. |
| `ARCHIVE_VERIFICATION_FAILED` | No continues amb eixe fitxer com si fora vàlid. Conserva el codi i investiga la integritat; no substituïsques exports manualment. |
| Falta espai | Pausa, comprova el destí i l’espai necessari. No esborres la còpia ni els fitxers verificats per intentar continuar. |
| Botons desactivats | Pot haver-hi una operació en curs, cap selecció o una comprovació pendent. Llig el missatge d’estat. |
| Un error es repeteix | Anota el codi, l’acció i la versió. No repetisques indefinidament contrasenya i llançador. |

Per demanar ajuda, comparteix només el codi i els passos necessaris. Retalla o oculta fotos, noms, rutes personals i identificadors abans de compartir captures. Mai inclogues contrasenyes, bases de dades o backups.

<a id="privacitat"></a>
## 13. Privacitat, dades locals i actualitzacions

La còpia de Finder i l’iPhone no es modifiquen durant l’extracció. Les exportacions, decisions, informes i comprovants es mantenen localment. **Carpeta d’arxiu** permet localitzar l’arxiu; no reanomenes ni reorganitzes els fitxers interns a mà mentre Wamedia els utilitza.

L’arxiu extret i les dades de revisió **no hereten el xifrat del backup**. Protegeix el Mac i el volum on els guardes. La neteja normal retira les bases temporals desxifrades; una fallada abrupta del sistema pot deixar temporals privats fins a reprendre. No hi ha una promesa d’esborrament segur en SSD.

L’extracció és local i sense xarxa. Les lectures d’originals d’iCloud i la descàrrega opcional del model són operacions de xarxa separades i explícites. Importar a Fotos és una escriptura de biblioteca amb confirmació pròpia; navegar, comparar, marcar o agrupar no importa ni elimina fotos.

Les decisions persisteixen entre sessions de l’app. Abans d’actualitzar una versió que migre dades, cal preservar una còpia consistent del progrés i verificar-la després. No instal·les una versió antiga sobre una base migrada. La còpia de migració en el mateix disc protegeix una actualització, però no la pèrdua del disc. El procés de còpia de seguretat/restauració completa encara no té un assistent d’usuari; no improvises moviments o còpies de bases actives.

<a id="glossari"></a>
## 14. Glossari i documentació tècnica

| Terme | Significat |
| --- | --- |
| Còpia de Finder | Font xifrada d’un moment concret de l’iPhone. |
| Arxiu de Wamedia | Exports locals, catàleg i dades associades a una extracció. |
| Referència | Una aparició d’un adjunt en la base de WhatsApp. Diverses poden apuntar al mateix contingut. |
| Fitxer únic | Contingut exacte exportat una sola vegada. |
| Grup confirmat | Variants que has revisat i acceptat com la mateixa imatge; se’n presenta la variant triada, amb màxima resolució com a proposta inicial. |
| SHA-256 | Empremta del contingut complet usada, juntament amb la mida, per comprovar igualtat de bytes. |
| Cobertura | Recursos de Fotos que la passada ha pogut comprovar; determina si pot concloure una absència exacta. |
| Comprovant | Registre local d’una operació de conservació i de la seua verificació en una data. |

Per a desenvolupament i manteniment:

- [README del projecte](../README.md): abast i estructura.
- [App nativa, compilació i proves](../macos/README.md): instal·lació de desenvolupament, arquitectura i comprovacions.
- [Contracte de revisió, IA i duplicats](../macos/REVIEW.md): persistència, agrupació i límits.
- [Motor i llançador de desenvolupament](../preview/README.md): operació tècnica; no necessari per a l’ús normal de l’app.
- [Comparació amb Fotos](../preview/photos/README.md): criteri exacte i cobertura.

Aquest manual descriu controls implementats en 0.12, no una garantia de compatibilitat amb qualsevol Mac ni una versió pública acabada. Les referències externes de Finder, permisos de Fotos i neteja de WhatsApp s’han consultat l’1 de desembre de 2026; la seua interfície pot canviar.
