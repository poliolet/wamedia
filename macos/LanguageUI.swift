import AppKit

extension AppController {
    @objc func chooseLanguage() {
        guard !busy && !aiBusy && window.attachedSheet == nil && fastReview?.window.isVisible != true && duplicateReview?.window.isVisible != true && gallery.previewWindow?.isVisible != true else {
            let alert = NSAlert(); alert.messageText = L("Canviar l’idioma")
            alert.informativeText = L("Acaba o pausa l’operació i tanca els visors abans de canviar l’idioma. Les decisions es mantenen guardades.")
            alert.addButton(withTitle:L("Entés")); alert.runModal(); return
        }
        let alert = NSAlert(); alert.messageText = L("Idioma de l’app")
        alert.informativeText = L("Tria l’idioma. La finestra s’actualitzarà ara, sense canviar les seleccions ni els comprovants. Els diàlegs de macOS poden seguir l’idioma del sistema.")
        let picker = NSPopUpButton(frame:NSRect(x:0,y:0,width:300,height:28),pullsDown:false)
        let options = ["system","ca","es","en"]
        picker.addItems(withTitles:[L("Idioma del sistema"),"Català","Español","English"])
        picker.selectItem(at:options.firstIndex(of:L10n.preference) ?? 0)
        picker.setAccessibilityLabel(L("Idioma de l’app"))
        alert.accessoryView = picker
        alert.addButton(withTitle:L("Aplicar idioma")); alert.addButton(withTitle:L("Cancel·lar"))
        guard alert.runModal() == .alertFirstButtonReturn else { return }
        _ = applyLanguage(options[picker.indexOfSelectedItem])
    }
    @discardableResult func applyLanguage(_ choice: String) -> Bool {
        guard ["system","ca","es","en"].contains(choice), choice != L10n.preference,
              !busy, !aiBusy, window.attachedSheet == nil,
              fastReview?.window.isVisible != true, duplicateReview?.window.isVisible != true,
              gallery.previewWindow?.isVisible != true else { return false }
        let frame = window.frame, filterIndex = filter.indexOfSelectedItem, query = search.stringValue
        let selectedPath = gallery.selectedIndex.flatMap { $0 < filteredRows.count ? filteredRows[$0]["relative"] as? String : nil }
        L10n.select(choice)
        // All decision writes have completed before this point. Only view objects
        // are replaced; the existing archive, receipts and session are loaded.
        let next = AppController()
        next.selected = selected; next.source = source
        next.languageView = (filterIndex, query, selectedPath)
        next.languageFrame = frame
        next.languageReport = comparisonFolder
        next.languageShowsExtraction = tabs.indexOfTabViewItem(tabs.selectedTabViewItem ?? NSTabViewItem()) == 0
        window.delegate = nil; window.orderOut(nil); window.close()
        WamediaMain.controller = next; NSApp.delegate = next
        next.applicationDidFinishLaunching(Notification(name:NSApplication.didFinishLaunchingNotification))
        return true
    }
    func restoreLanguageView() {
        guard let state = languageView else { return }
        languageView = nil
        filter.selectItem(at:state.0); search.stringValue = state.1
        if languageShowsExtraction { showExtractionTab() } else { showPhotosTab() }; filterReview()
        if let relative = state.2, let i = filteredRows.firstIndex(where:{ $0["relative"] as? String == relative }) {
            gallery.collection.selectionIndexPaths = [IndexPath(item:i,section:0)]
            gallery.collection.scrollToItems(at:[IndexPath(item:i,section:0)],scrollPosition:.nearestHorizontalEdge)
            selectionChanged()
        }
    }
}

extension AppController {
    func openLocalizedReport() {
        guard !busy, let folder = comparisonFolder, let archive = reviewArchive else { return }
        do {
            let html = try localizedReportHTML(review:Data(contentsOf:folder.appendingPathComponent("review.json")),archive:archive,resources:Bundle.main.resourceURL!)
            // Disposable presentation outside the archive. No media or passwords
            // are embedded. The saved report remains unchanged in its own folder.
            let directory = FileManager.default.temporaryDirectory.appendingPathComponent("wamedia-report-"+UUID().uuidString,isDirectory:true)
            try FileManager.default.createDirectory(at:directory,withIntermediateDirectories:false,attributes:[.posixPermissions:0o700])
            let url = directory.appendingPathComponent("review.html")
            try Data(html.utf8).write(to:url,options:.withoutOverwriting)
            try FileManager.default.setAttributes([.posixPermissions:0o600],ofItemAtPath:url.path)
            NSWorkspace.shared.open(url)
        } catch { status.stringValue = L("No s’ha pogut llegir l’informe guardat. Pots crear una comparació nova.") }
    }
}
