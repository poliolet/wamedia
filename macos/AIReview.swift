import AppKit

extension AppController {
    func makeAIActions() -> NSView {
        aiButtons = [button("IA local…",#selector(configureAI)),button("Model…",#selector(downloadAIModel)),button("Analitzar fins a 20",#selector(analyseAI)),button("Etiqueta incorrecta",#selector(correctAI))]
        hideAI.target = self; hideAI.action = #selector(toggleHideAI)
        aiSummary.font = .systemFont(ofSize:11); aiSummary.textColor = .secondaryLabelColor
        aiStopButton = button("Pausar IA",#selector(stopAI)); aiStopButton.isHidden = true
        return vstack([row(aiButtons+[aiStopButton]),hideAI],spacing:4)
    }
    func launchAI(_ command:[String:Any],state:String) {
        guard !busy, !aiBusy else { return }
        let archive = selected
        aiBusy = true; refreshControls()
        let runner = Bridge(); aiBridge = runner
        do {
            try runner.start(command,storage:storage,event:{ [weak self] event in
                guard let self = self else { return }
                let data = event["data"] as? [String:Any] ?? [:]
                if event["type"] as? String == "preservation_progress" { self.aiSummary.stringValue = "IA local · \(data["done"] ?? 0) / \(data["total"] ?? 0) · pots continuar revisant"; self.aiSummary.isHidden = false }
                if event["type"] as? String == "error" { self.status.stringValue = "IA aturada: \(data["code"] ?? "AI_WORKER_FAILED"). Les decisions es conserven." }
                if event["type"] as? String == "preservation_ai_updated", archive == self.selected {
                    self.aiEnabled = data["enabled"] as? Bool ?? self.aiEnabled
                    if !self.aiEnabled { self.hideAI.state = .off }
                }
            },finished:{ [weak self] _ in
                guard let self = self else { return }; self.aiBridge = nil; self.aiBusy = false; self.refreshControls()
                if self.quitWhenStopped { if !self.busy { NSApp.terminate(nil) }; return }
                if archive == self.selected {
                    if self.busy { self.aiRefreshPending = true } else { self.loadChoices() }
                }
            })
        } catch { aiBridge = nil; aiBusy = false; status.stringValue = "No s’ha pogut iniciar la prova IA."; refreshControls() }
    }
    @objc func stopAI() { aiBridge?.stop(); aiSummary.stringValue = "Pausant IA; els resultats acabats es conserven." }
    @objc func toggleHideAI() {
        if hideAI.state == .on {
            let alert = NSAlert(); alert.messageText = "Amagar suggeriments experimentals?"
            alert.informativeText = "El model pot confondre records amb memes. Només s’amaguen en la galeria; continuen a Suggeriments d’IA i no compten com a revisats. Conservar i Dubte es mantenen visibles. La cua ràpida en curs no canvia."
            alert.addButton(withTitle:"Amagar en la galeria"); alert.addButton(withTitle:"Cancel·lar")
            if alert.runModal() != .alertFirstButtonReturn { hideAI.state = .off }
        }
        filterReview()
    }
    @objc func configureAI() {
        guard !busy, let selected = selected else { return }
        let alert = NSAlert(); alert.messageText = aiEnabled ? "IA local experimental activada" : "Prova opcional d’IA local"
        alert.informativeText = "Classifica imatges estàtiques en lots de fins a 20. No decideix què és important per a tu ni detecta reenviaments massius. Vídeos i animacions queden sense analitzar. No envia les imatges a Internet.\n\nAquesta versió reutilitza l’entorn MLX revisat de la prova local (carpeta amb runtime i model). Encara no és un instal·lador general per a altres Mac. La qualitat no està validada per descartar records."
        alert.addButton(withTitle:aiEnabled ? "Desactivar IA" : "Seleccionar entorn revisat…"); alert.addButton(withTitle:"Cancel·lar")
        guard alert.runModal() == .alertFirstButtonReturn else { return }
        if aiEnabled { launchAI(["operation":"preservation_ai_configure","archive":selected,"enabled":false],state:"ai"); return }
        let panel = NSOpenPanel(); panel.canChooseDirectories = true; panel.canChooseFiles = false; panel.allowsMultipleSelection = false
        panel.message = "Selecciona l’entorn IA local revisat que conté runtime/bin/python i model. No selecciones backups ni exports."
        panel.beginSheetModal(for:window) { result in
            guard result == .OK, let root = panel.url else { return }
            self.launchAI(["operation":"preservation_ai_configure","archive":selected,"enabled":true,"experimental_confirm":true,"root":root.resolvingSymlinksInPath().path],state:"ai")
        }
    }
    @objc func downloadAIModel() {
        guard !busy, aiEnabled, let selected = selected else { return }
        let alert = NSAlert(); alert.messageText = "Model local opcional · Qwen3.5-4B"
        alert.informativeText = "Descarrega aproximadament 3,1 GB de pesos fixats i verificats per SHA-256 des de Hugging Face. Cal Apple Silicon i l’entorn MLX revisat; la inferència es limita a 6 GiB de memòria del model. La disponibilitat real depén de la memòria lliure.\n\nPots pausar i reprendre la descàrrega. No s’envien fotos ni decisions. Consulta la llicència i les condicions del model abans de descarregar."
        alert.addButton(withTitle:"Descarregar model verificat"); alert.addButton(withTitle:"Llicència i fitxa del model"); alert.addButton(withTitle:"Cancel·lar")
        let response = alert.runModal()
        if response == .alertSecondButtonReturn { NSWorkspace.shared.open(URL(string:"https://huggingface.co/mlx-community/Qwen3.5-4B-MLX-4bit/tree/32f3e8ecf65426fc3306969496342d504bfa13f3")!); return }
        guard response == .alertFirstButtonReturn else { return }
        launchAI(["operation":"preservation_ai_download","archive":selected,"confirm":true],state:"ai-download")
    }
    @objc func analyseAI() {
        guard !busy, let selected = selected else { return }
        guard aiEnabled else { configureAI(); return }
        let assets = filteredRows.filter { ($0["decision"] as? String ?? "pending") == "pending" && ((($0["ai"] as? [String:Any])?.isEmpty ?? true) || ($0["ai"] as? [String:Any])?["state"] as? String == "error") }.prefix(20).compactMap { $0["asset"] as? String }
        guard !assets.isEmpty else { status.stringValue = "No hi ha imatges pendents sense analitzar en aquesta vista. Els formats no compatibles continuen revisables manualment."; return }
        let alert = NSAlert(); alert.messageText = "Analitzar aquest lot amb IA local?"
        alert.informativeText = "Fins a \(assets.count) elements de la vista actual. Els resultats són suggeriments experimentals i es guarden al Mac. Pots pausar; els resultats acabats es conserven. No es modifica cap decisió ni fitxer."
        alert.addButton(withTitle:"Analitzar localment"); alert.addButton(withTitle:"Cancel·lar")
        guard alert.runModal() == .alertFirstButtonReturn else { return }
        launchAI(["operation":"preservation_ai_run","archive":selected,"assets":assets,"confirm":true],state:"ai")
    }
    @objc func correctAI() {
        guard !busy, let selected = selected, let index = gallery.selectedIndex, index < filteredRows.count,
              let asset = filteredRows[index]["asset"] as? String else { return }
        launchAI(["operation":"preservation_ai_correct","archive":selected,"asset":asset],state:"ai")
    }
}
