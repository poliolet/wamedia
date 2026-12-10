import AppKit
import QuickLookThumbnailing

// Presentation only: window chrome for the review library and the extraction
// steps. All operations, confirmations and verification stay in AppController.

func formatted(_ value: Any?) -> String {
    guard let value = value else { return "0" }
    let number: NSNumber
    if let n = value as? NSNumber { number = n } else if let s = value as? String, let i = Int(s) { number = NSNumber(value:i) } else { return "\(value)" }
    let formatter = NumberFormatter(); formatter.numberStyle = .decimal; formatter.locale = L10n.locale
    return formatter.string(from:number) ?? number.stringValue
}

func secondary(_ field: NSTextField, size: CGFloat = 12) -> NSTextField {
    field.font = .systemFont(ofSize:size); field.textColor = .secondaryLabelColor; return field
}

func vstack(_ views: [NSView], spacing: CGFloat) -> NSStackView {
    let stack = NSStackView(views:views); stack.orientation = .vertical; stack.alignment = .leading; stack.spacing = spacing; return stack
}

final class FlippedView: NSView { override var isFlipped: Bool { true } }

func roundedBox(fill: NSColor, radius: CGFloat = 10, border: NSColor? = nil) -> NSBox {
    let box = NSBox(); box.boxType = .custom; box.titlePosition = .noTitle; box.cornerRadius = radius
    box.fillColor = fill; box.borderColor = border ?? .clear; box.borderWidth = border == nil ? 0 : 1
    box.contentViewMargins = .zero; box.translatesAutoresizingMaskIntoConstraints = false
    return box
}

func pin(_ child: NSView, in parent: NSView, insets: NSEdgeInsets) {
    child.translatesAutoresizingMaskIntoConstraints = false; parent.addSubview(child)
    NSLayoutConstraint.activate([child.leadingAnchor.constraint(equalTo:parent.leadingAnchor,constant:insets.left),child.trailingAnchor.constraint(equalTo:parent.trailingAnchor,constant:-insets.right),
        child.topAnchor.constraint(equalTo:parent.topAnchor,constant:insets.top),child.bottomAnchor.constraint(equalTo:parent.bottomAnchor,constant:-insets.bottom)])
}

// MARK: Sidebar

