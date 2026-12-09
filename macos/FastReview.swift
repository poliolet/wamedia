import AppKit
import Quartz

final class ReviewWindow: NSWindow {
    var action: ((String)->Void)?
    func reviewAction(for event:NSEvent) -> String? {
        guard event.type == .keyDown, !event.modifierFlags.contains(.control), !event.modifierFlags.contains(.option) else { return nil }
        // Static labels and Quick Look's read-only text can become first
        // responder. Only an editable responder should suppress review keys.
        let typing:Bool
        if let text=firstResponder as? NSTextView { typing=text.isEditable }
        else if let field=firstResponder as? NSTextField { typing=field.isEditable }
        else { typing=false }
        return reviewKey(event.charactersIgnoringModifiers?.lowercased() ?? "",command:event.modifierFlags.contains(.command),repeated:event.isARepeat,typing:typing,sheet:attachedSheet != nil)
    }
    override func sendEvent(_ event: NSEvent) {
        if let actionName=reviewAction(for:event) { action?(actionName);return }
        super.sendEvent(event)
    }
}
final class FastReviewController: NSObject, NSWindowDelegate {
    let window: ReviewWindow
    let title = NSTextField(labelWithString:"")
    let detail = NSTextField(wrappingLabelWithString:"")
    let preview = QLPreviewView(frame:.zero,style:.normal)!
    var onAction: ((String)->Void)?
    var onClose: (() -> Void)?
    var controls: [NSButton] = []
    var hasCopies = false
    var ready = false
    var busy = false
    private var shownURL: URL?
    override init() {
        window = ReviewWindow(contentRect:NSRect(x:0,y:0,width:1000,height:800),styleMask:[.titled,.closable,.resizable],backing:.buffered,defer:false)
        super.init(); window.isReleasedWhenClosed = false; window.delegate = self; window.title = L("Revisió ràpida"); window.minSize = NSSize(width:720,height:600)
        // QLPreviewView.close() is terminal. This controller reuses its window
        // after Gallery/Escape, so retain the renderer until controller teardown.
        preview.shouldCloseWithWindow = false
        preview.autostarts = false
        title.font = .systemFont(ofSize:17,weight:.semibold)
        detail.maximumNumberOfLines = 3
        let buttons = [("←","previous"),(L("C · Conservar"),"keep"),(L("N · No conservar"),"reject"),(L("D · Dubte"),"doubt"),("→","next"),(L("⌘Z · Desfer"),"undo"),(L("Veure còpies"),"copies"),(L("Galeria · Esc"),"close")]
        for (text,key) in buttons { let b = NSButton(title:text,target:self,action:#selector(click(_:))); b.identifier = .init(key); b.bezelStyle = .rounded; controls.append(b) }
        let legend = NSTextField(wrappingLabelWithString:L("C / N / D decideixen i avancen després de guardar. Fletxes: navegar. Espai: reproduir/pausar. «No conservar» no esborra res."))
        let stack = NSStackView(views:[title,detail,preview,NSStackView(views:Array(controls.prefix(5))),NSStackView(views:Array(controls.dropFirst(5))),legend]); stack.orientation = .vertical; stack.alignment = .leading; stack.spacing = 12
        preview.translatesAutoresizingMaskIntoConstraints = false
        pin(stack,in:window.contentView!,insets:NSEdgeInsets(top:16,left:16,bottom:16,right:16))
        detail.widthAnchor.constraint(equalTo:stack.widthAnchor).isActive = true
        preview.widthAnchor.constraint(equalTo:stack.widthAnchor).isActive = true; preview.heightAnchor.constraint(greaterThanOrEqualToConstant:300).isActive = true
        window.action = { [weak self] in self?.perform($0) }
    }
    @objc func click(_ sender:NSButton) { perform(sender.identifier?.rawValue ?? "") }
    func perform(_ action:String) {
        if action == "close" { window.close(); return }
        guard !busy, ready || ["previous","next","undo"].contains(action) else { return }
        onAction?(action)
    }
    func setBusy(_ value:Bool) {
        busy = value
        for button in controls { let key = button.identifier?.rawValue ?? ""; button.isEnabled = key == "close" || (!busy && (key != "copies" || hasCopies) && (ready || ["previous","next","undo"].contains(key))) }
    }
    func show(_ row:[String:Any]?, archive:URL?, cursor:Int,total:Int,source:String,presentWindow:Bool=true) {
        let url = row.flatMap { localMediaURL(archive:archive,relative:$0["relative"] as? String ?? "") }
        ready = url != nil
        hasCopies = row?["duplicate"] != nil
        title.stringValue = row == nil ? (cursor < total ? L("Element no disponible") : L("Cua acabada · {0} elements", total)) : "\(row?["display_name"] ?? L("Fitxer")) · \(cursor+1) / \(total)"
        let state = ["pending":L("Pendent"), "keep":L("Conservar"), "reject":L("No conservar"), "doubt":L("Dubte")][row?["decision"] as? String ?? "pending"] ?? L("Pendent")
        detail.stringValue = row == nil ? L("Pots tornar a la galeria, revisar la selecció i guardar-la per lots.") : "\(L10n.storedLabel(source)) · \(state)\(ready ? "" : L(" · No disponible: navega sense decidir"))"
        if let group=row?["duplicate"] as? [String:Any] {
            detail.stringValue += L(" · {0} còpies · Mostrant la versió triada. La decisió s’aplica al grup.", group["count"] ?? 1)
            if group["conflict"] as? Bool == true { detail.stringValue += L(" Decisions anteriors en conflicte: tria C, N o D per resoldre’l.") }
        }
        if url != shownURL { preview.previewItem = url as NSURL?; shownURL = url }
        setBusy(busy)
        if presentWindow && !window.isVisible { window.center(); window.makeKeyAndOrderFront(nil) }
    }
    deinit { preview.close() }
    func windowWillClose(_ notification:Notification) { onClose?(); preview.previewItem = nil; shownURL = nil }
}
