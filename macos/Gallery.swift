import AppKit
import QuickLookThumbnailing
import Quartz
import CryptoKit

// Only verified archive-relative media paths are resolved. A report filename
// can never make Quick Look open another file, a symlink or a network URL.
func localMediaURL(archive: URL?, relative: String) -> URL? {
    guard let archive = archive,
          relative.range(of:"^unknown-date/[0-9a-f]{64}\\.(png|jpg|gif|webp|heic|avif|mov|mp4)$",options:.regularExpression) != nil else { return nil }
    let url = archive.appendingPathComponent("exports").appendingPathComponent(relative)
    guard url.resolvingSymlinksInPath().path == url.path,
          (try? url.resourceValues(forKeys:[.isRegularFileKey]).isRegularFile) == true else { return nil }
    return url
}

// Brand colours shared by the gallery and the window chrome.
let wamediaJade = NSColor(name:nil) { $0.bestMatch(from:[.darkAqua,.aqua]) == .darkAqua ? NSColor(srgbRed:0.17,green:0.72,blue:0.65,alpha:1) : NSColor(srgbRed:0.05,green:0.55,blue:0.50,alpha:1) }
let wamediaAmber = NSColor(name:nil) { $0.bestMatch(from:[.darkAqua,.aqua]) == .darkAqua ? NSColor(srgbRed:0.95,green:0.66,blue:0.28,alpha:1) : NSColor(srgbRed:0.91,green:0.59,blue:0.16,alpha:1) }

func symbol(_ name: String, size: CGFloat = 13, weight: NSFont.Weight = .semibold, color: NSColor? = nil) -> NSImage? {
    var config = NSImage.SymbolConfiguration(pointSize:size,weight:weight)
    if let color = color { config = config.applying(.init(paletteColors:[color])) }
    return NSImage(systemSymbolName:name,accessibilityDescription:nil)?.withSymbolConfiguration(config)
}

// Friendly Photos status for a review row: text, SF Symbol and colour.
func mediaStatus(_ row: [String:Any]) -> (text: String, symbol: String, color: NSColor) {
    if let state = row["save_status"] as? String {
        switch state {
        case "exact": return (L("Còpia exacta a Fotos"),"checkmark.circle.fill",.systemGreen)
        case "eligible": return (L("Es pot importar"),"plus.circle.fill",.systemBlue)
        case "blocked": return (L("Pendent de comprovar"),"icloud.fill",.systemGray)
        default: break
        }
    }
    switch row["status"] as? String {
    case "exact": return (L("Ja és a Fotos"),"checkmark.circle.fill",.systemGreen)
    case "no_exact_match": return (L("Sense còpia exacta a Fotos"),"plus.circle.fill",.systemBlue)
    default: return (L("Pendent de comprovar"),"icloud.fill",.systemGray)
    }
}

// White glyph on a coloured disc, readable over any thumbnail.
func statusSymbol(_ state: (text: String, symbol: String, color: NSColor), size: CGFloat) -> NSImage? {
    let colors: [NSColor] = state.symbol.hasSuffix(".circle.fill") ? [.white,state.color] : [NSColor(white:0.92,alpha:1)]
    let config = NSImage.SymbolConfiguration(pointSize:size,weight:.bold).applying(.init(paletteColors:colors))
    return NSImage(systemSymbolName:state.symbol,accessibilityDescription:state.text)?.withSymbolConfiguration(config)
}

// Layer-backed image view: aspect-fill thumbnails or a centred placeholder.
final class FillImageView: NSView {
    var image: NSImage? { didSet { needsDisplay = true } }
    var placeholder = false { didSet { needsDisplay = true } }
    var fill = true
    var radius: CGFloat = 0
    override init(frame: NSRect) { super.init(frame:frame); wantsLayer = true; layerContentsRedrawPolicy = .onSetNeedsDisplay }
    required init?(coder: NSCoder) { fatalError() }
    override var wantsUpdateLayer: Bool { true }
    override func updateLayer() {
        guard let layer = layer else { return }
        layer.contentsScale = window?.backingScaleFactor ?? 2
        layer.contents = image.map { $0.layerContents(forContentsScale:layer.contentsScale) }
        layer.contentsGravity = placeholder ? .center : (fill ? .resizeAspectFill : .resizeAspect)
        layer.backgroundColor = NSColor.quaternaryLabelColor.withAlphaComponent(0.12).cgColor
        layer.cornerRadius = radius; layer.masksToBounds = true
    }
}