final class Sidebar: NSObject, NSTableViewDataSource, NSTableViewDelegate {
    enum Row { case header(String); case item(id: String, title: String, symbol: String, tint: NSColor?) }
    // Filter ids are the indices of AppController.filter, so saved behaviour is unchanged.
    let rows: [Row] = [
        .header(L("Conservar a Fotos")),
        .item(id:"4",title:L("1. Triar fotos"),symbol:"photo.on.rectangle",tint:wamediaJade),
        .item(id:"3",title:L("2. Revisar selecció"),symbol:"bookmark",tint:wamediaAmber),
        .header(L("Revisió personal")),
        .item(id:"6",title:L("Pendents de revisar"),symbol:"circle",tint:nil),
        .item(id:"7",title:L("Dubte"),symbol:"questionmark.circle",tint:.systemOrange),
        .item(id:"8",title:L("No conservar"),symbol:"minus.circle",tint:.systemGray),
        .header(L("Biblioteca")),
        .item(id:"0",title:L("Ja són a Fotos"),symbol:"checkmark.circle",tint:.systemGreen),
        .item(id:"1",title:L("Pendents de comprovar"),symbol:"icloud",tint:.systemGray),
        .item(id:"2",title:L("Tots"),symbol:"square.grid.2x2",tint:nil),
        .item(id:"5",title:L("Sense coincidència trobada"),symbol:"plus.circle",tint:.systemBlue),
        .item(id:"9",title:L("Suggeriments d’IA"),symbol:"sparkles",tint:.systemPurple),
        .header(L("Arxiu")),
        .item(id:"extract",title:L("Extraure de WhatsApp"),symbol:"tray.and.arrow.down",tint:nil)]
    static var titles: [Int:String] { [9:L("Suggeriments d’IA · revisa abans de decidir"),6:L("Pendents de revisar"),7:L("Dubte"),8:L("No conservar — no s’esborra res"),2:L("Tots"),5:L("Sense coincidència trobada"),0:L("Ja són a Fotos"),1:L("Pendents de comprovar"),4:L("Tria què vols conservar"),3:L("Revisa la teua selecció")] }
    let table = NSTableView()
    let scroll = NSScrollView()
    var counts: [String:String] = [:]
    var onSelect: ((String) -> Void)?
    private var syncing = false
    override init() {
        super.init()
        table.addTableColumn(NSTableColumn(identifier:.init("item"))); table.headerView = nil
        table.style = .sourceList; table.backgroundColor = .clear; table.floatsGroupRows = false
        table.dataSource = self; table.delegate = self; table.focusRingType = .none
        scroll.documentView = table; scroll.drawsBackground = false; scroll.hasVerticalScroller = false
        table.reloadData()
    }
    func numberOfRows(in tableView: NSTableView) -> Int { rows.count }
    func tableView(_ tableView: NSTableView, isGroupRow row: Int) -> Bool { if case .header = rows[row] { return true }; return false }
    func tableView(_ tableView: NSTableView, shouldSelectRow row: Int) -> Bool { !self.tableView(tableView,isGroupRow:row) }
    func tableView(_ tableView: NSTableView, heightOfRow row: Int) -> CGFloat { self.tableView(tableView,isGroupRow:row) ? 30 : 28 }
    func tableView(_ tableView: NSTableView, viewFor tableColumn: NSTableColumn?, row: Int) -> NSView? {
        let cell = NSTableCellView()
        switch rows[row] {
        case .header(let title):
            let text = NSTextField(labelWithString:title); text.font = .systemFont(ofSize:11,weight:.semibold); text.textColor = .secondaryLabelColor
            text.translatesAutoresizingMaskIntoConstraints = false; cell.addSubview(text); cell.textField = text
            NSLayoutConstraint.activate([text.leadingAnchor.constraint(equalTo:cell.leadingAnchor,constant:4),text.bottomAnchor.constraint(equalTo:cell.bottomAnchor,constant:-4)])
        case .item(let id,let title,let name,let tint):
            let image = NSImageView(image:NSImage(systemSymbolName:name,accessibilityDescription:nil) ?? NSImage())
            image.symbolConfiguration = .init(pointSize:13,weight:.regular); if let tint = tint { image.contentTintColor = tint }
            let text = NSTextField(labelWithString:title); text.lineBreakMode = .byTruncatingTail
            let count = NSTextField(labelWithString:counts[id] ?? ""); count.font = .monospacedDigitSystemFont(ofSize:11,weight:.regular); count.textColor = .secondaryLabelColor
            count.alignment = .right; count.setContentCompressionResistancePriority(.required,for:.horizontal)
            for v in [image,text,count] as [NSView] { v.translatesAutoresizingMaskIntoConstraints = false; cell.addSubview(v) }
            cell.imageView = image; cell.textField = text
            NSLayoutConstraint.activate([image.leadingAnchor.constraint(equalTo:cell.leadingAnchor,constant:4),image.centerYAnchor.constraint(equalTo:cell.centerYAnchor),image.widthAnchor.constraint(equalToConstant:18),
                text.leadingAnchor.constraint(equalTo:image.trailingAnchor,constant:6),text.centerYAnchor.constraint(equalTo:cell.centerYAnchor),
                count.leadingAnchor.constraint(greaterThanOrEqualTo:text.trailingAnchor,constant:6),count.trailingAnchor.constraint(equalTo:cell.trailingAnchor,constant:-6),count.centerYAnchor.constraint(equalTo:cell.centerYAnchor)])
        }
        return cell
    }
    func tableViewSelectionDidChange(_ notification: Notification) {
        guard !syncing, table.selectedRow >= 0, case .item(let id,_,_,_) = rows[table.selectedRow] else { return }
        onSelect?(id)
    }
    func select(_ id: String) {
        guard let index = rows.firstIndex(where:{ if case .item(let value,_,_,_) = $0 { return value == id }; return false }) else { return }
        syncing = true; table.selectRowIndexes([index],byExtendingSelection:false); syncing = false
    }
    func setCounts(_ values: [String:String]) {
        counts = values
        let items = IndexSet(rows.indices.filter { if case .item = rows[$0] { return true }; return false })
        syncing = true; table.reloadData(forRowIndexes:items,columnIndexes:[0]); syncing = false
    }
}

// MARK: Inspector

final class Inspector: NSObject {
    let view = NSView()
    let preview = FillImageView()
    let title = NSTextField(labelWithString:"")
    let origin = secondary(NSTextField(labelWithString:L("Rebuda per WhatsApp")))
    let pillIcon = NSImageView()
    let pillText = NSTextField(labelWithString:"")
    let pill = roundedBox(fill:.clear,radius:11)
    let grid = NSGridView(numberOfColumns:2,rows:0)
    let keepSwitch = NSSwitch()
    let details = NSStackView()
    let empty = secondary(NSTextField(wrappingLabelWithString:L("Selecciona una foto o un vídeo per veure’n els detalls. Doble clic per obrir-lo.")),size:13)
    var onKeep: ((Bool) -> Void)?
    private var request: QLThumbnailGenerator.Request?
    private var shownPath: String?
    @objc func keepChanged() { onKeep?(keepSwitch.state == .on) }

