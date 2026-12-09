import AppKit
import Foundation
import Photos
import CryptoKit

final class Bridge {
    let process = Process()
    let input = Pipe()
    private let stopLock = NSLock()
    private var stopRequested = false
    func start(_ command: [String: Any], storage: URL, event: @escaping ([String: Any]) -> Void, finished: @escaping (Int32) -> Void) throws {
        let resources = Bundle.main.resourceURL!
        let config = try JSONSerialization.jsonObject(with: Data(contentsOf: resources.appendingPathComponent("runtime-config.json"))) as! [String: String]
        process.executableURL = URL(fileURLWithPath: config["python"]!)
        process.arguments = ["-B", "-I", "-S", resources.appendingPathComponent("runtime/preview/gui_bridge.py").path, storage.path]
        process.environment = ["PATH": "/usr/bin:/bin:/opt/homebrew/bin", "LANG": "en_US.UTF-8"]
        let output = Pipe(), errors = Pipe()
        process.standardInput = input; process.standardOutput = output; process.standardError = errors
        try process.run()
        let stderrDone = DispatchSemaphore(value: 0)
        let errorLock = NSLock(); var stderrSeen = false
        DispatchQueue.global().async {
            while !errors.fileHandleForReading.availableData.isEmpty { errorLock.lock(); stderrSeen = true; errorLock.unlock() }
            stderrDone.signal()
        }
        DispatchQueue.global(qos: .userInitiated).async {
            var buffer = Data(); var invalid = false
            while true {
                let chunk = output.fileHandleForReading.availableData
                if chunk.isEmpty { break }
                buffer.append(chunk)
                while let newline = buffer.firstIndex(of: 10) {
                    let line = Data(buffer[..<newline]); buffer.removeSubrange(...newline)
                    guard line.count <= 65536, let object = try? JSONSerialization.jsonObject(with: line) as? [String: Any] else { invalid = true; self.stop(); continue }
                    DispatchQueue.main.async { event(object) }
                }
                if buffer.count > 65536 { invalid = true; self.stop(); buffer.removeAll() }
            }
            self.process.waitUntilExit(); _ = stderrDone.wait(timeout: .now() + 5)
            errorLock.lock(); let bad = stderrSeen || invalid || !buffer.isEmpty; errorLock.unlock()
            let code = bad ? Int32(1) : self.process.terminationStatus
            DispatchQueue.main.async { finished(code) }
        }
        try send(command)
    }
    func send(_ value: [String: Any]) throws {
        var data = try JSONSerialization.data(withJSONObject: value); data.append(10)
        try input.fileHandleForWriting.write(contentsOf: data)
    }
    func stop() {
        stopLock.lock(); let alreadyRequested = stopRequested; stopRequested = true; stopLock.unlock()
        if !alreadyRequested && process.isRunning { process.terminate() }
    }
}

func label(_ value: String, size: CGFloat = 13, bold: Bool = false) -> NSTextField {
    let field = NSTextField(wrappingLabelWithString: value)
    field.font = bold ? .boldSystemFont(ofSize: size) : .systemFont(ofSize: size)
    field.maximumNumberOfLines = 4
    return field
}
func row(_ views: [NSView]) -> NSStackView {
    let stack = NSStackView(views: views); stack.orientation = .horizontal; stack.spacing = 10; stack.alignment = .centerY
    return stack
}
func contentPanel(_ views: [NSView]) -> NSView {
    let view = NSView(); let stack = NSStackView(views: views)
    stack.orientation = .vertical; stack.alignment = .leading; stack.spacing = 14; stack.translatesAutoresizingMaskIntoConstraints = false
    view.addSubview(stack)
    for child in views where child is NSTextField { child.widthAnchor.constraint(equalTo:stack.widthAnchor).isActive = true }
    NSLayoutConstraint.activate([stack.leadingAnchor.constraint(equalTo: view.leadingAnchor, constant: 18), stack.trailingAnchor.constraint(equalTo: view.trailingAnchor, constant: -18), stack.topAnchor.constraint(equalTo: view.topAnchor, constant: 20), stack.bottomAnchor.constraint(lessThanOrEqualTo: view.bottomAnchor, constant: -18)])
    return view
}

final class AppController: NSObject, NSApplicationDelegate, NSSearchFieldDelegate, NSWindowDelegate {
    var window: NSWindow!
    let storage = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/Application Support/Wamedia Preview", isDirectory: true)
    let archivePicker = NSPopUpButton(frame: .zero, pullsDown: false)
    let reportPicker = NSPopUpButton(frame: .zero, pullsDown: false)
    let sourceLabel = label("Selecciona la carpeta de la còpia acabada, que conté Manifest.db.")
    let password = NSSecureTextField()
    let status = label("Preparant Wamedia…", size: 14, bold: true)
    let counts = label("Els originals es conserven. Tu tries què vols guardar i on.")
    let coverage = label("La comparació no importa ni esborra. Els originals només a iCloud poden quedar sense comprovar.")
    let spinner = NSProgressIndicator()
    let planText = label("Revisa l’inventari abans d’exportar.")
    let mode = NSPopUpButton(frame: .zero, pullsDown: false)
    let filter = NSPopUpButton(frame: .zero, pullsDown: false)
    let search = NSSearchField()
    let gallery = Gallery()
    let reviewTotals = label("Tria un arxiu per veure’n les fotos i els vídeos.")
    let selectionNote = label("Doble clic per veure’n un.")
    var previewButton: NSButton!
    var saveFolderButton: NSButton!, savePhotosButton: NSButton!, receiptsButton: NSButton!, reviewSelectionButton: NSButton!
    let reviewProgress = NSTextField(wrappingLabelWithString:"")
    let flowHint = NSTextField(wrappingLabelWithString: "")
    let keepCount = NSTextField(labelWithString:"0 per conservar")
    var keepRows: [[String:Any]] = []
    var photoSaving: PhotoSaving?
    var saveNetwork = false
    var comparisonNetwork = false
    let tabs = NSTabView()
    let sidebar = Sidebar()
    let inspector = Inspector()
    let headerTitle = NSTextField(labelWithString:"Tots")
    var steps: [StepCard] = []
    var extractionStep = 1
    var keepBar: NSView?
    var chooseButton: NSButton!, inventoryButton: NSButton!, planButton: NSButton!, exportButton: NSButton!, stopButton: NSButton!, compareButton: NSButton!, refreshButton: NSButton!, finderButton: NSButton!, reportButton: NSButton!, revealButton: NSButton!
    let autoCompare = NSButton(checkboxWithTitle: "Comparar amb Fotos quan acabe l’exportació", target: nil, action: nil)
    var archives: [[String: Any]] = [], reports: [[String: Any]] = [], visibleReports: [[String: Any]] = []
    var reviewRows: [[String: Any]] = [], filteredRows: [[String: Any]] = []
    var selected: String?; var source: URL?; var comparisonFolder: URL?; var reviewArchive: URL?
    var bridge: Bridge?; var comparison: Comparison?
    var phase = "idle"; var busy = false; var hadSummary = false; var errorSeen = false
    var afterExit: (() -> Void)?; var quitWhenStopped = false; var photoCancelled = false
    var aiEnabled = false
    var aiBridge: Bridge?
    var aiBusy = false
    var aiRefreshPending = false
    var aiStopButton: NSButton!
    let hideAI = NSButton(checkboxWithTitle:"Amagar possibles memes (experimental)",target:nil,action:nil)
    let aiSummary = NSTextField(wrappingLabelWithString:"")
    var aiButtons: [NSButton] = []
    var reviewOpenRequested = false
    var duplicateGroups: [[String:Any]] = []
    var duplicateReview: DuplicateReviewController?
    var duplicateFocus: String?
    var duplicateSummary = ""
    var reviewSession: [String:Any] = [:]
    var incomingQueue: [String] = []
    var fastReview: FastReviewController?
    var reviewButtons: [NSButton] = []
    var smoke = false