final class HoverView: NSView {
    var onHover: ((Bool) -> Void)?
    override func updateTrackingAreas() {
        super.updateTrackingAreas(); trackingAreas.forEach(removeTrackingArea)
        addTrackingArea(NSTrackingArea(rect:bounds,options:[.mouseEnteredAndExited,.activeInActiveApp,.inVisibleRect],owner:self))
    }
    override func mouseEntered(with event: NSEvent) { onHover?(true) }
    override func mouseExited(with event: NSEvent) { onHover?(false) }
}

func chip(_ view: NSView, diameter: CGFloat) -> NSView {
    let holder = NSView(); holder.wantsLayer = true; holder.layer?.cornerRadius = diameter/2
    holder.layer?.backgroundColor = NSColor(white:0,alpha:0.45).cgColor
    holder.translatesAutoresizingMaskIntoConstraints = false; view.translatesAutoresizingMaskIntoConstraints = false; holder.addSubview(view)
    NSLayoutConstraint.activate([holder.widthAnchor.constraint(equalToConstant:diameter),holder.heightAnchor.constraint(equalToConstant:diameter),view.centerXAnchor.constraint(equalTo:holder.centerXAnchor),view.centerYAnchor.constraint(equalTo:holder.centerYAnchor)])
    return holder
}