    func build(actions: NSView, history: NSView) {
        preview.radius = 8; preview.fill = false; preview.translatesAutoresizingMaskIntoConstraints = false
        preview.heightAnchor.constraint(equalTo:preview.widthAnchor,multiplier:0.75).isActive = true
        title.font = .systemFont(ofSize:15,weight:.semibold); title.lineBreakMode = .byTruncatingTail
        pillText.font = .systemFont(ofSize:12,weight:.medium)
        let pillRow = NSStackView(views:[pillIcon,pillText]); pillRow.spacing = 5; pin(pillRow,in:pill.contentView!,insets:NSEdgeInsets(top:3,left:9,bottom:3,right:10))
        grid.rowSpacing = 5; grid.columnSpacing = 12
        keepSwitch.target = self; keepSwitch.action = #selector(keepChanged)
        let keepBox = roundedBox(fill:wamediaAmber.withAlphaComponent(0.16),radius:8)
        let keepLabel = NSTextField(labelWithString:L("Conservar")); keepLabel.font = .systemFont(ofSize:13,weight:.semibold)
        let keepIcon = NSImageView(image:symbol("bookmark.fill",size:12,color:wamediaAmber) ?? NSImage())
        let spacer = NSView(); spacer.setContentHuggingPriority(.init(1),for:.horizontal)
        let keepRow = NSStackView(views:[keepIcon,keepLabel,spacer,keepSwitch]); keepRow.spacing = 6
        pin(keepRow,in:keepBox.contentView!,insets:NSEdgeInsets(top:8,left:10,bottom:8,right:10))
        details.orientation = .vertical; details.alignment = .leading; details.spacing = 12
        for v in [preview,vstack([title,origin],spacing:1),pill,grid,keepBox,actions] as [NSView] { details.addArrangedSubview(v) }
        for v in [preview,grid,keepBox] { v.widthAnchor.constraint(equalTo:details.widthAnchor).isActive = true }
        (details.arrangedSubviews[1] as? NSStackView)?.alignment = .leading
        let stack = NSStackView(views:[details,empty]); stack.orientation = .vertical; stack.alignment = .leading; stack.spacing = 12
        details.widthAnchor.constraint(equalTo:stack.widthAnchor).isActive = true; empty.widthAnchor.constraint(equalTo:stack.widthAnchor).isActive = true
        for v in [stack,history] { v.translatesAutoresizingMaskIntoConstraints = false; view.addSubview(v) }
        NSLayoutConstraint.activate([stack.leadingAnchor.constraint(equalTo:view.leadingAnchor,constant:16),stack.trailingAnchor.constraint(equalTo:view.trailingAnchor,constant:-16),stack.topAnchor.constraint(equalTo:view.safeAreaLayoutGuide.topAnchor,constant:16),
            history.leadingAnchor.constraint(equalTo:view.leadingAnchor,constant:16),history.trailingAnchor.constraint(equalTo:view.trailingAnchor,constant:-16),history.bottomAnchor.constraint(equalTo:view.bottomAnchor,constant:-16),
            history.topAnchor.constraint(greaterThanOrEqualTo:stack.bottomAnchor,constant:16)])
        show(nil,url:nil,editable:false)
    }
    func show(_ row: [String:Any]?, url: URL?, editable: Bool) {
        details.isHidden = row == nil; empty.isHidden = row != nil
        keepSwitch.isEnabled = editable
        guard let row = row else { replaceInspectorFacts(in:grid,with:[]); cancel(); shownPath = nil; return }
        let kind = row["kind"] as? String ?? ""; let video = ["mp4","mov"].contains(kind)
        title.stringValue = row["display_name"] as? String ?? (video ? L("Vídeo") : L("Foto"))
        let state = mediaStatus(row)
        pillIcon.image = statusSymbol(state,size:12);pillText.stringValue = state.text; pillText.textColor = state.color
        pill.fillColor = state.color.withAlphaComponent(0.14)
        keepSwitch.state = row["keep"] as? Bool == true ? .on : .off
        let size = (row["size"] as? NSNumber)?.int64Value ?? 0
        var facts: [(String,String)] = [(L("Tipus"),(video ? L("Vídeo ") : L("Foto "))+kind.uppercased()),(L("Mida"),localizedBytes(size)),(L("A l’arxiu"),url == nil ? L("No disponible") : L("Verificada"))]
        if let group=row["duplicate"] as? [String:Any] { facts.append((L("Duplicats"), L("{0} còpies · millor resolució", group["count"] ?? 1)));if group["conflict"] as? Bool == true { facts.append((L("Decisions"), L("Conflicte: revisa el grup"))) } }
        let names = (row["photos"] as? [[String:Any]] ?? []).compactMap { $0["filename"] as? String }
        if !names.isEmpty { facts.append((L("A Fotos com a"),names.prefix(2).joined(separator:", ")+(names.count > 2 ? "…" : ""))) }
        let decisions = ["pending":L("Pendent"), "keep":L("Conservar"), "reject":L("No conservar"), "doubt":L("Dubte")]
        if let date = row["photos_verified_at"] as? String, !date.isEmpty { facts.append((L("Còpia a Fotos"), L("Verificada: ")+date)) }
        else if let state = row["photos_receipt_state"] as? String, state != "none" { facts.append((L("Guardat a Fotos"), L("Pendent de reconciliar"))) }
        facts.append((L("Revisió"),decisions[row["decision"] as? String ?? "pending"] ?? L("Pendent")))
        if let proof = row["folder_proof"] as? [String:Any], let date = proof["verified_at"] as? String { facts.append((L("Còpia en carpeta"), L("Verificada: ")+date)) }
        if let ai = row["ai"] as? [String:Any], let state = ai["state"] as? String, state != "complete" { facts.append((L("IA"), state == "error" ? L("Error: continua pendent") : L("Sense analitzar: format no compatible"))) }
        if let ai = row["ai"] as? [String:Any], let prediction = ai["prediction"] as? [String:Any] {
            facts.append((L("IA experimental"), (prediction["types"] as? [String] ?? []).map { L("ai."+$0) }.joined(separator:", ")))
            facts.append((L("Motiu suggerit"), prediction["reason"] as? String ?? ""))
        }
        replaceInspectorFacts(in:grid,with:facts)
        guard url?.path != shownPath else { return }
        cancel(); shownPath = url?.path
        preview.placeholder = true; preview.image = symbol(video ? "play.rectangle" : "photo",size:36,weight:.regular,color:.tertiaryLabelColor)
        guard let url = url else { return }
        let request = QLThumbnailGenerator.Request(fileAt:url,size:CGSize(width:560,height:420),scale:2,representationTypes:.thumbnail); self.request = request
        QLThumbnailGenerator.shared.generateBestRepresentation(for:request) { [weak self] thumbnail, _ in
            guard let thumbnail = thumbnail else { return }
            DispatchQueue.main.async {
                guard let self = self, self.shownPath == url.path else { return }
                self.preview.placeholder = false; self.preview.image = NSImage(cgImage:thumbnail.cgImage,size:.zero); self.request = nil
            }
        }
    }
    private func cancel() { if let request = request { QLThumbnailGenerator.shared.cancel(request) }; request = nil }
}

