import AppKit
import Photos
import CryptoKit

extension AppController {
    func loadChoices() {
        guard let selected = selected, !busy else { return }; keepRows = []
        launch(["operation":"preservation_load","archive":selected],state:"choices")
    }
    func chooseKeep(_ relative: String,_ keep: Bool) {
        guard !busy, let selected = selected else { return }
        keepRows=[]
        launch(["operation":"preservation_select","archive":selected,"relative":relative,"keep":keep],state:"selection")
    }
    @objc func saveFolder() {
        guard !busy, let selected = selected else { return }
        let picker = NSOpenPanel(); picker.canChooseDirectories = true; picker.canChooseFiles = false; picker.allowsMultipleSelection = false
        picker.message = "Tria on vols conservar la selecció. Comprovarem duplicats dins d’aquesta carpeta; no sobreescriurem cap fitxer."
        picker.beginSheetModal(for:window) { response in
            guard response == .OK, let url = picker.url else { return }
            self.status.stringValue = "Verificant la selecció i buscant còpies idèntiques al destí…"
            self.launch(["operation":"preservation_plan_folder","archive":selected,"destination":url.resolvingSymlinksInPath().path],state:"save-plan")
        }
    }
    func confirmFolderPlan(_ plan: [String:Any]) {
        guard let selected = selected, let id = plan["id"] as? String else { return }
        let alert = NSAlert(); alert.messageText = "Guardar la selecció en aquesta carpeta?"
        let bytes = (plan["bytes"] as? NSNumber)?.int64Value ?? 0
        alert.informativeText = "\(plan["destination"] ?? "")\n\n\(plan["new_files"] ?? 0) còpies noves · \(plan["existing"] ?? 0) ja existents. Espai: \(ByteCountFormatter.string(fromByteCount:bytes,countStyle:.file)).\n\nRellegirem cada còpia per verificar-ne la mida i el contingut. No s’esborra ni se sobreescriu res."
        alert.addButton(withTitle:"Guardar i verificar"); alert.addButton(withTitle:"Cancel·lar")
        if alert.runModal() == .alertFirstButtonReturn {
            launch(["operation":"preservation_execute_folder","archive":selected,"plan_id":id,"confirm":true],state:"saving-folder")
        } else { status.stringValue = "Pla cancel·lat. La selecció es conserva; no s’ha escrit al destí." }
    }
    @objc func showReceipts() {
        guard let selected = selected else { return }
        launch(["operation":"preservation_receipts","archive":selected],state:"receipts")
    }
    func presentReceipts(_ data: [String:Any]) {
        let entries = data["receipts"] as? [[String:Any]] ?? []
        let alert = NSAlert(); alert.messageText = "Comprovants de conservació"
        alert.informativeText = entries.isEmpty ? "Encara no hi ha cap guardat verificat per a aquest arxiu." : entries.map { "\($0["kind"] as? String == "photos" ? "Fotos" : "Carpeta"): \($0["verified"] ?? 0) / \($0["total"] ?? 0) verificats" }.joined(separator:"\n")+"\n\nSón comprovants del moment del guardat. Una nova operació tornarà a comprovar el destí. No acrediten una còpia independent ni autoritzen esborrar originals."
        alert.addButton(withTitle:"Tancar"); alert.addButton(withTitle:"Mostrar registres locals")
        if alert.runModal() == .alertSecondButtonReturn, let path = data["path"] as? String { NSWorkspace.shared.open(URL(fileURLWithPath:path)) }
    }
    @objc func savePhotos() {
        guard !busy, let selected = selected else { return }
        let alert = NSAlert(); alert.messageText = "Comprovar la selecció amb Fotos"
        alert.informativeText = "Buscarem còpies exactes a la biblioteca accessible de Fotos abans d’oferir una importació. Sense accés a tots els originals, els casos no confirmats quedaran bloquejats. Els comprovants són datats: desmarca l’opció de pendents si vols tornar a verificar els ja guardats.\n\nFotos pot mantindre originals només a iCloud. Descarregar-los permet comparar-ne el contingut, però pot consumir temps, xarxa i espai al Mac. Els àlbums bloquejats o altres biblioteques poden quedar fora de l’accés de l’app."
        let pending = NSButton(checkboxWithTitle:"Només seleccionats sense comprovant verificat a Fotos",target:nil,action:nil); pending.state = .on
        let cloud = NSButton(checkboxWithTitle:"Permetre descarregar originals d’iCloud per comprovar-los",target:nil,action:nil)
        let options = NSStackView(views:[pending,cloud]); options.orientation = .vertical; options.alignment = .leading; options.frame = NSRect(x:0,y:0,width:490,height:60); alert.accessoryView = options
        alert.addButton(withTitle:"Comprovar duplicats"); alert.addButton(withTitle:"Cancel·lar")
        guard alert.runModal() == .alertFirstButtonReturn else { return }
        saveNetwork = cloud.state == .on; photoCancelled = false
        status.stringValue = "Verificant els originals seleccionats abans de consultar Fotos…"
        launch(["operation":"preservation_prepare_photos","archive":selected,"pending_only":pending.state == .on],state:"photos-save-prepare")
    }
    func preparePhotoSave(_ folder: URL) {
        busy = true; phase = "photos-save"; refreshControls()
        PHPhotoLibrary.requestAuthorization(for:.readWrite) { authorization in
            DispatchQueue.main.async {
                guard !self.photoCancelled else { self.finishPhotoSave("Pausat. No s’ha importat res."); return }
                guard authorization == .authorized else { self.finishPhotoSave("Cal accés complet a Fotos per comprovar duplicats abans d’importar. Revisa el permís de Wamedia a Configuració del Sistema → Privacitat i seguretat → Fotos."); return }
                do {
                    let saving = try PhotoSaving(folder:folder,network:self.saveNetwork,library:SystemSavingLibrary()); self.photoSaving = saving
                    DispatchQueue.global(qos:.utility).async {
                        do {
                            let plan = try saving.plan { done,total in DispatchQueue.main.async { self.status.stringValue = "Comprovant Fotos i la disponibilitat dels originals · \(done) / \(total)" } }
                            DispatchQueue.main.async {
                                if self.photoCancelled { self.finishPhotoSave("Pausat. No s’ha importat res."); return }
                                self.confirmPhotoPlan(plan,saving:saving)
                            }
                        } catch { DispatchQueue.main.async { self.photoSaveError(error) } }
                    }
                } catch { self.photoSaveError(error) }
            }
        }
    }
    func confirmPhotoPlan(_ plan: (existing:Int,new:Int,blocked:Int),saving:PhotoSaving) {
        let alert = NSAlert(); alert.messageText = "Revisa el pla per a Fotos"
        let scan = saving.scanResult
        if let data = try? Data(contentsOf:saving.folder.appendingPathComponent("plan.json")), let object = try? JSONSerialization.jsonObject(with:data) as? [String:Any], let rows = object["items"] as? [[String:Any]] {
            let states = Dictionary(uniqueKeysWithValues:rows.compactMap { r -> (String,String)? in guard let relative = r["relative"] as? String, let state = r["status"] as? String else { return nil }; return (relative,state) })
            for i in reviewRows.indices { if let state = states[reviewRows[i]["relative"] as? String ?? ""] { reviewRows[i]["save_status"] = state } }
            filter.selectItem(at:3); filterReview()
        }
        alert.informativeText = "\(plan.existing) ja són a Fotos: es verificaran sense duplicar-los.\n\(plan.new) sense còpia exacta en els recursos comprovats: es poden importar.\n\(plan.blocked) pendents de comprovar o d’una importació interrompuda: no s’importaran.\n\nRecursos que requerien iCloud: \(scan?.cloudRequired ?? 0) · llegits amb permís: \(scan?.cloudRead ?? 0). Descartats per mida diferent: \(scan?.excludedBySize ?? 0).\n\nLa comprovació cobreix els recursos que Fotos permet llegir. No detecta com a idèntiques les versions recomprimides o editades. Cada importació es rellegirà des de Fotos; no s’esborrarà cap original."
        if plan.existing + plan.new == 0 {
            alert.addButton(withTitle:"Entés"); alert.runModal()
            finishPhotoSave("No s’ha importat res: falten originals per comprovar. Pots autoritzar iCloud i repetir la comprovació, o guardar en una carpeta."); return
        }
        alert.addButton(withTitle:plan.new > 0 ? "Importar i verificar" : "Verificar els existents"); alert.addButton(withTitle:"Cancel·lar")
        guard alert.runModal() == .alertFirstButtonReturn else { finishPhotoSave("Pla cancel·lat. No s’ha importat res."); return }
        phase = "photos-saving"; status.stringValue = "Guardant a Fotos i verificant cada original…"; refreshControls()
        DispatchQueue.global(qos:.utility).async {
            do {
                let result = try saving.execute { done,total in DispatchQueue.main.async { self.status.stringValue = "Fotos: \(done) / \(total) processats. Verificant cada còpia…" } }
                DispatchQueue.main.async { self.finishPhotoSave("Fotos: \(result.verified) còpies verificades · \(result.blocked) sense resoldre. Comprovants guardats; originals conservats.") }
            } catch { DispatchQueue.main.async { self.photoSaveError(error) } }
        }
    }
    func photoSaveError(_ error: Error) {
        let code = (error as? SaveFailure)?.code ?? "PHOTOS_SAVE_FAILED"
        let explanations = ["PAUSED":"Pausat. La pròxima comprovació revisarà el que s’haja guardat.","PHOTOS_IMPORT_UNVERIFIED":"Fotos ha guardat un element, però encara no s’ha pogut verificar. No el reimportarem a cegues.","PHOTOS_CHANGED_REPLAN":"La biblioteca ha canviat durant la comprovació. Prepara un pla nou.","PHOTOS_RECHECK_FAILED":"Una coincidència ha canviat o no es pot rellegir. Prepara un pla nou."]
        finishPhotoSave((explanations[code] ?? "El guardat s’ha aturat. El registre conserva les operacions pendents per evitar imports duplicats.")+" Codi: "+code)
    }
    func finishPhotoSave(_ message: String) {
        photoSaving = nil; busy = false; phase = "idle"; status.stringValue = message; refreshControls(); loadChoices()
        if quitWhenStopped { NSApp.terminate(nil) }
    }
}