// Square thumbnail: status glyph bottom-left, video mark bottom-right and a
// "Conservar" bookmark stays visible so the selection action is discoverable.
final class MediaCard: NSCollectionViewItem {
    let card = HoverView()
    let picture = FillImageView()
    let statusIcon = NSImageView()
    let videoMark = NSImageView()
    let keep = NSButton()
    let duplicateBadge = NSTextField(labelWithString:"")
    var onKeep: ((Bool) -> Void)?
    var hovering = false
    @objc func toggleKeep() { refreshChrome(); onKeep?(keep.state == .on) }
    var request: QLThumbnailGenerator.Request?
    var representedPath: String?
    override var isSelected: Bool { didSet { refreshChrome() } }
    func refreshChrome() {
        card.layer?.borderWidth = isSelected ? 3 : 0; card.layer?.borderColor = NSColor.controlAccentColor.cgColor
        let kept = keep.state == .on
        keep.alphaValue = 1
        keep.layer?.backgroundColor = (kept ? wamediaAmber : NSColor(white:0,alpha:0.45)).cgColor
        keep.contentTintColor = kept ? NSColor(white:0.12,alpha:1) : .white
    }
    override func loadView() {
        card.wantsLayer = true; card.layer?.cornerRadius = 8; card.layer?.masksToBounds = true; view = card
        card.onHover = { [weak self] inside in self?.hovering = inside; self?.refreshChrome() }
        picture.radius = 8; picture.translatesAutoresizingMaskIntoConstraints = false; card.addSubview(picture)
        keep.setButtonType(.toggle); keep.isBordered = false; keep.title = ""; keep.imagePosition = .imageOnly
        keep.image = symbol("bookmark",size:11); keep.alternateImage = symbol("bookmark.fill",size:11)
        keep.setAccessibilityLabel(L("Conservar")); keep.toolTip = L("Conservar")
        keep.wantsLayer = true; keep.layer?.cornerRadius = 12; keep.target = self; keep.action = #selector(toggleKeep)
        keep.translatesAutoresizingMaskIntoConstraints = false; card.addSubview(keep)
        let status = chip(statusIcon,diameter:22); card.addSubview(status)
        videoMark.image = symbol("play.fill",size:10,color:.white); videoMark.translatesAutoresizingMaskIntoConstraints = false; card.addSubview(videoMark)
        videoMark.shadow = { let s = NSShadow(); s.shadowBlurRadius = 2; s.shadowColor = NSColor(white:0,alpha:0.6); return s }()
        NSLayoutConstraint.activate([picture.leadingAnchor.constraint(equalTo:card.leadingAnchor),picture.trailingAnchor.constraint(equalTo:card.trailingAnchor),picture.topAnchor.constraint(equalTo:card.topAnchor),picture.bottomAnchor.constraint(equalTo:card.bottomAnchor),
            keep.widthAnchor.constraint(equalToConstant:24),keep.heightAnchor.constraint(equalToConstant:24),keep.topAnchor.constraint(equalTo:card.topAnchor,constant:6),keep.trailingAnchor.constraint(equalTo:card.trailingAnchor,constant:-6),
            status.leadingAnchor.constraint(equalTo:card.leadingAnchor,constant:6),status.bottomAnchor.constraint(equalTo:card.bottomAnchor,constant:-6),
            videoMark.trailingAnchor.constraint(equalTo:card.trailingAnchor,constant:-8),videoMark.bottomAnchor.constraint(equalTo:card.bottomAnchor,constant:-9)])
        duplicateBadge.font = .systemFont(ofSize:11,weight:.semibold);duplicateBadge.textColor = .white
        duplicateBadge.drawsBackground=true;duplicateBadge.backgroundColor=NSColor.black.withAlphaComponent(0.7)
        duplicateBadge.translatesAutoresizingMaskIntoConstraints=false;card.addSubview(duplicateBadge)
        NSLayoutConstraint.activate([duplicateBadge.leadingAnchor.constraint(equalTo:card.leadingAnchor,constant:6),duplicateBadge.topAnchor.constraint(equalTo:card.topAnchor,constant:6),duplicateBadge.trailingAnchor.constraint(lessThanOrEqualTo:keep.leadingAnchor,constant:-4)])
        refreshChrome()
    }
    override func prepareForReuse() {
        super.prepareForReuse(); if let request = request { QLThumbnailGenerator.shared.cancel(request) }; request = nil; representedPath = nil; picture.image = nil
    }
    func configure(_ row: [String:Any], url: URL?, cache: NSCache<NSString,NSImage>, loaded: @escaping () -> Void) {
        _ = view; prepareForReuse()
        let kind = row["kind"] as? String ?? ""; let video = ["mp4","mov"].contains(kind)
        let name = row["display_name"] as? String ?? (video ? L("Vídeo") : L("Foto"))
        let size = (row["size"] as? NSNumber)?.int64Value ?? 0
        let group=row["duplicate"] as? [String:Any]
        duplicateBadge.stringValue=row["duplicate_caption"] as? String ?? (group == nil ? "" : L("{0} còpies", group?["count"] ?? 1))
        duplicateBadge.isHidden=duplicateBadge.stringValue.isEmpty
        let state = mediaStatus(row)
        statusIcon.image = statusSymbol(state,size:13)
        statusIcon.setAccessibilityLabel(state.text); videoMark.isHidden = !video
        view.setAccessibilityLabel(name); view.toolTip = L("{0} · {1} · {2}\n{3}{4}\nDoble clic per veure’l.", name, kind.uppercased(), localizedBytes(size), state.text, url == nil ? L(" · no disponible") : "")
        picture.placeholder = true; picture.image = symbol(video ? "play.rectangle" : "photo",size:28,weight:.regular,color:.tertiaryLabelColor)
        guard let url = url else { return }
        representedPath = url.path
        if let image = cache.object(forKey:url.path as NSString) { picture.placeholder = false; picture.image = image; return }
        let request = QLThumbnailGenerator.Request(fileAt:url,size:CGSize(width:320,height:320),scale:1,representationTypes:.thumbnail)
        self.request = request
        QLThumbnailGenerator.shared.generateBestRepresentation(for:request) { [weak self] thumbnail, error in
            guard let thumbnail = thumbnail else {
                if CommandLine.arguments.contains("--ui-smoke") { FileHandle.standardOutput.write(Data("THUMBNAIL_ERROR_\((error as NSError?)?.code ?? -1)\n".utf8)) }
                return
            }
            let image = NSImage(cgImage:thumbnail.cgImage,size:.zero)
            DispatchQueue.main.async {
                cache.setObject(image,forKey:url.path as NSString,cost:thumbnail.cgImage.width*thumbnail.cgImage.height*4)
                loaded()
                guard let self = self, self.representedPath == url.path else { return }
                self.picture.placeholder = false; self.picture.image = image; self.request = nil
            }
        }
    }
}