// MARK: Extraction steps

final class StepCard: NSBox {
    enum State { case done, current, upcoming }
    let badge = roundedBox(fill:.quaternaryLabelColor,radius:14)
    let number = NSTextField(labelWithString:"")
    let check = NSImageView(image:symbol("checkmark",size:12,weight:.bold,color:.white) ?? NSImage())
    let body = NSStackView()
    var state: State = .upcoming { didSet { apply() } }
    init(_ index: Int, title: String, detail: String, controls: [NSView]) {
        super.init(frame:.zero)
        boxType = .custom; titlePosition = .noTitle; cornerRadius = 10; borderWidth = 1; contentViewMargins = .zero; translatesAutoresizingMaskIntoConstraints = false
        number.stringValue = "\(index)"; number.font = .systemFont(ofSize:13,weight:.semibold); number.alignment = .center
        for v in [number,check] { v.translatesAutoresizingMaskIntoConstraints = false; badge.contentView!.addSubview(v)
            NSLayoutConstraint.activate([v.centerXAnchor.constraint(equalTo:badge.centerXAnchor),v.centerYAnchor.constraint(equalTo:badge.centerYAnchor)]) }
        NSLayoutConstraint.activate([badge.widthAnchor.constraint(equalToConstant:28),badge.heightAnchor.constraint(equalToConstant:28)])
        let heading = NSTextField(labelWithString:title); heading.font = .systemFont(ofSize:14,weight:.semibold)
        let text = secondary(NSTextField(wrappingLabelWithString:detail))
        body.orientation = .vertical; body.alignment = .leading; body.spacing = 8
        body.addArrangedSubview(vstack([heading,text],spacing:2)); (body.arrangedSubviews[0] as? NSStackView)?.alignment = .leading
        text.widthAnchor.constraint(equalTo:body.widthAnchor).isActive = true
        for control in controls { body.addArrangedSubview(control); if control is NSTextField { control.widthAnchor.constraint(equalTo:body.widthAnchor).isActive = true } }
        body.setCustomSpacing(12,after:body.arrangedSubviews[0])
        for v in [badge,body] as [NSView] { v.translatesAutoresizingMaskIntoConstraints = false; contentView!.addSubview(v) }
        NSLayoutConstraint.activate([badge.leadingAnchor.constraint(equalTo:contentView!.leadingAnchor,constant:14),badge.topAnchor.constraint(equalTo:contentView!.topAnchor,constant:14),
            body.leadingAnchor.constraint(equalTo:badge.trailingAnchor,constant:14),body.trailingAnchor.constraint(equalTo:contentView!.trailingAnchor,constant:-16),
            body.topAnchor.constraint(equalTo:contentView!.topAnchor,constant:17),body.bottomAnchor.constraint(equalTo:contentView!.bottomAnchor,constant:-16)])
        apply()
    }
    required init?(coder: NSCoder) { fatalError() }
    func apply() {
        number.isHidden = state == .done; check.isHidden = state != .done
        badge.fillColor = state == .done ? wamediaJade : (state == .current ? wamediaJade.withAlphaComponent(0.18) : .quaternaryLabelColor)
        number.textColor = state == .current ? wamediaJade : .secondaryLabelColor
        borderColor = state == .current ? wamediaJade : .separatorColor; borderWidth = state == .current ? 2 : 1
        fillColor = state == .current ? .controlBackgroundColor : NSColor.controlBackgroundColor.withAlphaComponent(0.5)
        alphaValue = state == .upcoming ? 0.6 : 1
    }
}

