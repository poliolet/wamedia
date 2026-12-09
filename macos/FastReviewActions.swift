import AppKit

extension AppController {
    func makeReviewActions() -> NSView {
        let actions:[(String,Selector)] = [(L("Revisió ràpida"),#selector(startFastReview)),(L("Continuar"),#selector(continueFastReview)),(L("Revisat fins ací…"),#selector(markReviewedRange)),(L("Desfer"),#selector(undoReview)),(L("Buscar duplicats…"),#selector(scanDuplicates)),(L("Veure grups"),#selector(inspectDuplicates))]
        reviewButtons = actions.map { button($0.0,$0.1) }
        let stack=NSStackView(views:[row(Array(reviewButtons.prefix(4))),row(Array(reviewButtons.dropFirst(4)))]);stack.orientation = .vertical;stack.alignment = .leading;stack.spacing=6;return stack
    }
    @objc func startFastReview() {
        guard !busy, let selected = selected else { return }
        let revisit = [3,7,8,9].contains(filter.indexOfSelectedItem)
        let queue = filteredRows.filter { revisit || ($0["decision"] as? String ?? "pending") == "pending" || ($0["duplicate"] as? [String:Any])?["conflict"] as? Bool == true }.compactMap { $0["asset"] as? String }
        guard !queue.isEmpty else { return }
        reviewOpenRequested = true; keepRows = []
        launch(["operation":"preservation_review_start","archive":selected,"queue":queue,"source":filter.titleOfSelectedItem ?? L("Revisió")],state:"review")
    }
    @objc func continueFastReview() {
        guard !busy else { return }
        reviewOpenRequested = true
        if (reviewSession["queue"] as? [String] ?? []).isEmpty { startFastReview() } else { showFastReview() }
    }
    func showFastReview() {
        guard !busy, reviewOpenRequested else { return }
        let queue = reviewSession["queue"] as? [String] ?? [], cursor = reviewSession["cursor"] as? Int ?? 0
        guard !queue.isEmpty else { return }
        if fastReview == nil { fastReview = FastReviewController(); fastReview?.onAction = { [weak self] in self?.fastAction($0) }; fastReview?.onClose = { [weak self] in self?.reviewOpenRequested = false } }
        var item = cursor < queue.count ? reviewRows.first { $0["asset"] as? String == queue[cursor] } : nil
        item=duplicateRepresentative(item,in:reviewRows)
        fastReview?.show(item,archive:reviewArchive,cursor:cursor,total:queue.count,source:reviewSession["source"] as? String ?? "")
    }
    func sendReview(_ fields:[String:Any]) {
        guard !busy, let selected = selected else { return }
        var request = fields; request["operation"] = "preservation_review_action"; request["archive"] = selected; request["id"] = UUID().uuidString.lowercased()
        keepRows = []; launch(request,state:"review")
    }
    func fastAction(_ action:String) {
        let queue = reviewSession["queue"] as? [String] ?? [], cursor = reviewSession["cursor"] as? Int ?? 0
        if action == "copies" {
            let row = cursor<queue.count ? reviewRows.first { $0["asset"] as? String==queue[cursor] }:nil
            loadDuplicateGroups(focus:(row?["duplicate"] as? [String:Any])?["id"] as? String);return
        }
        if action == "undo" { undoReview(); return }
        if ["previous","next"].contains(action) {
            sendReview(["action":"move","cursor":max(0,min(queue.count,cursor+(action == "next" ? 1 : -1)))]); return
        }
        guard cursor < queue.count else { return }
        sendReview(["action":"decide","asset":queue[cursor],"decision":action,"advance":true])
    }
    @objc func undoReview() {
        guard !busy, let selected = selected else { return }; keepRows = []
        launch(["operation":"preservation_review_undo","archive":selected],state:"review")
    }
    @objc func markReviewedRange() {
        guard !busy, let selected = selected, let index = gallery.selectedIndex, index < filteredRows.count else { status.stringValue = L("Selecciona l’última foto del tram que has revisat."); return }
        let rows = Array(filteredRows.prefix(index+1)), queue = rows.compactMap { $0["asset"] as? String }
        let count = rows.filter { ($0["decision"] as? String ?? "pending") == "pending" }.count
        guard count > 0 else { status.stringValue = L("Aquest tram ja té decisions."); return }
        let alert = NSAlert(); alert.messageText = L("Has revisat aquest tram?")
        alert.informativeText = L("De {0} a {1} en la vista actual: {2} pendents passaran a «No conservar». Conservar i Dubte es mantenen. Pots desfer el lot; no s’esborra res.", rows.first?["display_name"] ?? L("inici"), rows.last?["display_name"] ?? L("final"), count)
        alert.addButton(withTitle:L("Sí, marcar el tram")); alert.addButton(withTitle:L("Cancel·lar"))
        guard alert.runModal() == .alertFirstButtonReturn else { return }
        keepRows = []
        // One operation freezes the exact visible interval and commits its decisions.
        launch(["operation":"preservation_review_range","archive":selected,"queue":queue,"source":filter.titleOfSelectedItem ?? L("Tram"),"id":UUID().uuidString.lowercased(),"confirm":true],state:"review")
    }
}