final class Gallery: NSObject, NSCollectionViewDataSource, NSCollectionViewDelegate {
    let collection = NSCollectionView()
    let scroll = NSScrollView()
    let cache = NSCache<NSString,NSImage>()
    var rows: [[String:Any]] = []
    var archive: URL?
    var onSelect: (() -> Void)?
    var onKeep: ((String,Bool) -> Void)?
    var editable = false { didSet { for item in collection.visibleItems() { (item as? MediaCard)?.keep.isEnabled = editable } } }
    var thumbnailCount = 0
    var previewWindow: NSWindow?
    var previewView: QLPreviewView?
    override init() {
        super.init()
        cache.countLimit = 160; cache.totalCostLimit = 64*1024*1024
        let layout = NSCollectionViewFlowLayout(); layout.itemSize = NSSize(width:156,height:156)
        layout.minimumInteritemSpacing = 6; layout.minimumLineSpacing = 6; layout.sectionInset = NSEdgeInsets(top:4,left:4,bottom:120,right:4)
        collection.collectionViewLayout = layout; collection.backgroundColors = [.clear]
        collection.frame = NSRect(x:0,y:0,width:1000,height:400); collection.autoresizingMask = [.width]
        collection.isSelectable = true; collection.allowsMultipleSelection = false
        collection.dataSource = self; collection.delegate = self
        collection.register(MediaCard.self,forItemWithIdentifier:NSUserInterfaceItemIdentifier("media"))
        scroll.documentView = collection; scroll.hasVerticalScroller = true; scroll.drawsBackground = false
        let double = NSClickGestureRecognizer(target:self,action:#selector(doubleClick(_:))); double.numberOfClicksRequired = 2; collection.addGestureRecognizer(double)
    }
    var selectedIndex: Int? { collection.selectionIndexPaths.first?.item }
    func setRows(_ rows: [[String:Any]], archive: URL?) {
        if self.archive?.path != archive?.path { cache.removeAllObjects(); thumbnailCount = 0; previewView?.close(); previewWindow?.close(); previewView = nil; previewWindow = nil }
        self.rows = rows; self.archive = archive; collection.selectionIndexPaths = []; collection.reloadData(); onSelect?()
    }
    func collectionView(_ collectionView: NSCollectionView, numberOfItemsInSection section: Int) -> Int { rows.count }
    func collectionView(_ collectionView: NSCollectionView, itemForRepresentedObjectAt indexPath: IndexPath) -> NSCollectionViewItem {
        let item = collectionView.makeItem(withIdentifier:NSUserInterfaceItemIdentifier("media"),for:indexPath) as! MediaCard
        let value = rows[indexPath.item]
        item.configure(value,url:localMediaURL(archive:archive,relative:value["relative"] as? String ?? ""),cache:cache,loaded:{ [weak self] in self?.thumbnailCount += 1 })
        item.keep.state = value["keep"] as? Bool == true ? .on : .off; item.keep.isEnabled = editable; item.refreshChrome()
        item.onKeep = { [weak self] keep in self?.onKeep?(value["relative"] as? String ?? "",keep) }
        return item
    }
    func collectionView(_ collectionView: NSCollectionView, didSelectItemsAt indexPaths: Set<IndexPath>) { onSelect?() }
    @objc func doubleClick(_ sender: NSClickGestureRecognizer) {
        if let index = collection.indexPathForItem(at:sender.location(in:collection)) { collection.selectionIndexPaths = [index]; onSelect?(); showPreview() }
    }
    func selectedURL() -> URL? {
        guard let i = selectedIndex, i < rows.count else { return nil }
        return localMediaURL(archive:archive,relative:rows[i]["relative"] as? String ?? "")
    }
    func showPreview() {
        guard let url = selectedURL(), let i = selectedIndex else { return }
        if previewWindow == nil {
            let window = NSWindow(contentRect:NSRect(x:0,y:0,width:900,height:650),styleMask:[.titled,.closable,.resizable],backing:.buffered,defer:false)
            window.isReleasedWhenClosed = false
            guard let preview = QLPreviewView(frame:window.contentView!.bounds,style:.normal) else { return }
            preview.autostarts = false; preview.shouldCloseWithWindow = false; window.contentView = preview
            previewView = preview; previewWindow = window; window.center()
        }
        previewWindow?.title = rows[i]["display_name"] as? String ?? L("Previsualització")
        previewView?.previewItem = url as NSURL; previewWindow?.makeKeyAndOrderFront(nil)
    }
}

// Invented illustrations for UI/thumbnail tests only. No network or Photos.
func galleryFixture() throws -> (URL, [[String:Any]]) {
    let root = URL(fileURLWithPath:"/private/tmp").appendingPathComponent("wamedia-gallery-"+UUID().uuidString).resolvingSymlinksInPath()
    let directory = root.appendingPathComponent("exports/unknown-date")
    try FileManager.default.createDirectory(at:directory,withIntermediateDirectories:true,attributes:[.posixPermissions:0o700])
    var rows: [[String:Any]] = []
    for i in 0..<6 {
        let image = NSImage(size:NSSize(width:360,height:240),flipped:false) { bounds in
            NSColor(calibratedHue:CGFloat(i)/7,saturation:0.20,brightness:0.94,alpha:1).setFill(); bounds.fill()
            NSColor(calibratedWhite:1,alpha:0.85).setFill(); NSBezierPath(ovalIn:NSRect(x:235,y:145,width:48,height:48)).fill()
            NSColor(calibratedHue:CGFloat(i)/7,saturation:0.55,brightness:0.65,alpha:1).setFill()
            let hills = NSBezierPath(); hills.move(to:.zero); hills.line(to:NSPoint(x:0,y:70)); hills.line(to:NSPoint(x:100,y:150)); hills.line(to:NSPoint(x:220,y:65)); hills.line(to:NSPoint(x:290,y:120)); hills.line(to:NSPoint(x:360,y:60)); hills.line(to:NSPoint(x:360,y:0)); hills.close(); hills.fill()
            return true
        }
        guard let tiff = image.tiffRepresentation, let bitmap = NSBitmapImageRep(data:tiff), let data = bitmap.representation(using:.png,properties:[:]) else { throw CocoaError(.fileWriteUnknown) }
        let hash = SHA256.hash(data:data).map { String(format:"%02x",$0) }.joined()
        let relative = "unknown-date/"+hash+".png"
        try data.write(to:root.appendingPathComponent("exports").appendingPathComponent(relative))
        rows.append(["relative":relative,"kind":"png","size":data.count,"status":i < 2 ? "exact" : "not_confirmed","display_name":L("Foto {0}", i+1),"photos":[]])
    }
    precondition(localMediaURL(archive:root,relative:"../private-file") == nil)
    let link = directory.appendingPathComponent(String(repeating:"f",count:64)+".png")
    try FileManager.default.createSymbolicLink(at:link,withDestinationURL:root.appendingPathComponent("exports").appendingPathComponent(rows[0]["relative"] as! String))
    precondition(localMediaURL(archive:root,relative:"unknown-date/"+link.lastPathComponent) == nil)
    let canonical = root.resolvingSymlinksInPath()
    precondition(localMediaURL(archive:canonical,relative:rows[0]["relative"] as! String) != nil)
    return (canonical,rows)
}