// MARK: Window assembly

extension NSToolbarItem.Identifier {
    static let archive = Self("archive"), refresh = Self("refresh"), folder = Self("folder"), search = Self("search"), compare = Self("compare"), settings = Self("settings")
}

extension AppController: NSToolbarDelegate {
    func toolbarDefaultItemIdentifiers(_ toolbar: NSToolbar) -> [NSToolbarItem.Identifier] {
        [.sidebarTrackingSeparator,.archive,.refresh,.folder,.flexibleSpace,.search,.compare,.settings]
    }
    func toolbarAllowedItemIdentifiers(_ toolbar: NSToolbar) -> [NSToolbarItem.Identifier] { toolbarDefaultItemIdentifiers(toolbar) }
    func toolbar(_ toolbar: NSToolbar, itemForItemIdentifier id: NSToolbarItem.Identifier, willBeInsertedIntoToolbar flag: Bool) -> NSToolbarItem? {
        let views: [NSToolbarItem.Identifier:(NSView,String)] = [.archive:(archivePicker,L("Arxiu")),.refresh:(refreshButton,L("Actualitzar")),.folder:(finderButton,L("Carpeta d’arxiu")),.search:(search,L("Cerca")),.compare:(compareButton,L("Comparar amb Fotos")),.settings:(settingsButton,L("Configuració"))]
        guard let (view,label) = views[id] else { return nil }
        let item = NSToolbarItem(itemIdentifier:id); item.view = view; item.label = label; item.paletteLabel = label; item.toolTip = label
        return item
    }

    func toolbarButton(_ button: NSButton, symbolName: String) {
        button.image = symbol(symbolName,size:13,weight:.regular); button.imagePosition = .imageOnly; button.toolTip = button.title
        button.setAccessibilityLabel(button.title)
        if #available(macOS 14.0, *) { button.bezelStyle = .toolbar } else { button.bezelStyle = .texturedRounded }
    }

    func assembleWindow() {
        toolbarButton(settingsButton,symbolName:"gearshape"); toolbarButton(refreshButton,symbolName:"arrow.clockwise"); toolbarButton(finderButton,symbolName:"folder")
        compareButton.bezelColor = wamediaJade; compareButton.image = symbol("photo.on.rectangle.angled",size:12,color:.white); compareButton.imagePosition = .imageLeading
        compareButton.contentTintColor = .white
        savePhotosButton.bezelColor = wamediaAmber
        stopButton.controlSize = .small

        let sideController = NSViewController(); sideController.view = makeSidebarView()
        let mainController = NSViewController(); let main = NSView(); mainController.view = main
        tabs.translatesAutoresizingMaskIntoConstraints = false; main.addSubview(tabs)
        NSLayoutConstraint.activate([tabs.leadingAnchor.constraint(equalTo:main.leadingAnchor),tabs.trailingAnchor.constraint(equalTo:main.trailingAnchor),tabs.topAnchor.constraint(equalTo:main.safeAreaLayoutGuide.topAnchor),tabs.bottomAnchor.constraint(equalTo:main.bottomAnchor)])
        let inspectorController = NSViewController(); inspectorController.view = inspector.view
        inspector.build(actions:row([previewButton,revealButton]),history:makeHistoryView())
        inspector.onKeep = { [weak self] keep in
            guard let self = self, let i = self.gallery.selectedIndex, i < self.filteredRows.count, let relative = self.filteredRows[i]["relative"] as? String else { return }
            self.chooseKeep(relative,keep)
        }
        let split = NSSplitViewController()
        let sideItem = NSSplitViewItem(sidebarWithViewController:sideController); sideItem.minimumThickness = 220; sideItem.maximumThickness = 300; sideItem.canCollapse = false
        let mainItem = NSSplitViewItem(viewController:mainController); mainItem.minimumThickness = 540
        let inspectorItem: NSSplitViewItem
        if #available(macOS 14.0, *) { inspectorItem = NSSplitViewItem(inspectorWithViewController:inspectorController) } else { inspectorItem = NSSplitViewItem(viewController:inspectorController) }
        inspectorItem.minimumThickness = 270; inspectorItem.maximumThickness = 340; inspectorItem.canCollapse = false
        split.splitViewItems = [sideItem,mainItem,inspectorItem]
        let frame = window.frame
        window.contentViewController = split; window.setFrame(frame,display:false)
        let toolbar = NSToolbar(identifier:"main"); toolbar.delegate = self; toolbar.displayMode = .iconOnly; toolbar.allowsUserCustomization = false
        window.toolbar = toolbar; window.toolbarStyle = .unified
        sidebar.onSelect = { [weak self] id in
            guard let self = self else { return }
            if id == "extract" { self.showExtractionTab() } else if let index = Int(id) { self.filter.selectItem(at:index); self.showPhotosTab(); self.filterReview() }
        }
    }

