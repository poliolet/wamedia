import AppKit

extension AppController {
    func makeAIActions() -> NSView {
        aiButtons = [button(L("IA local…"),#selector(configureAI)),button(L("Model…"),#selector(downloadAIModel)),button(L("Analitzar fins a 20"),#selector(analyseAI)),button(L("Etiqueta incorrecta"),#selector(correctAI))]
        hideAI.target = self; hideAI.action = #selector(toggleHideAI)
        aiSummary.font = .systemFont(ofSize:11); aiSummary.textColor = .secondaryLabelColor
        aiStopButton = button(L("Pausar IA"),#selector(stopAI)); aiStopButton.isHidden = true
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
                if event["type"] as? String == "preservation_progress" { self.aiSummary.stringValue = L("IA local · {0} / {1} · pots continuar revisant", data["done"] ?? 0, data["total"] ?? 0); self.aiSummary.isHidden = false }
                if event["type"] as? String == "error" { self.status.stringValue = L("IA aturada: {0}. Les decisions es conserven.", data["code"] ?? "AI_WORKER_FAILED") }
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
        } catch { aiBridge = nil; aiBusy = false; status.stringValue = L("No s’ha pogut iniciar la prova IA."); refreshControls() }
    }
    @objc func stopAI() { aiBridge?.stop(); aiSummary.stringValue = L("Pausant IA; els resultats acabats es conserven.") }
    @objc func toggleHideAI() {
        if hideAI.state == .on {
            let alert = NSAlert(); alert.messageText = L("Amagar suggeriments experimentals?")
            alert.informativeText = L("El model pot confondre records amb memes. Només s’amaguen en la galeria; continuen a Suggeriments d’IA i no compten com a revisats. Conservar i Dubte es mantenen visibles. La cua ràpida en curs no canvia.")
            alert.addButton(withTitle:L("Amagar en la galeria")); alert.addButton(withTitle:L("Cancel·lar"))
            if alert.runModal() != .alertFirstButtonReturn { hideAI.state = .off }
        }
        filterReview()
    }
    @objc func configureAI() {
        guard !busy, let selected = selected else { return }
        let alert = NSAlert(); alert.messageText = aiEnabled ? L("IA local experimental activada") : L("Prova opcional d’IA local")
        alert.informativeText = L("Classifica imatges estàtiques en lots de fins a 20. No decideix què és important per a tu ni detecta reenviaments massius. Vídeos i animacions queden sense analitzar. No envia les imatges a Internet.\n\nAquesta versió reutilitza l’entorn MLX revisat de la prova local (carpeta amb runtime i model). Encara no és un instal·lador general per a altres Mac. La qualitat no està validada per descartar records.")
        alert.addButton(withTitle:aiEnabled ? L("Desactivar IA") : L("Seleccionar entorn revisat…")); alert.addButton(withTitle:L("Cancel·lar"))
        guard alert.runModal() == .alertFirstButtonReturn else { return }
        if aiEnabled { launchAI(["operation":"preservation_ai_configure","archive":selected,"enabled":false],state:"ai"); return }
        let panel = NSOpenPanel(); panel.canChooseDirectories = true; panel.canChooseFiles = false; panel.allowsMultipleSelection = false
        panel.message = L("Selecciona l’entorn IA local revisat que conté runtime/bin/python i model. No selecciones backups ni exports.")
        panel.beginSheetModal(for:window) { result in
            guard result == .OK, let root = panel.url else { return }
            self.launchAI(["operation":"preservation_ai_configure","archive":selected,"enabled":true,"experimental_confirm":true,"root":root.resolvingSymlinksInPath().path],state:"ai")
        }
    }
    @objc func downloadAIModel() {
        guard !busy, aiEnabled, let selected = selected else { return }
        let alert = NSAlert(); alert.messageText = L("Model local opcional · Qwen3.5-4B")
        alert.informativeText = L("Descarrega aproximadament 3,1 GB de pesos fixats i verificats per SHA-256 des de Hugging Face. Cal Apple Silicon i l’entorn MLX revisat; la inferència es limita a 6 GiB de memòria del model. La disponibilitat real depén de la memòria lliure.\n\nPots pausar i reprendre la descàrrega. No s’envien fotos ni decisions. Consulta la llicència i les condicions del model abans de descarregar.")
        alert.addButton(withTitle:L("Descarregar model verificat")); alert.addButton(withTitle:L("Llicència i fitxa del model")); alert.addButton(withTitle:L("Cancel·lar"))
        let response = alert.runModal()
        if response == .alertSecondButtonReturn { NSWorkspace.shared.open(URL(string:"https://huggingface.co/mlx-community/Qwen3.5-4B-MLX-4bit/tree/32f3e8ecf65426fc3306969496342d504bfa13f3")!); return }
        guard response == .alertFirstButtonReturn else { return }
        launchAI(["operation":"preservation_ai_download","archive":selected,"confirm":true],state:"ai-download")
    }
    @objc func analyseAI() {
        guard !busy, let selected = selected else { return }
        guard aiEnabled else { configureAI(); return }
        let assets = filteredRows.filter { ($0["decision"] as? String ?? "pending") == "pending" && ((($0["ai"] as? [String:Any])?.isEmpty ?? true) || ($0["ai"] as? [String:Any])?["state"] as? String == "error") }.prefix(20).compactMap { $0["asset"] as? String }
        guard !assets.isEmpty else { status.stringValue = L("No hi ha imatges pendents sense analitzar en aquesta vista. Els formats no compatibles continuen revisables manualment."); return }
        let alert = NSAlert(); alert.messageText = L("Analitzar aquest lot amb IA local?")
        alert.informativeText = L("Fins a {0} elements de la vista actual. Els resultats són suggeriments experimentals i es guarden al Mac. Pots pausar; els resultats acabats es conserven. No es modifica cap decisió ni fitxer.", assets.count)
        alert.addButton(withTitle:L("Analitzar localment")); alert.addButton(withTitle:L("Cancel·lar"))
        guard alert.runModal() == .alertFirstButtonReturn else { return }
        launchAI(["operation":"preservation_ai_run","archive":selected,"assets":assets,"confirm":true],state:"ai")
    }
    @objc func correctAI() {
        guard !busy, let selected = selected, let index = gallery.selectedIndex, index < filteredRows.count,
              let asset = filteredRows[index]["asset"] as? String else { return }
        launchAI(["operation":"preservation_ai_correct","archive":selected,"asset":asset],state:"ai")
    }
}