    func button(_ title: String, _ action: Selector) -> NSButton {
        let b = NSButton(title: title, target: self, action: action); b.bezelStyle = .rounded; return b
    }
    func applicationDidFinishLaunching(_ notification: Notification) {
        umask(0o077)
        if let i = CommandLine.arguments.firstIndex(of:"--coverage-metadata-check"), CommandLine.arguments.count > i+1 {
            DispatchQueue.global(qos:.utility).async {
                let result = coverageMetadataCheck()
                if let data = try? JSONSerialization.data(withJSONObject:result,options:.sortedKeys) {
                    try? data.write(to:URL(fileURLWithPath:CommandLine.arguments[i+1]),options:.withoutOverwriting)
                }
                DispatchQueue.main.async { NSApp.terminate(nil) }
            }
            return
        }
        smoke = CommandLine.arguments.contains("--ui-smoke")
        let menu = NSMenu(); let main = NSMenuItem(); menu.addItem(main); let appMenu = NSMenu()
        appMenu.addItem(withTitle: "Eixir de Wamedia", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        main.submenu = appMenu
        let editItem = NSMenuItem(); let edit = NSMenu(title:"Editar"); editItem.submenu = edit; menu.addItem(editItem)
        for (title, selector, key) in [("Retallar","cut:","x"),("Copiar","copy:","c"),("Enganxar","paste:","v"),("Seleccionar tot","selectAll:","a")] {
            edit.addItem(withTitle:title,action:NSSelectorFromString(selector),keyEquivalent:key)
        }
        NSApp.mainMenu = menu
        window = NSWindow(contentRect: NSRect(x: 0,y: 0,width: 1280,height: 820),styleMask: [.titled,.closable,.miniaturizable,.resizable,.fullSizeContentView],backing: .buffered,defer: false)
        window.title = "Wamedia"; window.minSize = NSSize(width: 1080,height: 680); window.delegate = self
        buildUI(); window.center(); window.makeKeyAndOrderFront(nil); NSApp.activate(ignoringOtherApps: true)
        if smoke { runUISmoke(); return }
        reload()
    }
    func buildUI() {
        tabs.tabViewType = .noTabsNoBorder
        chooseButton = button("Triar còpia de Finder…", #selector(chooseSource))
        inventoryButton = button("Llegir còpia / reprendre", #selector(startExtraction))
        planButton = button("Preparar exportació", #selector(makePlan))
        exportButton = button("Exportar i verificar", #selector(confirmExport))
        stopButton = button("Pausar", #selector(stop))
        compareButton = button("Comparar amb Fotos", #selector(startComparison))
        refreshButton = button("Actualitzar", #selector(reload))
        finderButton = button("Carpeta d’arxiu", #selector(showArchive))
        reportButton = button("Informe detallat", #selector(showReport))
        revealButton = button("Mostrar al Finder", #selector(revealFile))
        previewButton = button("Veure", #selector(previewSelected))
        saveFolderButton = button("Guardar en una carpeta…",#selector(saveFolder))
        savePhotosButton = button("3. Guardar a Fotos…",#selector(savePhotos))
        reviewSelectionButton = button("Revisar selecció",#selector(reviewSelection))
        receiptsButton = button("Còpies guardades",#selector(showReceipts))
        gallery.onKeep = { [weak self] relative,keep in self?.chooseKeep(relative,keep) }
        gallery.onSelect = { [weak self] in self?.selectionChanged() }
        archivePicker.target = self; archivePicker.action = #selector(selectArchive); archivePicker.widthAnchor.constraint(equalToConstant: 250).isActive = true
        reportPicker.target = self; reportPicker.action = #selector(selectReport)
        password.placeholderString = "Contrasenya de la còpia xifrada de Finder"; password.widthAnchor.constraint(equalToConstant: 300).isActive = true
        mode.addItems(withTitles: ["Tots els pendents", "Reintentar fallits i pendents", "Lot de 10", "Lot de 100", "Lot de 1.000"])
        mode.widthAnchor.constraint(equalToConstant: 240).isActive = true
        sourceLabel.lineBreakMode = .byTruncatingMiddle
        filter.addItems(withTitles: ["Ja són a Fotos", "Pendents de comprovar", "Tots els fitxers", "Per conservar", "Absència exacta comprovada", "Per revisar (sense coincidència)", "Pendents de revisar", "Dubte", "No conservar", "Suggeriments d’IA"]); filter.target = self; filter.action = #selector(filterReview)
        search.placeholderString = "Cerca"; search.delegate = self; search.widthAnchor.constraint(equalToConstant: 200).isActive = true
        spinner.style = .bar; spinner.isIndeterminate = true
        let extract = NSTabViewItem(identifier: "extract"); extract.label = "Extraure de WhatsApp"; extract.view = makeExtractionView(); tabs.addTabViewItem(extract)
        let photos = NSTabViewItem(identifier:"photos"); photos.label = "Revisar fotos i vídeos"; photos.view = makeReviewView(); tabs.addTabViewItem(photos)
        assembleWindow(); filter.selectItem(at:2); showExtractionTab()
        refreshControls()
    }
    func refreshControls() {
        archivePicker.isEnabled = !busy; refreshButton.isEnabled = !busy; chooseButton.isEnabled = !busy
        password.isEnabled = !busy; inventoryButton.isEnabled = !busy && source != nil
        planButton.isEnabled = phase == "CHOOSE_BATCH"; mode.isEnabled = phase == "CHOOSE_BATCH"
        exportButton.isEnabled = phase == "CONFIRM_EXPORT"
        compareButton.isEnabled = !busy && selected != nil; stopButton.isEnabled = busy && phase != "listing" && phase != "stopping"
        finderButton.isEnabled = selected != nil && !busy; autoCompare.isEnabled = !busy
        reportPicker.isEnabled = !busy; reportButton.isEnabled = comparisonFolder.map { FileManager.default.fileExists(atPath:$0.appendingPathComponent("review.html").path) } == true && !busy
        revealButton.isEnabled = !busy && gallery.selectedIndex != nil; previewButton.isEnabled = !busy && gallery.selectedIndex != nil
        fastReview?.setBusy(busy)
        duplicateReview?.setBusy(busy)
        aiButtons.dropFirst().forEach { $0.isHidden = !aiEnabled }; hideAI.isHidden = !aiEnabled
        aiSummary.isHidden = !aiEnabled && !reviewRows.contains { isAISuggestion($0) }
        aiButtons.forEach { $0.isEnabled = !busy && !aiBusy && selected != nil }; hideAI.isEnabled = !busy
        aiStopButton?.isHidden = !aiBusy
        reviewButtons.forEach { $0.isEnabled = !busy && selected != nil }
        gallery.editable = !busy && selected != nil
        let chosen = reviewRows.filter { $0["keep"] as? Bool == true }.count
        let reviewed = reviewRows.filter { ($0["decision"] as? String ?? "pending") != "pending" }.count
        let protected = reviewRows.filter { $0["keep"] as? Bool == true && ($0["photos_receipt_state"] as? String ?? "").hasPrefix("verified_") }.count
        keepCount.stringValue = "\(chosen) per conservar · \(protected) amb comprovant"
        let doubts = reviewRows.filter { $0["decision"] as? String == "doubt" }.count
        reviewProgress.stringValue = "\(reviewed) amb decisió · \(reviewRows.count-reviewed) pendents · \(doubts) dubtes · \(chosen-protected) seleccionats sense comprovant a Fotos"
        saveFolderButton.isEnabled = !busy && chosen > 0; savePhotosButton.isEnabled = !busy && chosen > 0; receiptsButton.isEnabled = !busy && selected != nil
        if busy { spinner.startAnimation(nil) } else { spinner.stopAnimation(nil) }
        refreshDesign(chosen:chosen)
    }
    func launch(_ command: [String: Any], state: String) {
        guard bridge == nil else { return }
        busy = true; phase = state; hadSummary = false; errorSeen = false; refreshControls()
        let runner = Bridge(); bridge = runner
        do { try runner.start(command,storage: storage,event: { [weak self] in self?.consume($0) },finished: { [weak self] in self?.ended($0) }) }
        catch {
            if state == "duplicates" { duplicateReview?.saveFailed() }
            status.stringValue = "No s’ha pogut iniciar el motor. Revisa la instal·lació de Wamedia."; errorSeen = true
            if runner.process.isRunning { runner.stop() } else { bridge = nil; busy = false; phase = "idle"; refreshControls() }
        }
    }
    func ended(_ code: Int32) {
        let previousPhase = phase
        if code != 0 || errorSeen || previousPhase == "stopping" || (previousPhase == "duplicates" && afterExit == nil) { duplicateReview?.saveFailed() }
        bridge = nil; busy = false; phase = "idle"; refreshControls()
        if previousPhase == "choices", let i = CommandLine.arguments.firstIndex(of:"--check-saved-review"), CommandLine.arguments.count > i+1 {
            let value: [String:Any] = ["archives":archives.count,"reports":visibleReports.count,"review_rows":reviewRows.count,"visible_rows":filteredRows.count,"selected_archive":selected != nil,"report_loaded":comparisonFolder != nil,"photos_scan_started":false,"extraction_started":false,"selected_filter":filter.titleOfSelectedItem ?? "","filter_options":filter.itemTitles,"no_exact_match":reviewRows.filter { $0["status"] as? String == "no_exact_match" }.count,"compare_enabled":compareButton.isEnabled,"keep_selected":reviewRows.filter { $0["keep"] as? Bool == true }.count,"folder_save_enabled":saveFolderButton.isEnabled,"photos_save_enabled":savePhotosButton.isEnabled,"keep_controls_enabled":gallery.editable]
            DispatchQueue.main.asyncAfter(deadline:.now()+4) {
                var result = value; result["local_thumbnails_loaded"] = self.gallery.thumbnailCount
                if let data = try? JSONSerialization.data(withJSONObject:result,options:.sortedKeys) { try? data.write(to:URL(fileURLWithPath:CommandLine.arguments[i+1]),options:.atomic) }
            }
        }
        if previousPhase == "choices" && code == 0 && !errorSeen { showFastReview() }
        if quitWhenStopped { if !aiBusy { NSApp.terminate(nil) }; return }
        if let next = afterExit { afterExit = nil; if !errorSeen && (code == 0 || hadSummary) { next() }; return }
        if code != 0 && code != 130 && !hadSummary && !errorSeen { status.stringValue = "El procés s’ha aturat. Els fitxers verificats es conserven. Torna a seleccionar l’arxiu per reprendre." }
        if aiRefreshPending { aiRefreshPending = false; DispatchQueue.main.async { self.loadChoices() } }
        if code == 130 { status.stringValue = "Pausat. Els fitxers verificats es conserven; pots reprendre aquest arxiu." }
    }
    func consume(_ message: [String: Any]) {
        let type = message["type"] as? String ?? ""; let data = message["data"] as? [String: Any] ?? [:]
        if phase == "stopping" && type == "action_required" { return }
        switch type {
        case "preservation_duplicate_group": duplicateGroups.append(data)
        case "preservation_duplicates_ready":
            let summary=data["summary"] as? [String:Any] ?? [:]
            duplicateSummary="Duplicats: \(data["count"] ?? 0) grups · \(summary["unsupported"] ?? 0) no compatibles · \(summary["error"] ?? 0) errors · \(summary["candidate_overflow"] ?? 0) sense comparar per límit. Cap selecció modificada per la cerca."
            status.stringValue=duplicateSummary
            afterExit = { [weak self] in self?.presentDuplicateGroups() }
        case "preservation_ai_updated":
            aiEnabled = data["enabled"] as? Bool ?? aiEnabled
            if !aiEnabled { hideAI.state = .off }
            afterExit = { [weak self] in self?.loadChoices() }
        case "review_queue_reset": incomingQueue = []
        case "review_queue": incomingQueue.append(contentsOf:data["items"] as? [String] ?? [])
        case "preservation_review_saved":
            reviewSession = data["session"] as? [String:Any] ?? [:]; reviewSession["queue"] = incomingQueue
            let updates = Dictionary(uniqueKeysWithValues:keepRows.compactMap { r -> (String,[String:Any])? in guard let a = r["asset"] as? String else { return nil }; return (a,r) })
            for i in reviewRows.indices { if let r = updates[reviewRows[i]["asset"] as? String ?? ""] { for (key,value) in r { reviewRows[i][key] = value } } }
            keepRows = []; filterReview(); status.stringValue = "Decisió i punt de represa guardats."
            afterExit = { [weak self] in self?.showFastReview() }
        case "preservation_receipts": afterExit = { [weak self] in self?.presentReceipts(data) }
        case "preservation_items": keepRows.append(contentsOf:data["items"] as? [[String:Any]] ?? [])
        case "preservation_loaded":
            aiEnabled = data["ai_enabled"] as? Bool ?? false
            reviewSession = data["session"] as? [String:Any] ?? [:]; reviewSession["queue"] = incomingQueue
            let previousFilter = filter.indexOfSelectedItem
            let old = Dictionary(uniqueKeysWithValues:reviewRows.compactMap { r -> (String,[String:Any])? in guard let key = r["relative"] as? String else { return nil }; return (key,r) })
            reviewRows = keepRows.enumerated().map { i,r in
                var value = r; let prior = old[r["relative"] as? String ?? ""]
                value["status"] = prior?["status"] ?? "not_confirmed"; value["photos"] = prior?["photos"] ?? []
                value["display_name"] = "\(["mp4","mov"].contains(r["kind"] as? String ?? "") ? "Vídeo" : "Foto") \(i+1)"; return value
            }
            reviewArchive = selected.map { URL(fileURLWithPath:$0) }; keepRows = []
            let exact = reviewRows.filter { $0["status"] as? String == "exact" }.count
            let absent = reviewRows.filter { $0["status"] as? String == "no_exact_match" }.count
            reviewTotals.stringValue = comparisonFolder == nil ? "\(formatted(reviewRows.count)) fitxers a l’arxiu · Compara’ls amb Fotos per saber quins ja hi són" : "\(formatted(reviewRows.count-exact)) per revisar · \(formatted(exact)) ja a Fotos · \(formatted(absent)) sense còpia exacta"
            filter.selectItem(at:old.isEmpty ? preferredReviewFilter() : previousFilter); filterReview(); status.stringValue = "Marca «Conservar» i tria Fotos o una carpeta. Revisa el pla abans de guardar."
        case "preservation_selected":
            if let i = reviewRows.firstIndex(where:{ $0["relative"] as? String == data["relative"] as? String }) { reviewRows[i]["keep"] = data["keep"]; reviewRows[i]["decision"] = data["keep"] as? Bool == true ? "keep" : "pending" }
            filterReview(); status.stringValue = "Selecció guardada. Pots continuar triant records."
        case "preservation_progress": status.stringValue = "Processant · \(data["done"] ?? 0) / \(data["total"] ?? 0)"
        case "preservation_plan": afterExit = { [weak self] in self?.confirmFolderPlan(data) }
        case "preservation_saved":
            afterExit = { [weak self] in self?.loadChoices() }
            status.stringValue = "Còpies verificades: \(data["verified"] ?? 0) · noves: \(data["copied"] ?? 0) · ja existents: \(data["reused"] ?? 0). Comprovants guardats; originals conservats."
        case "preservation_photos_ready":
            if let path = data["path"] as? String { afterExit = { [weak self] in self?.preparePhotoSave(URL(fileURLWithPath:path)) } }
        case "archives":
            archives = data["archives"] as? [[String: Any]] ?? []; reports = data["reports"] as? [[String: Any]] ?? []
            let previous = selected ?? UserDefaults.standard.string(forKey: "selectedArchive")
            archivePicker.removeAllItems(); archivePicker.addItem(withTitle: "Nou arxiu")
            for (i,a) in archives.enumerated() { archivePicker.addItem(withTitle:"Arxiu \(i+1) · \(formatted(a["assets"])) fitxers") }
            if let i = archives.firstIndex(where: { $0["path"] as? String == previous }) { archivePicker.selectItem(at: i+1) }
            else if !archives.isEmpty { archivePicker.selectItem(at: archives.count) }
            selectArchive(); status.stringValue = "Tria una còpia per extraure o compara un arxiu verificat amb Fotos."
        case "archive_selected":
            selected = data["path"] as? String; UserDefaults.standard.set(selected,forKey: "selectedArchive")
            if let path = selected, !archives.contains(where: { $0["path"] as? String == path }) {
                archives.append(["path":path,"name":URL(fileURLWithPath:path).lastPathComponent])
                archivePicker.addItem(withTitle:"Arxiu \(archives.count) · nou"); archivePicker.selectItem(at:archives.count)
            }
        case "source_checked": updateCounts(data)
        case "progress":
            if let stage = data["stage"] as? String {
                let names = ["manifest_index":"Llegint l’índex de la còpia", "inventory":"Inventariant adjunts", "export":"Extraient i verificant", "batch_committed":"Lot verificat"]
                status.stringValue = "\(names[stage] ?? "Verificant l’arxiu") · \(data["processed"] ?? data["verified"] ?? 0)"
            }
            if data["verified"] != nil { updateCounts(data) }
        case "action_required":
            phase = message["code"] as? String ?? ""
            if phase == "CHOOSE_BATCH" { status.stringValue = "Inventari revisat. Tria què vols exportar i prepara el pla." }
            if phase == "CONFIRM_EXPORT" {
                let n = data["files"] as? Int ?? 0; let bytes = (data["bytes_upper_bound"] as? NSNumber)?.int64Value ?? 0
                planText.stringValue = "Pla: \(n) referències · \(ByteCountFormatter.string(fromByteCount: bytes,countStyle: .file)) abans de deduplicar. Confirma per escriure i verificar la còpia."
                status.stringValue = n == 0 ? "No hi ha fitxers en aquest pla. Pots pausar i comparar l’arxiu amb Fotos." : "Preparat. Prem «Exportar i verificar» per confirmar."
                exportButton.title = "Exportar i verificar \(n)"; refreshControls(); exportButton.isEnabled = n > 0; return
            }
        case "summary":
            hadSummary = true; if data["verified"] != nil { updateCounts(data) }
            let failed = data["failed"] as? Int ?? 0, pending = data["pending"] as? Int ?? 0, skipped = data["skipped"] as? Int ?? 0
            if !errorSeen { status.stringValue = failed > 0 ? "Exportació parcial: hi ha fitxers fallits. Pots reintentar-los." : (pending > 0 ? "Lot verificat. Encara queden pendents; pots reprendre." : (skipped > 0 ? "Disponibles verificats. Les referències absents o excloses continuen indicades." : "Exportació completada i verificada.")) }
            if autoCompare.state == .on && !errorSeen && (data["verified"] as? Int ?? 0) > 0 { afterExit = { [weak self] in self?.startComparison() } }
        case "paused": status.stringValue = "Pausat. Es conserven els fitxers verificats."
        case "error":
            errorSeen = true
            let code = data["code"] as? String ?? message["code"] as? String ?? "LOCAL_OPERATION_FAILED"
            let help = ["DUPLICATE_MERGE_CHANGED":"Els grups han canviat. Obri de nou «Veure grups» i revisa les variants abans d’unir-los.","DUPLICATE_MERGE_LIMIT":"El grup resultant supera el límit d’aquesta versió. Els grups i les decisions es mantenen separats.","DUPLICATE_DECISION_CONFLICT":"Hi ha un grup amb decisions contradictòries. Revisa’l en «Dubte» abans de guardar; les marques anteriors es conserven.","NOTHING_TO_UNDO":"No hi ha cap decisió per desfer.","NOTHING_SELECTED":"No hi ha seleccionats pendents per a aquest destí. Pots revalidar els comprovants desmarcant l’opció de pendents.","AI_MODEL_NOT_INSTALLED":"Falta el model revisat en aquest entorn. La revisió manual continua disponible.","AI_WORKER_FAILED":"La prova IA s’ha aturat; les decisions no han canviat. La IA continua sent experimental.","AI_REVIEWED_RUNTIME_REQUIRED":"Tria l’entorn revisat de la prova local, amb runtime/bin/python.","KEY_UNLOCK_FAILED":"La contrasenya de la còpia no és correcta.","ARCHIVE_ALREADY_OPEN":"Aquest arxiu està obert en un altre procés.","RESUME_SOURCE_MISMATCH":"La còpia seleccionada no coincideix amb l’arxiu. Tria la mateixa còpia original.","SELECT_BACKUP_FOLDER_CONTAINING_MANIFEST":"Selecciona la carpeta concreta que conté Manifest.db, no la carpeta Backup.","NEED_4_GIB_FREE":"Calen almenys 4 GiB lliures per iniciar el procés.","ARCHIVE_VERIFICATION_FAILED":"Un fitxer de l’arxiu no ha superat la verificació. No s’ha continuat."]
            status.stringValue = (help[code] ?? "El procés s’ha aturat de manera segura.")+" Codi: "+code
        case "verification_progress": status.stringValue = "Verificant l’arxiu abans de comparar: \(data["done"] ?? 0) / \(data["total"] ?? 0)"
        case "comparison_prepared":
            if let path = data["path"] as? String { comparisonFolder = URL(fileURLWithPath:path); afterExit = { [weak self] in self?.authorizePhotos() } }
        case "comparison_rendered":
            if let path = data["path"] as? String {
                let folder = URL(fileURLWithPath:path)
                let entry: [String:Any] = ["path":path,"name":folder.lastPathComponent,"archive":selected ?? ""]
                reports.insert(entry,at:0); visibleReports.insert(entry,at:0); reportPicker.insertItem(withTitle:"Comparació nova",at:0); reportPicker.selectItem(at:0)
                loadReview(folder); status.stringValue = "Comparació acabada. Revisa els fitxers i la cobertura a «Per revisar»."
            }
        default: break
        }
        refreshControls()
    }
    func updateCounts(_ data: [String: Any]) {
        let files = data["unique_assets"] ?? data["assets"]
        counts.stringValue = "\(formatted(files ?? data["verified"])) \(files == nil ? "adjunts verificats" : "fitxers guardats")  ·  \(formatted(data["pending"])) pendents  ·  \(formatted(data["failed"])) errors  ·  \(formatted(data["skipped"])) no disponibles a la còpia"
    }
    @objc func reload() { if !busy { status.stringValue = "Llegint els arxius locals…"; launch(["operation":"list"],state:"listing") } }
    @objc func selectArchive() {
        fastReview?.window.close(); duplicateReview?.window.close(); duplicateGroups = []; reviewSession = [:]
        let i = archivePicker.indexOfSelectedItem-1
        selected = i >= 0 && i < archives.count ? archives[i]["path"] as? String : nil
        if let value = selected { UserDefaults.standard.set(value,forKey:"selectedArchive") }
        if i >= 0 && i < archives.count { updateCounts(archives[i]) } else { counts.stringValue = "Es crearà un arxiu nou sense alterar els anteriors." }
        visibleReports = reports.filter { $0["archive"] as? String == selected }
        reportPicker.removeAllItems(); for i in visibleReports.indices { reportPicker.addItem(withTitle:i == 0 ? "Més recent" : "Comparació anterior \(i)") }
        comparisonFolder = nil; reviewRows = []; filteredRows = []; reviewArchive = nil; gallery.setRows([],archive:nil); reviewTotals.stringValue = "Tria un arxiu per veure’n les fotos i els vídeos."
        if !visibleReports.isEmpty { reportPicker.selectItem(at:0); selectReport(); showPhotosTab() }
        else { coverage.stringValue = "Sense comparació guardada per a aquest arxiu. Pots comparar-lo amb Fotos sense descarregar, importar ni esborrar." }
        if selected != nil {
            if bridge != nil { afterExit = { [weak self] in self?.loadChoices() } } else { loadChoices() }
            showPhotosTab()
        }
        refreshControls()
    }
    @objc func chooseSource() {
        let p = NSOpenPanel(); p.canChooseDirectories = true; p.canChooseFiles = false; p.allowsMultipleSelection = false
        p.message = "Tria una còpia xifrada de Finder acabada: la carpeta que conté Manifest.db."
        p.directoryURL = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/Application Support/MobileSync/Backup")
        p.beginSheetModal(for:window) { response in if response == .OK, let url = p.url {
            if FileManager.default.fileExists(atPath:url.appendingPathComponent("Manifest.db").path) {
                self.source = url; self.sourceLabel.stringValue = url.path
            } else { self.source = nil; self.sourceLabel.stringValue = "Aquesta carpeta no conté Manifest.db. Entra dins de Backup i selecciona la carpeta de la còpia." }
            self.refreshControls()
        } }
    }
    @objc func startExtraction() {
        guard !busy, let source = source, !password.stringValue.isEmpty else { status.stringValue = "Selecciona la còpia i escriu-ne la contrasenya local."; return }
        var command: [String: Any] = ["operation":"extract","source":source.path,"password":password.stringValue]
        if let selected = selected { command["archive"] = selected }
        extractionStep = 2; password.stringValue = ""; planText.stringValue = "Llegint i verificant la còpia…"; status.stringValue = "Iniciant inventari i comprovacions…"
        launch(command,state:"working"); command.removeValue(forKey:"password")
    }
    @objc func makePlan() {
        let choice = mode.indexOfSelectedItem; let limits = [0,0,10,100,1000]
        do { try bridge?.send(["operation":"plan","limit":limits[max(0,choice)],"retry_failed":choice == 1]); phase = "working"; refreshControls() }
        catch { stop() }
    }
    @objc func confirmExport() {
        do { try bridge?.send(["operation":"export"]); phase = "working"; status.stringValue = "Extraient i verificant. Pots pausar; els fitxers verificats es conservaran."; refreshControls() }
        catch { stop() }
    }
    @objc func stop() {
        afterExit = nil; photoCancelled = true
        phase = "stopping"; refreshControls()
        if let saving = photoSaving { saving.cancel(); status.stringValue = "Pausant. Si Fotos està guardant un element, esperarem que acabe; no es repetirà a cegues." }
        else if let comparison = comparison { comparison.cancel(); status.stringValue = "Aturant la comparació i conservant el resultat parcial…" }
        else if let bridge = bridge { bridge.stop(); status.stringValue = "Pausant i netejant els temporals…" }
        else { busy = false; phase = "idle"; refreshControls() }
    }
    @objc func showExtractionTab() { tabs.selectTabViewItem(at:0); sidebar.select("extract") }
    @objc func showPhotosTab() { tabs.selectTabViewItem(at:1); sidebar.select(String(max(0,filter.indexOfSelectedItem))) }
    @objc func startComparison() {
        guard !busy, let selected = selected else { return }
        let alert = NSAlert(); alert.messageText = "Comparar còpies amb Fotos"
        alert.informativeText = "Compararem fotos i vídeos amb còpies exactes de la biblioteca de Fotos d’aquest Mac, inclosos els recursos d’iCloud que permeta consultar. No s’importarà ni s’esborrarà res.\n\nPer comprovar originals que només són a iCloud, pots permetre’n la descàrrega. Pot consumir temps, dades i espai al Mac. Els casos que no puguem llegir quedaran pendents. Les versions editades o recomprimides poden semblar iguals sense ser còpies exactes."
        let cloud = NSButton(checkboxWithTitle:"Incloure originals d’iCloud (permetre descàrregues)",target:nil,action:nil)
        cloud.frame = NSRect(x:0,y:0,width:490,height:30); alert.accessoryView = cloud
        alert.addButton(withTitle:"Comparar en només lectura"); alert.addButton(withTitle:"Cancel·lar")
        guard alert.runModal() == .alertFirstButtonReturn else { return }
        comparisonNetwork = cloud.state == .on
        showPhotosTab(); photoCancelled = false; status.stringValue = "Verificant els fitxers de l’arxiu abans de comparar…"
        launch(["operation":"prepare_comparison","archive":selected],state:"preparing")
    }
    func authorizePhotos() {
        guard let folder = comparisonFolder else { return }
        busy = true; phase = "photos"; refreshControls(); status.stringValue = "Esperant el permís de Fotos, si macOS el demana…"
        PHPhotoLibrary.requestAuthorization(for:.readWrite) { authorization in
            DispatchQueue.main.async {
                if self.photoCancelled { self.busy = false; self.phase = "idle"; self.refreshControls(); if self.quitWhenStopped { NSApp.terminate(nil) }; return }
                guard authorization == .authorized || authorization == .limited else {
                    self.busy = false; self.phase = "idle"; self.status.stringValue = "Accés a Fotos no concedit. Activa Wamedia a Configuració del Sistema → Privacitat i seguretat → Fotos i torna a comparar."; self.refreshControls(); return
                }
                do {
                    let runner = try Comparison(input:folder.appendingPathComponent("input.json"),output:folder,network:self.comparisonNetwork); self.comparison = runner
                    DispatchQueue.global(qos:.utility).async {
                        runner.scan(authorization:authorization,progress:{ value in DispatchQueue.main.async { self.photoProgress(value) } },completion:{ DispatchQueue.main.async {
                            self.comparison = nil; self.busy = false; self.phase = "idle"
                            if self.quitWhenStopped { NSApp.terminate(nil); return }
                            self.launch(["operation":"render_comparison","path":folder.path],state:"rendering")
                        } })
                    }
                } catch { self.busy = false; self.phase = "idle"; self.status.stringValue = "No s’ha pogut preparar la comparació."; self.refreshControls() }
            }
        }
    }
    func photoProgress(_ value: [String: Any]) {
        let outcomes = value["resource_outcomes"] as? [String: Int] ?? [:]
        status.stringValue = "Comparant amb Fotos · \(formatted(value["assets_scanned"])) de \(formatted(value["photos_assets"])) · \(formatted(value["matched_archive_files"])) iguals"
        let cloud = value["network_downloads_allowed"] as? Bool == true
        coverage.stringValue = "Llegits: \(formatted(outcomes["hashed"])) · Originals d’iCloud llegits: \(formatted(outcomes["cloud_read"])) · \(cloud ? "Descàrregues permeses en aquesta comprovació" : "Sense descàrregues"). El que no es puga llegir quedarà pendent."
    }
    @objc func selectReport() {
        let i = reportPicker.indexOfSelectedItem
        if i >= 0 && i < visibleReports.count, let path = visibleReports[i]["path"] as? String { loadReview(URL(fileURLWithPath:path)) }
    }
    func loadReview(_ folder: URL) {
        guard folder.resolvingSymlinksInPath().path == folder.path, folder.deletingLastPathComponent().path == storage.appendingPathComponent("Comparisons",isDirectory:true).path else { return }
        do {
            guard let object = try JSONSerialization.jsonObject(with:Data(contentsOf:folder.appendingPathComponent("review.json"))) as? [String: Any],
                  let context = try JSONSerialization.jsonObject(with:Data(contentsOf:folder.appendingPathComponent("private-context.json"))) as? [String: Any] else { throw CocoaError(.fileReadCorruptFile) }
            guard let path = context["archive"] as? String, path == selected else { return }
            let sameArchive = reviewArchive?.path == path
            reviewRows = comparisonReviewRows(object["files"] as? [[String:Any]] ?? [],previous:reviewRows,sameArchive:sameArchive)
            reviewArchive = URL(fileURLWithPath:path); comparisonFolder = folder
            let summary = object["summary"] as? [String: Any] ?? [:]; let outcomes = summary["resource_outcomes"] as? [String: Int] ?? [:]
            let exact = reviewRows.filter { $0["status"] as? String == "exact" }.count
            let absent = reviewRows.filter { $0["status"] as? String == "no_exact_match" }.count
            reviewTotals.stringValue = "\(formatted(reviewRows.count-exact)) per revisar · \(formatted(exact)) ja a Fotos · \(formatted(absent)) sense còpia exacta"
            let rawState = summary["state"] as? String ?? ""
            let state = ["completed":"lectura acabada","cancelled":"lectura interrompuda","failed":"error de lectura","blocked":"accés pendent"][rawState] ?? "lectura parcial"
            let formatter = DateFormatter(); formatter.dateStyle = .medium; formatter.timeStyle = .short
            let date = (summary["updated"] as? String).flatMap { ISO8601DateFormatter().date(from:$0) }.map { formatter.string(from:$0) } ?? "data desconeguda"
            let pending = reviewRows.count-exact-absent
            var blockers: [String] = []
            if summary["library_change_observed"] as? Bool == true { blockers.append("Fotos ha notificat canvis durant la lectura") }
            if summary["unknown_resource"] as? Bool == true { blockers.append("hi ha elements sense cobertura de recursos suficient") }
            if summary["authorization"] as? String != "authorized" { blockers.append("accés a la biblioteca incomplet") }
            if (outcomes["not_available_locally"] ?? 0) > 0 { blockers.append("queden originals d’iCloud sense llegir") }
            if pending > 0 && blockers.isEmpty { blockers.append("la cobertura disponible no permet confirmar totes les absències") }
            let conclusion = pending > 0 ? "Lectura finalitzada amb cobertura incompleta: " + blockers.joined(separator:"; ") + "." : state + "."
            coverage.stringValue = "Comprovació del \(date) · \(conclusion) \(pending > 0 ? "Els pendents no són absències demostrades. " : "")Comparem còpies exactes; una versió editada o recomprimida pot existir a Fotos."
            coverage.toolTip = "Coincidències exactes per mida i SHA-256. Recursos llegits: \(outcomes["hashed"] ?? 0). No disponibles localment: \(outcomes["not_available_locally"] ?? 0). Canvis observats a Fotos: \(summary["library_change_observed"] ?? false). Sense importacions ni eliminacions."
            filter.selectItem(at:preferredReviewFilter()); search.stringValue = ""; filterReview()
        } catch { coverage.stringValue = "No s’ha pogut llegir l’informe guardat. Pots crear una comparació nova." }
    }
    // No library access: choose the useful saved view without treating unknowns as absent.
    func preferredReviewFilter() -> Int {
        guard comparisonFolder != nil else { return 2 }
        if reviewRows.contains(where: { $0["status"] as? String == "no_exact_match" }) { return 4 }
        if reviewRows.contains(where: { $0["status"] as? String != "exact" }) { return 1 }
        return 0
    }
    @objc func reviewSelection() { filter.selectItem(at:3); showPhotosTab(); filterReview() }
    func matches(_ r: [String:Any], filter index: Int) -> Bool {
        let exact = r["status"] as? String == "exact"
        let absent = r["status"] as? String == "no_exact_match"
        let decision = r["decision"] as? String ?? "pending"
        return (index == 9 && isAISuggestion(r)) || (index == 6 && decision == "pending") || (index == 7 && decision == "doubt") || (index == 8 && decision == "reject") || index == 2 || (index == 3 && r["keep"] as? Bool == true) || (index == 0 && exact) || (index == 1 && !exact && !absent) || (index == 4 && absent) || (index == 5 && !exact)
    }
    @objc func filterReview() {
        let query = search.stringValue.lowercased(), index = filter.indexOfSelectedItem
        let previous = gallery.selectedIndex.flatMap { $0 < filteredRows.count ? filteredRows[$0]["relative"] as? String : nil }
        filteredRows = reviewRows.filter { r in
            let names = (r["photos"] as? [[String: Any]] ?? []).compactMap { $0["filename"] as? String }.joined(separator:" ")
            return isDuplicateRepresentative(r) && matches(r,filter:index) && !(hideAI.state == .on && [2,4,5,6].contains(index) && mayHideAISuggestion(r) && r["relative"] as? String != previous) && (query.isEmpty || ((r["display_name"] as? String ?? "")+(r["kind"] as? String ?? "")+names).lowercased().contains(query))
        }
        let hidden = hideAI.state == .on && [2,4,5,6].contains(index) ? reviewRows.filter { matches($0,filter:index) && mayHideAISuggestion($0) }.count : 0
        let analysed = reviewRows.filter { ($0["ai"] as? [String:Any])?["state"] as? String == "complete" }.count
        let aiErrors = reviewRows.filter { ($0["ai"] as? [String:Any])?["state"] as? String == "error" }.count
        let unsupported = reviewRows.filter { ($0["ai"] as? [String:Any])?["state"] as? String == "unsupported" }.count
        aiSummary.stringValue = "IA experimental · \(analysed) analitzats · \(aiErrors) errors · \(unsupported) no compatibles · \(reviewRows.filter { isAISuggestion($0) }.count) possibles memes · \(hidden) ocults · cap decisió automàtica"
        headerTitle.stringValue = Sidebar.titles[index] ?? "Tots"
        if tabs.indexOfTabViewItem(tabs.selectedTabViewItem ?? NSTabViewItem()) == 1 { sidebar.select(String(index)) }
        updateSidebarCounts()
        if index == 4 && filteredRows.isEmpty {
            selectionNote.stringValue = "No hi ha fitxers sense còpia exacta comprovada en aquesta vista. Revisa «Pendents de comprovar» o actualitza la comparació amb Fotos."
        } else { selectionNote.stringValue = "\(formatted(filteredRows.count)) fitxers en aquesta vista · Doble clic per veure’n un." }
        gallery.setRows(filteredRows,archive:reviewArchive)
        if let previous = previous, let i = filteredRows.firstIndex(where:{ $0["relative"] as? String == previous }) {
            gallery.collection.selectionIndexPaths = [IndexPath(item:i,section:0)]; gallery.collection.scrollToItems(at:[IndexPath(item:i,section:0)],scrollPosition:.nearestHorizontalEdge)
        }
        refreshControls()
    }
    func controlTextDidChange(_ obj: Notification) { filterReview() }
    func selectionChanged() {
        if let i = gallery.selectedIndex, i < filteredRows.count {
            let value = filteredRows[i]
            selectionNote.stringValue = "\(value["display_name"] ?? "Fitxer") · \(mediaStatus(value).text) · Doble clic per veure’l."
        } else if filter.indexOfSelectedItem == 4 && filteredRows.isEmpty {
            selectionNote.stringValue = "No hi ha fitxers sense còpia exacta comprovada en aquesta vista. Revisa «Pendents de comprovar» o actualitza la comparació amb Fotos."
        } else if filter.indexOfSelectedItem == 5 {
            selectionNote.stringValue = "\(formatted(filteredRows.count)) fitxers sense còpia exacta trobada. Els pendents encara podrien ser a Fotos."
        } else { selectionNote.stringValue = "Doble clic per veure’n un. Marca «Conservar» per preparar el guardat." }
        refreshControls()
    }
    @objc func previewSelected() { if !busy { gallery.showPreview() } }
    @objc func showArchive() { if let selected = selected { NSWorkspace.shared.activateFileViewerSelecting([URL(fileURLWithPath:selected)]) } }
    @objc func showReport() { if let folder = comparisonFolder { NSWorkspace.shared.open(folder.appendingPathComponent("review.html")) } }
    @objc func revealFile() { if !busy, let url = gallery.selectedURL() { NSWorkspace.shared.activateFileViewerSelecting([url]) } }
    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        if quitWhenStopped { return busy || aiBusy ? .terminateCancel : .terminateNow }
        if busy || aiBusy {
            let alert = NSAlert(); alert.messageText = "Hi ha una operació en curs"; alert.informativeText = "Pausar conserva els fitxers verificats i neteja els temporals de l’extracció."
            alert.addButton(withTitle:"Continuar treballant"); alert.addButton(withTitle:"Pausar i eixir")
            if alert.runModal() == .alertSecondButtonReturn { quitWhenStopped = true; if busy { stop() }; if aiBusy { stopAI() }; if !busy && !aiBusy { return .terminateNow } }
            return .terminateCancel
        }
        return .terminateNow
    }
    func windowShouldClose(_ sender: NSWindow) -> Bool { NSApp.terminate(nil); return false }
    func runUISmoke() {
        // Local UI state/visual check, never requests Photos or reads archives.
        phase = "CHOOSE_BATCH"; busy = true; refreshControls(); precondition(planButton.isEnabled && !exportButton.isEnabled)
        consume(["type":"action_required","code":"CONFIRM_EXPORT","data":["files":2,"bytes_upper_bound":2048]])
        precondition(exportButton.isEnabled && !planButton.isEnabled)
        consume(["type":"summary","data":["verified":2,"pending":0,"failed":0,"skipped":1]])
        precondition(hadSummary && status.stringValue.contains("excloses"))
        busy = false; phase = "idle"; status.stringValue = "Comprovació visual amb dades inventades"; refreshControls()
        DispatchQueue.main.asyncAfter(deadline:.now()+0.5) {
            if let i = CommandLine.arguments.firstIndex(of:"--ui-smoke"), CommandLine.arguments.count > i+1 {
                let url = URL(fileURLWithPath:CommandLine.arguments[i+1]); self.capture(url)
            }
            self.showPhotosTab()
            let (fixture,rows) = try! galleryFixture(); self.reviewArchive = fixture; self.reviewRows = rows; self.selected = fixture.path
            self.gallery.onKeep = { relative,keep in self.consume(["type":"preservation_selected","data":["relative":relative,"keep":keep]]) }
            self.reviewTotals.stringValue = "2 ja són a Fotos · 4 sense confirmar"
            self.filter.selectItem(at:0); self.filterReview(); precondition(self.filteredRows.count == 2)
            self.filter.selectItem(at:1); self.filterReview(); precondition(self.filteredRows.count == 4)
            self.filter.selectItem(at:2); self.filterReview(); precondition(self.filteredRows.count == 6)
            precondition(self.preferredReviewFilter() == 2)
            self.comparisonFolder = fixture
            precondition(self.preferredReviewFilter() == 1)
            self.reviewRows[2]["status"] = "no_exact_match"
            precondition(self.preferredReviewFilter() == 4)
            precondition(self.keepBar?.isHidden == false && !self.savePhotosButton.isEnabled)
            self.comparisonFolder = nil
            self.reviewTotals.stringValue = "1 sense còpia exacta · 2 a Fotos · 3 pendents"
            self.filter.selectItem(at:4); self.filterReview(); precondition(self.filteredRows.count == 1)
            self.filter.selectItem(at:1); self.filterReview(); precondition(self.filteredRows.count == 3)
            self.filter.selectItem(at:5); self.filterReview(); precondition(self.filteredRows.count == 4)
            precondition(!self.filteredRows.contains(where:{ $0["status"] as? String == "exact" }))
            self.filter.selectItem(at:2); self.filterReview()
            self.window.contentView?.layoutSubtreeIfNeeded()
            DispatchQueue.main.asyncAfter(deadline:.now()+12) {
                precondition(self.gallery.thumbnailCount > 0, "Invented local thumbnails must render")
                if let card = self.gallery.collection.item(at:IndexPath(item:0,section:0)) as? MediaCard { card.keep.performClick(nil) }
                precondition(self.reviewRows[0]["keep"] as? Bool == true && self.savePhotosButton.isEnabled && self.saveFolderButton.isEnabled)
                self.reviewSelection(); precondition(self.filteredRows.count == 1 && self.filter.indexOfSelectedItem == 3)
                self.filter.selectItem(at:5); self.filterReview()
                self.gallery.collection.selectionIndexPaths = [IndexPath(item:0,section:0)]; self.selectionChanged()
                precondition(self.previewButton.isEnabled && self.gallery.selectedURL() != nil)
                if let i = CommandLine.arguments.firstIndex(of:"--ui-smoke"), CommandLine.arguments.count > i+1 {
                    self.capture(URL(fileURLWithPath:CommandLine.arguments[i+1]+"-photos.png"))
                }
                self.gallery.showPreview()
                precondition(self.gallery.previewWindow?.isVisible == true && self.gallery.previewView?.previewItem != nil)
                DispatchQueue.main.asyncAfter(deadline:.now()+0.5) {
                    self.gallery.previewView?.close(); self.gallery.previewWindow?.close()
                    try? FileManager.default.removeItem(at:fixture)
                    print("Native UI, invented thumbnails and in-app preview, filters and safe path checks passed; no personal source or Photos access.")
                    NSApp.terminate(nil)
                }
            }
        }
    }
    func capture(_ url: URL) {
        guard let view = window.contentView, let bitmap = view.bitmapImageRepForCachingDisplay(in:view.bounds) else { return }
        view.layoutSubtreeIfNeeded(); view.displayIfNeeded()
        if let context = NSGraphicsContext(bitmapImageRep:bitmap) {
            NSGraphicsContext.saveGraphicsState(); NSGraphicsContext.current = context
            NSColor.windowBackgroundColor.setFill(); view.bounds.fill()
            view.cacheDisplay(in:view.bounds,to:bitmap)
            view.layer?.render(in:context.cgContext)
            NSGraphicsContext.restoreGraphicsState()
        }
        if let data = bitmap.representation(using:.png,properties:[:]) { try? data.write(to:url) }
    }
}

@main enum WamediaMain {
    static func main() {
        var coreLimit = rlimit(rlim_cur:0,rlim_max:0); _ = setrlimit(RLIMIT_CORE,&coreLimit)
        signal(SIGPIPE,SIG_IGN)
        let app = NSApplication.shared; let controller = AppController(); app.delegate = controller
        app.setActivationPolicy(.regular); app.run()
    }
}