    func makeSidebarView() -> NSView {
        let view = NSView()
        status.font = .systemFont(ofSize:12,weight:.medium); status.maximumNumberOfLines = 7
        spinner.controlSize = .small
        let card = roundedBox(fill:NSColor.controlBackgroundColor.withAlphaComponent(0.7),radius:10,border:.separatorColor)
        let stack = NSStackView(views:[status,spinner,stopButton]); stack.orientation = .vertical; stack.alignment = .leading; stack.spacing = 8
        pin(stack,in:card.contentView!,insets:NSEdgeInsets(top:10,left:10,bottom:10,right:10))
        status.widthAnchor.constraint(equalTo:stack.widthAnchor).isActive = true
        spinner.widthAnchor.constraint(equalTo:stack.widthAnchor).isActive = true
        sidebar.scroll.translatesAutoresizingMaskIntoConstraints = false; view.addSubview(sidebar.scroll); view.addSubview(card)
        NSLayoutConstraint.activate([sidebar.scroll.leadingAnchor.constraint(equalTo:view.leadingAnchor),sidebar.scroll.trailingAnchor.constraint(equalTo:view.trailingAnchor),sidebar.scroll.topAnchor.constraint(equalTo:view.safeAreaLayoutGuide.topAnchor,constant:4),
            sidebar.scroll.bottomAnchor.constraint(equalTo:card.topAnchor,constant:-8),
            card.leadingAnchor.constraint(equalTo:view.leadingAnchor,constant:10),card.trailingAnchor.constraint(equalTo:view.trailingAnchor,constant:-10),card.bottomAnchor.constraint(equalTo:view.bottomAnchor,constant:-12)])
        return view
    }

    func makeHistoryView() -> NSView {
        let heading = NSTextField(labelWithString:L("Comparació guardada")); heading.font = .systemFont(ofSize:11,weight:.semibold); heading.textColor = .secondaryLabelColor
        reportPicker.controlSize = .small; reportButton.controlSize = .small; receiptsButton.controlSize = .small
        let separator = NSBox(); separator.boxType = .separator
        let stack = NSStackView(views:[separator,heading,reportPicker,row([reportButton,receiptsButton])]); stack.orientation = .vertical; stack.alignment = .leading; stack.spacing = 8
        for v in [stack.arrangedSubviews[0],reportPicker] { v.widthAnchor.constraint(equalTo:stack.widthAnchor).isActive = true }
        return stack
    }

