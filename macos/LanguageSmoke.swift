import AppKit

// Explicit synthetic diagnostic: no broker, Photos, personal archive or
// standard application preferences. Exercises the same live switch as the menu.
private var languageSmokeStage = 0
extension AppController {
    func runLanguageWindowSmoke() {
        let values = ["ca","es","en","ca"]
        let expected = values[languageSmokeStage]
        precondition(L10n.language == expected)
        let preferencesBefore = L10n.preference
        let cancelled = SettingsWindow()
        precondition(NSApp.mainMenu?.items.first?.submenu?.items.first?.title == L("Configuració…"))
        precondition(NSApp.mainMenu?.items.first?.submenu?.items.first?.keyEquivalent == ",")
        let cancelTimer = Timer(timeInterval:0.1,repeats:false) { _ in
            if let i=CommandLine.arguments.firstIndex(of:"--language-window-smoke"),CommandLine.arguments.count>i+1,
               let view = cancelled.window.contentView, let bitmap = view.bitmapImageRepForCachingDisplay(in:view.bounds) {
                view.layoutSubtreeIfNeeded(); view.cacheDisplay(in:view.bounds,to:bitmap)
                if let data=bitmap.representation(using:.png,properties:[:]) {
                    try? data.write(to:URL(fileURLWithPath:CommandLine.arguments[i+1]+"-settings-"+expected+".png"))
                }
            }
            cancelled.language.selectItem(at:3); cancelled.cancel()
        }
        RunLoop.main.add(cancelTimer,forMode:.modalPanel)
        precondition(cancelled.run() == nil && L10n.preference == preferencesBefore)
        precondition(compareButton.title == L("Comparar amb Fotos"))
        let source: [[String:Any]] = [
            ["relative":"invented-one.png","size":3,"sha256":"aaa","kind":"png","asset":"aaa:3","decision":"keep","keep":true,"photos_receipt_state":"verified_import"],
            ["relative":"invented-two.png","size":4,"sha256":"bbb","kind":"png","asset":"bbb:4","decision":"reject","keep":false],
            ["relative":"invented-three.png","size":5,"sha256":"ccc","kind":"png","asset":"ccc:5","decision":"doubt","keep":false]]
        reviewRows = comparisonReviewRows(source,previous:source,sameArchive:true)
        selected = "/private/tmp/wamedia-invented-language-archive"
        languageView = (3,"",nil); restoreLanguageView()
        precondition(filteredRows.count == 1 && filteredRows[0]["keep"] as? Bool == true)
        precondition(reviewRows.map { $0["decision"] as? String } == ["keep","reject","doubt"])
        precondition(reviewRows[0]["photos_receipt_state"] as? String == "verified_import")
        precondition(sidebar.rows.count > 0 && filter.itemTitle(at:3) == L("Per conservar"))
        let other = expected == "es" ? "en" : "es"
        busy = true; precondition(!applyLanguage(other)); busy = false
        aiBusy = true; precondition(!applyLanguage(other)); aiBusy = false
        precondition(L10n.language == expected)
        DispatchQueue.main.asyncAfter(deadline:.now()+0.2) {
            if let i=CommandLine.arguments.firstIndex(of:"--language-window-smoke"),CommandLine.arguments.count>i+1 {
                self.capture(URL(fileURLWithPath:CommandLine.arguments[i+1]+"-"+expected+".png"))
            }
            languageSmokeStage += 1
            if languageSmokeStage < values.count {
                let settings = SettingsWindow()
                let applyTimer = Timer(timeInterval:0.1,repeats:false) { _ in
                    settings.language.selectItem(at:settings.options.firstIndex(of:values[languageSmokeStage])!)
                    settings.apply()
                }
                RunLoop.main.add(applyTimer,forMode:.modalPanel)
                precondition(self.applyLanguage(settings.run()!))
            } else {
                precondition(L10n.preferences.string(forKey:L10n.preferenceKey) == "ca")
                print("Settings Apply/Cancel, language switching ca-es-en-ca, busy guards, selection filter and receipt identity passed with invented data.")
                NSApp.terminate(nil)
            }
        }
    }
}
