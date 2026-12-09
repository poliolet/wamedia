import AppKit

// One representative per confirmed group; all original files and decisions
// remain available in the group viewer. No perceptual match is auto-confirmed.
final class DuplicateReviewController: NSObject {
    let window=NSWindow(contentRect:NSRect(x:0,y:0,width:1050,height:720),styleMask:[.titled,.closable,.resizable],backing:.buffered,defer:false)
    let heading=NSTextField(wrappingLabelWithString:"")
    let summary=NSTextField(wrappingLabelWithString:"")
    let detail=NSTextField(wrappingLabelWithString:"")
    let gallery=Gallery()
    var groups:[[String:Any]]=[]
    var cursor=DuplicateReviewCursor()
    var index:Int { cursor.index }
    var mergePicker:NSPopUpButton?
    var mergeGallery:Gallery?
    var onMerge:(([String],String?)->Void)?
    var onConfirm:((String,Bool,String?)->Void)?
    var variant=DuplicateVariantChoice()
    var mergeVariant=DuplicateVariantChoice()
    let variantStatus=NSTextField(wrappingLabelWithString:"")
    let mergeVariantStatus=NSTextField(wrappingLabelWithString:"")
    private var busy=false
    var archive:URL?
    var controls:[NSButton]=[]
    override init() {
        super.init();window.isReleasedWhenClosed=false;window.title=L("Revisar duplicats");window.minSize=NSSize(width:800,height:600)
        heading.font = .systemFont(ofSize:18,weight:.semibold)
        let actions=[(L("← Grup anterior"),"previous"),(L("Són la mateixa imatge · Agrupar"),"confirm"),(L("Mantindre separades"),"dismiss"),(L("Grup següent →"),"next"),(L("Criteri…"),"criterion"),(L("Comparar amb un altre grup…"),"merge")]
        for (text,key) in actions { let b=NSButton(title:text,target:self,action:#selector(clicked(_:)));b.identifier = .init(key);controls.append(b) }
        let stack=NSStackView(views:[heading,summary,detail,gallery.scroll,variantStatus,NSStackView(views:Array(controls.prefix(4))),NSStackView(views:Array(controls.dropFirst(4)))])
        stack.orientation = .vertical;stack.alignment = .leading;stack.spacing=12
        pin(stack,in:window.contentView!,insets:NSEdgeInsets(top:16,left:16,bottom:16,right:16))
        detail.widthAnchor.constraint(equalTo:stack.widthAnchor).isActive=true
        summary.widthAnchor.constraint(equalTo:stack.widthAnchor).isActive=true
        gallery.scroll.widthAnchor.constraint(equalTo:stack.widthAnchor).isActive=true
        gallery.scroll.heightAnchor.constraint(greaterThanOrEqualToConstant:380).isActive=true
        gallery.editable=false
        gallery.onSelect={ [weak self] in self?.chooseVariant() }
    }
    func show(_ values:[[String:Any]],archive:URL?,focus:String?=nil) {
        groups=values;self.archive=archive
        cursor.replace(values.compactMap { $0["id"] as? String },focus:focus)
        render();if !window.isVisible { window.center() };window.makeKeyAndOrderFront(nil)
    }
    func setBusy(_ busy:Bool) {
        self.busy=busy;gallery.collection.isSelectable = !busy
        for button in controls {
            let key=button.identifier?.rawValue ?? ""
            let valid=key=="criterion" || (key=="previous" ? index>0 : (index<groups.count && (key != "merge" || groups.count>1)))
            button.isEnabled = !busy && valid
        }
    }
    func saveFailed() { cursor.failed() }
    func render() {
        guard index<groups.count else { heading.stringValue=cursor.finished ? L("Has arribat al final dels grups") : L("No hi ha grups pendents o confirmats");detail.stringValue=L("Pots tornar al grup anterior o tancar aquesta finestra. Les decisions guardades es conserven; no s’ha esborrat res.");gallery.setRows([],archive:archive);variantStatus.stringValue="";setBusy(false);return }
        let g=groups[index], confirmed=g["state"] as? String=="confirmed"
        heading.stringValue="\(confirmed ? L("Grup confirmat") : L("Possible duplicat")) · \(index+1) / \(groups.count)"
        detail.stringValue=L("Revisa totes les variants (doble clic per ampliar). Confirma només si són la mateixa imatge, sense retalls ni edicions diferents. Un clic tria la versió amb ★; doble clic també l’amplia. Es guarda en confirmar el grup i serà la còpia usada si marques el grup per conservar. Per defecte proposem la de més píxels. Les decisions anteriors es mantenen; si hi ha conflicte, caldrà decidir el grup. «Mantindre separades» desfà l’agrupació, no les decisions que hages pres després. No s’esborra res.")
        variant.load(g["items"] as? [[String:Any]] ?? [],representative:g["representative"] as? String)
        gallery.setRows(variant.decorated,archive:archive)
        variantStatus.stringValue=L("★ Versió proposada o guardada. Pots triar-ne una altra abans de confirmar.")
        setBusy(false)
        controls[1].title=confirmed ? L("Grup confirmat · Següent") : L("Són la mateixa imatge · Agrupar")
    }
    func chooseVariant() {
        guard !busy,variant.select(gallery.selectedIndex) else { return }
        updateVariantCards(gallery,choice:variant)
        variantStatus.stringValue=L("★ Nova versió triada. Prem confirmar per guardar-la; encara no s’ha canviat el grup.")
        controls[1].title=L("Confirmar aquesta versió · Següent")
    }
    func updateVariantCards(_ gallery:Gallery,choice:DuplicateVariantChoice) {
        gallery.rows=choice.decorated
        // Update badges in place: keep selection, scroll and preview intact.
        for path in gallery.collection.indexPathsForVisibleItems() {
            guard gallery.rows.indices.contains(path.item),let card=gallery.collection.item(at:path) as? MediaCard else { continue }
            card.duplicateBadge.stringValue=gallery.rows[path.item]["duplicate_caption"] as? String ?? ""
            card.view.setAccessibilityLabel(gallery.rows[path.item]["display_name"] as? String ?? L("Variant"))
            card.view.toolTip=gallery.rows[path.item]["display_name"] as? String
        }
    }
    @objc func clicked(_ button:NSButton) {
        guard !busy else { return }

        if button.identifier?.rawValue == "criterion" {
            let alert=NSAlert();alert.messageText=L("Semblança visual: criteri conservador")
            alert.informativeText=L("Per proposar un grup exigim una diferència mitjana de color de com a màxim 6/255, diferència local de 24/255, diferència de proporció de 0,003 i un patró d’estructura amb com a màxim 3 diferències de 64. Totes les parelles del grup han de complir-ho.\n\nAixò no prova que siguen idèntiques: poden passar desapercebuts canvis menuts. Confirma el grup només després de revisar les variants. Vídeos i animacions no s’agrupen visualment.")
            alert.addButton(withTitle:L("Entés"));alert.runModal();return
        }
        if button.identifier?.rawValue == "previous" { cursor.move(-1);render();return }
        guard index<groups.count else { return }
        switch button.identifier?.rawValue {
        case "next": cursor.move(1);render()
        case "confirm": if let id=cursor.current { cursor.beginSaving();onConfirm?(id,true,variant.representative) }
        case "dismiss": if let id=cursor.current { cursor.beginSaving();onConfirm?(id,false,nil) }
        case "merge": compareGroups()
        default:break
        }
    }

    @objc func updateMergePreview() {
        guard index<groups.count,let target=mergePicker?.selectedItem?.representedObject as? String,
              let other=groups.firstIndex(where: { $0["id"] as? String==target }) else { return }
        let rows=[index,other].flatMap { n -> [[String:Any]] in
            (groups[n]["items"] as? [[String:Any]] ?? []).map { item in
                var row=item
                row["display_name"]=L("Grup {0} · {1} × {2}", n+1, item["width"] ?? 0, item["height"] ?? 0)
                row["duplicate_origin"]=L("Grup {0} · ", n+1)
                row["duplicate_caption"]=row["display_name"]
                return row
            }
        }
        // Preserve the current group's chosen version as the explicit default
        // when joining; do not silently replace a human choice by pixel rank.
        mergeVariant.load(rows,representative:variant.representative)
        mergeGallery?.setRows(mergeVariant.decorated,archive:archive)
        mergeVariantStatus.stringValue=L("★ Partim de la versió del grup actual. Clica qualsevol variant per triar la còpia del grup unit.")
    }
    func compareGroups() {
        guard let source=cursor.current,groups.count>1 else { return }
        let picker=NSPopUpButton();mergePicker=picker
        for (n,g) in groups.enumerated() where g["id"] as? String != source {
            picker.addItem(withTitle:L("Grup {0} · {1} còpies · {2}", n+1, (g["items"] as? [Any])?.count ?? 0, g["state"] as? String == "confirmed" ? L("confirmat"):L("pendent")))
            picker.lastItem?.representedObject=g["id"]
        }
        picker.target=self;picker.action=#selector(updateMergePreview)
        let preview=Gallery();preview.editable=false;mergeGallery=preview
        preview.onSelect={ [weak self,weak preview] in
            guard let self=self,let preview=preview,self.mergeVariant.select(preview.selectedIndex) else { return }
            self.updateVariantCards(preview,choice:self.mergeVariant)
            self.mergeVariantStatus.stringValue=L("★ Aquesta serà la versió del grup unit si confirmes la unió.")
        }
        let alert=NSAlert();alert.messageText=L("Comparar i unir dos grups")
        alert.informativeText=L("Tria l’altre grup i revisa TOTES les variants (doble clic per ampliar). Confirma només si són la mateixa imatge. Usarem la versió amb ★, que pots canviar amb un clic; les marques anteriors i les còpies guardades no canvien. Decisions contradictòries requeriran revisió. No s’esborra res.")
        let stack=NSStackView(views:[picker,preview.scroll,mergeVariantStatus]);stack.orientation = .vertical;stack.spacing=12
        stack.frame=NSRect(x:0,y:0,width:860,height:450)
        preview.scroll.widthAnchor.constraint(equalToConstant:860).isActive=true
        preview.scroll.heightAnchor.constraint(equalToConstant:370).isActive=true
        alert.accessoryView=stack;alert.addButton(withTitle:L("Són la mateixa imatge · Unir grups"));alert.addButton(withTitle:L("Cancel·lar"))
        updateMergePreview()
        let response=alert.runModal(),target=picker.selectedItem?.representedObject as? String
        preview.previewWindow?.close();preview.previewView?.close();mergeGallery=nil;mergePicker=nil
        guard response == .alertFirstButtonReturn,let target=target else { return }
        cursor.beginSaving(removing:[target]);onMerge?([source,target],mergeVariant.representative)
    }

}

extension AppController {
    @objc func scanDuplicates() {
        guard !busy,let selected=selected else { return }
        let alert=NSAlert();alert.messageText=L("Buscar fotos repetides en aquest arxiu?")
        alert.informativeText=L("Compararem localment les fotos estàtiques i les seues resolucions. Les còpies exactes ja estan deduplicades. Les semblances es proposaran per confirmar: cap selecció canvia durant l’anàlisi. Vídeos, animacions i casos no compatibles continuen separats. Pots pausar i reprendre la cerca. No s’accedeix a Fotos ni a iCloud.")
        alert.addButton(withTitle:L("Buscar duplicats"));alert.addButton(withTitle:L("Cancel·lar"))
        guard alert.runModal() == .alertFirstButtonReturn else { return }
        duplicateGroups=[]
        launch(["operation":"preservation_duplicates_scan","archive":selected,"confirm":true],state:"duplicates")
    }
    @objc func inspectDuplicates() { loadDuplicateGroups() }
    func loadDuplicateGroups(focus:String?=nil) {
        guard !busy,let selected=selected else { return }
        duplicateFocus=focus;duplicateGroups=[]
        launch(["operation":"preservation_duplicates_list","archive":selected],state:"duplicates")
    }
    func presentDuplicateGroups() {
        if duplicateReview==nil {
            duplicateReview=DuplicateReviewController()
            duplicateReview?.onMerge={ [weak self] ids,representative in
                guard let self=self,!self.busy,let selected=self.selected else { return }
                self.duplicateFocus=nil;self.duplicateGroups=[]
                self.launch(["operation":"preservation_duplicates_merge","archive":selected,"groups":ids,"representative":representative.map { $0 as Any } ?? NSNull(),"confirm":true],state:"duplicates")
            }
            duplicateReview?.onConfirm={ [weak self] id,enabled,representative in
                guard let self=self,!self.busy,let selected=self.selected else { return }
                self.duplicateFocus=id;self.duplicateGroups=[]
                self.launch(["operation":"preservation_duplicates_confirm","archive":selected,"group":id,"enabled":enabled,"representative":representative.map { $0 as Any } ?? NSNull(),"confirm":true],state:"duplicates")
            }
        }
        duplicateReview?.summary.stringValue=duplicateSummary
        duplicateReview?.show(duplicateGroups,archive:reviewArchive,focus:duplicateFocus);duplicateFocus=nil
        loadChoices();duplicateReview?.setBusy(busy)
    }
}