    func makeReviewView() -> NSView {
        let view = NSView()
        headerTitle.font = .systemFont(ofSize:22,weight:.bold)
        _ = secondary(reviewTotals,size:13); reviewTotals.maximumNumberOfLines = 2
        let header = NSStackView(views:[headerTitle,reviewTotals,reviewProgress,flowHint,makeReviewActions(),makeAIActions(),aiSummary]); header.orientation = .vertical; header.alignment = .leading; header.spacing = 5
        flowHint.font = .systemFont(ofSize:13); flowHint.maximumNumberOfLines = 3
        flowHint.widthAnchor.constraint(equalTo:header.widthAnchor).isActive = true
        let banner = roundedBox(fill:NSColor.systemBlue.withAlphaComponent(0.10),radius:8)
        let info = NSImageView(image:symbol("info.circle",size:13,weight:.regular,color:.systemBlue) ?? NSImage())
        coverage.font = .systemFont(ofSize:12); coverage.textColor = .labelColor; coverage.maximumNumberOfLines = 4
        let bannerRow = NSStackView(views:[info,coverage]); bannerRow.alignment = .top; bannerRow.spacing = 8
        pin(bannerRow,in:banner.contentView!,insets:NSEdgeInsets(top:8,left:10,bottom:8,right:12))
        _ = secondary(selectionNote,size:11); selectionNote.maximumNumberOfLines = 2
        keepCount.font = .systemFont(ofSize:13,weight:.semibold)
        let bar = NSVisualEffectView(); bar.material = .popover; bar.blendingMode = .withinWindow; bar.state = .active
        bar.wantsLayer = true; bar.layer?.cornerRadius = 12; bar.layer?.masksToBounds = true; bar.layer?.borderWidth = 0.5; bar.layer?.borderColor = NSColor.separatorColor.cgColor
        let keepIcon = NSImageView(image:symbol("bookmark.fill",size:12,color:wamediaAmber) ?? NSImage())
        let selectionRow = NSStackView(views:[keepIcon,keepCount,reviewSelectionButton]); selectionRow.spacing = 8
        let actionRow = NSStackView(views:[savePhotosButton,saveFolderButton]); actionRow.spacing = 8
        let barRow = NSStackView(views:[selectionRow,actionRow]); barRow.orientation = .vertical; barRow.spacing = 6
        pin(barRow,in:bar,insets:NSEdgeInsets(top:8,left:14,bottom:8,right:8)); keepBar = bar
        for v in [header,banner,gallery.scroll,selectionNote,bar] as [NSView] { v.translatesAutoresizingMaskIntoConstraints = false; view.addSubview(v) }
        NSLayoutConstraint.activate([header.leadingAnchor.constraint(equalTo:view.leadingAnchor,constant:20),header.trailingAnchor.constraint(lessThanOrEqualTo:view.trailingAnchor,constant:-20),header.topAnchor.constraint(equalTo:view.topAnchor,constant:16),
            banner.leadingAnchor.constraint(equalTo:view.leadingAnchor,constant:20),banner.trailingAnchor.constraint(equalTo:view.trailingAnchor,constant:-20),banner.topAnchor.constraint(equalTo:header.bottomAnchor,constant:12),
            gallery.scroll.leadingAnchor.constraint(equalTo:view.leadingAnchor,constant:16),gallery.scroll.trailingAnchor.constraint(equalTo:view.trailingAnchor,constant:-16),gallery.scroll.topAnchor.constraint(equalTo:banner.bottomAnchor,constant:10),
            gallery.scroll.bottomAnchor.constraint(equalTo:selectionNote.topAnchor,constant:-6),
            selectionNote.leadingAnchor.constraint(equalTo:view.leadingAnchor,constant:20),selectionNote.trailingAnchor.constraint(equalTo:view.trailingAnchor,constant:-20),selectionNote.bottomAnchor.constraint(equalTo:view.bottomAnchor,constant:-10),
            bar.centerXAnchor.constraint(equalTo:gallery.scroll.centerXAnchor),bar.bottomAnchor.constraint(equalTo:gallery.scroll.bottomAnchor,constant:-14)])
        return view
    }

    func makeExtractionView() -> NSView {
        let heading = NSTextField(labelWithString:L("Extraure de WhatsApp")); heading.font = .systemFont(ofSize:22,weight:.bold)
        let lock = NSImageView(image:symbol("lock.fill",size:11,weight:.regular,color:.secondaryLabelColor) ?? NSImage())
        let privacy = row([lock,secondary(NSTextField(labelWithString:L("Tot passa en aquest Mac. La contrasenya no es guarda i no s’esborra res de WhatsApp.")))]); privacy.spacing = 6
        _ = secondary(counts,size:13)
        sourceLabel.font = .systemFont(ofSize:12); sourceLabel.textColor = .secondaryLabelColor
        planText.font = .systemFont(ofSize:12)
        steps = [
            StepCard(1,title:L("Còpia de l’iPhone"),detail:L("Tria una còpia xifrada de Finder acabada: la carpeta que conté Manifest.db."),controls:[chooseButton,sourceLabel]),
            StepCard(2,title:L("Llegir la còpia"),detail:L("Es desxifren temporalment l’índex i la base de WhatsApp per trobar els adjunts. No s’exporten missatges. Si reprens, els fitxers verificats es rellegeixen però no es tornen a copiar."),controls:[row([password,inventoryButton])]),
            StepCard(3,title:L("Què vols exportar?"),detail:L("Tria tots els pendents o un lot. Veuràs quants fitxers i quant espai abans de confirmar."),controls:[row([mode,planButton]),planText]),
            StepCard(4,title:L("Exportar i verificar"),detail:L("Cada fitxer es copia i es verifica. Pots pausar quan vulguis: el que ja està verificat es conserva."),controls:[exportButton,autoCompare])]
        exportButton.bezelColor = wamediaJade; planButton.bezelColor = wamediaJade; inventoryButton.bezelColor = wamediaJade
        let foot = secondary(NSTextField(wrappingLabelWithString:L("Fotos, vídeos i GIF de fins a 8 GiB. Les absències i exclusions queden indicades. Una còpia verificada encara no és una segona còpia independent.")),size:11)
        let stack = NSStackView(views:[heading,privacy,counts]+steps+[foot]); stack.orientation = .vertical; stack.alignment = .leading; stack.spacing = 12
        stack.setCustomSpacing(4,after:heading); stack.setCustomSpacing(18,after:counts)
        for v in [counts,foot] as [NSView] + steps { v.widthAnchor.constraint(equalTo:stack.widthAnchor).isActive = true }
        let document = FlippedView(); stack.translatesAutoresizingMaskIntoConstraints = false; document.addSubview(stack)
        let scroll = NSScrollView(); scroll.documentView = document; scroll.drawsBackground = false; scroll.hasVerticalScroller = true; scroll.autohidesScrollers = true
        document.translatesAutoresizingMaskIntoConstraints = false
        NSLayoutConstraint.activate([document.leadingAnchor.constraint(equalTo:scroll.contentView.leadingAnchor),document.trailingAnchor.constraint(equalTo:scroll.contentView.trailingAnchor),document.topAnchor.constraint(equalTo:scroll.contentView.topAnchor),
            stack.leadingAnchor.constraint(equalTo:document.leadingAnchor,constant:28),stack.topAnchor.constraint(equalTo:document.topAnchor,constant:20),stack.bottomAnchor.constraint(equalTo:document.bottomAnchor,constant:-24),
            stack.trailingAnchor.constraint(lessThanOrEqualTo:document.trailingAnchor,constant:-28),stack.widthAnchor.constraint(lessThanOrEqualToConstant:680)])
        let preferred = stack.widthAnchor.constraint(equalTo:document.widthAnchor,constant:-56); preferred.priority = .defaultHigh; preferred.isActive = true
        return scroll
    }

