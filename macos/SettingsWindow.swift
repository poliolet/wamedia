import AppKit

// Preferences are committed only by Apply. Closing or cancelling never writes.
// This modal window leaves the archive and review state owned by AppController.
final class SettingsWindow: NSObject, NSWindowDelegate {
    let window = NSPanel(contentRect:NSRect(x:0,y:0,width:540,height:270),styleMask:[.titled,.closable],backing:.buffered,defer:false)
    let language = NSPopUpButton(frame:.zero,pullsDown:false)
    let options = ["system","ca","es","en"]
    private(set) var choice: String?
    override init() {
        super.init()
        window.title = L("Configuració"); window.isReleasedWhenClosed = false; window.delegate = self
        let heading = NSTextField(labelWithString:L("General")); heading.font = .systemFont(ofSize:16,weight:.semibold)
        let caption = NSTextField(labelWithString:L("Idioma de l’app"))
        language.addItems(withTitles:[L("Idioma del sistema"),"Català","Español","English"])
        language.selectItem(at:options.firstIndex(of:L10n.preference) ?? 0)
        language.setAccessibilityLabel(L("Idioma de l’app"))
        language.widthAnchor.constraint(equalToConstant:260).isActive = true
        let row = NSStackView(views:[caption,language]); row.orientation = .horizontal; row.spacing = 20
        let help = NSTextField(wrappingLabelWithString:L("Tria l’idioma. La finestra s’actualitzarà ara, sense canviar les seleccions ni els comprovants. Els diàlegs de macOS poden seguir l’idioma del sistema."))
        help.textColor = .secondaryLabelColor; help.font = .systemFont(ofSize:12)
        help.widthAnchor.constraint(equalToConstant:492).isActive = true
        let cancel = NSButton(title:L("Cancel·lar"),target:self,action:#selector(cancel)); cancel.bezelStyle = .rounded; cancel.keyEquivalent = "\u{1b}"
        let apply = NSButton(title:L("Aplicar"),target:self,action:#selector(apply)); apply.bezelStyle = .rounded; apply.keyEquivalent = "\r"
        let actions = NSStackView(views:[cancel,apply]); actions.orientation = .horizontal; actions.spacing = 8
        let content = NSStackView(views:[heading,row,help,actions]); content.orientation = .vertical; content.alignment = .leading; content.spacing = 20
        content.translatesAutoresizingMaskIntoConstraints = false; window.contentView!.addSubview(content)
        NSLayoutConstraint.activate([content.leadingAnchor.constraint(equalTo:window.contentView!.leadingAnchor,constant:24),content.topAnchor.constraint(equalTo:window.contentView!.topAnchor,constant:24)])
    }
    func run() -> String? {
        window.center(); window.makeKeyAndOrderFront(nil)
        NSApp.runModal(for:window)
        window.orderOut(nil)
        return choice
    }
    @objc func apply() { choice = options[language.indexOfSelectedItem]; NSApp.stopModal(withCode:.OK) }
    @objc func cancel() { choice = nil; NSApp.stopModal(withCode:.cancel) }
    func windowShouldClose(_ sender:NSWindow) -> Bool { cancel(); return true }
}