    // Visual state derived from existing controller state; never drives operations.
    func refreshDesign(chosen: Int) {
        keepBar?.isHidden = false
        reviewSelectionButton.isEnabled = !busy && chosen > 0
        let index = filter.indexOfSelectedItem
        if comparisonFolder == nil {
            flowHint.stringValue = L("Comença amb «Comparar amb Fotos». Després podràs triar els fitxers sense còpia exacta.")
        } else if index == 3 {
            flowHint.stringValue = L("Desmarca el que no vulgues guardar. «Guardar a Fotos» revisarà duplicats i et mostrarà un pla abans d’importar. Pots guardar per sessions i continuar després; els comprovants ja verificats s’exclouen del següent lot per defecte.")
        } else if index == 4 {
            flowHint.stringValue = L("Ací veus només fitxers sense còpia exacta segons la comprovació guardada. Marca el punt de llibre per conservar-los; després revisa la selecció.")
        } else if index == 1 {
            flowHint.stringValue = L("Encara no sabem si aquests fitxers són a Fotos. Prem «Comparar amb Fotos» i permet els originals d’iCloud per comprovar-los.")
        } else {
            flowHint.stringValue = L("Per triar només fitxers sense còpia exacta, entra en «1. Triar fotos». Pots veure cada imatge amb doble clic.")
        }
        // Tinted only while actionable: a disabled tinted bezel makes its title unreadable.
        for (button,color) in [(compareButton,wamediaJade),(inventoryButton,wamediaJade),(planButton,wamediaJade),(exportButton,wamediaJade),(savePhotosButton,wamediaAmber)] as [(NSButton?,NSColor)] {
            guard let button = button else { continue }
            button.bezelColor = button.isEnabled ? color : nil
            if button === compareButton { button.contentTintColor = button.isEnabled ? .white : nil; button.image = symbol("photo.on.rectangle.angled",size:12,color:button.isEnabled ? .white : .disabledControlTextColor) }
        }
        spinner.isHidden = !busy; stopButton.isHidden = !busy
        if phase == "CHOOSE_BATCH" { extractionStep = 3 } else if phase == "CONFIRM_EXPORT" { extractionStep = 4 } else if extractionStep < 2 && source != nil { extractionStep = 2 }
        if source == nil && extractionStep == 2 { extractionStep = 1 }
        for (i,step) in steps.enumerated() { step.state = i+1 < extractionStep ? .done : (i+1 == extractionStep ? .current : .upcoming) }
        updateInspector()
    }
    func updateInspector() {
        if let i = gallery.selectedIndex, i < filteredRows.count {
            inspector.show(filteredRows[i],url:gallery.selectedURL(),editable:gallery.editable)
        } else { inspector.show(nil,url:nil,editable:false) }
    }
    func updateSidebarCounts() {
        var values: [String:String] = [:]
        for index in 0..<10 { values[String(index)] = reviewRows.isEmpty ? "" : formatted(reviewRows.filter { isDuplicateRepresentative($0) && matches($0,filter:index) }.count) }
        if comparisonFolder == nil { for index in [0,1,4,5] { values[String(index)] = "" } }
        sidebar.setCounts(values)
    }
}
