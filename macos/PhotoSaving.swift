import Foundation
import Photos
import CryptoKit
import Darwin

struct SaveFailure: Error { let code: String; init(_ code: String) { self.code = code } }
func mediaKey(_ item: ArchiveItem) -> String { "\(item.size):\(item.sha256)" }
struct LibraryScan {
    var matches: [String:String]; var complete: Bool
    var unresolvedSizes: Set<Int64> = []; var unknownResources = false
    var cloudRequired = 0; var cloudRead = 0; var excludedBySize = 0
    func covered(_ item: ArchiveItem) -> Bool { complete && !unknownResources && !unresolvedSizes.contains(item.size) }
}
protocol SavingLibrary: AnyObject {
    var changed: Bool { get }
    func scan(_ items: [ArchiveItem], network: Bool, cancelled: () -> Bool, progress: (Int,Int) -> Void) throws -> LibraryScan
    func verify(_ id: String, item: ArchiveItem, network: Bool) -> Bool
    func create(_ file: URL, item: ArchiveItem, name: String) throws -> String
    func cancel()
}

// Accessible PhotoKit resources, including exposed hidden and burst assets.
// Locked/otherwise inaccessible system collections cannot be proven absent.
final class SystemSavingLibrary: NSObject, SavingLibrary, PHPhotoLibraryChangeObserver {
    private let lock = NSLock()
    private var didChange = false
    private var active: StreamHash?
    var changed: Bool { lock.lock(); defer { lock.unlock() }; return didChange }
    override init() { super.init(); PHPhotoLibrary.shared().register(self) }
    deinit { PHPhotoLibrary.shared().unregisterChangeObserver(self) }
    func photoLibraryDidChange(_ changeInstance: PHChange) { lock.lock(); didChange = true; lock.unlock() }
    func cancel() { lock.lock(); let stream = active; lock.unlock(); stream?.cancel() }
    private func read(_ resource: PHAssetResource, limit: Int64, network: Bool) -> (String,Int64,String?) {
        let options = PHAssetResourceRequestOptions(); options.isNetworkAccessAllowed = network
        let stream = StreamHash(limit:limit); lock.lock(); active = stream; lock.unlock()
        let id = PHAssetResourceManager.default().requestData(for:resource,options:options,dataReceivedHandler:{ stream.receive($0) },completionHandler:{ stream.complete($0) })
        stream.attach(id); let value = stream.result(timeout:network ? 600 : 60)
        lock.lock(); active = nil; lock.unlock(); return value
    }
    func scan(_ items: [ArchiveItem], network: Bool, cancelled: () -> Bool, progress: (Int,Int) -> Void) throws -> LibraryScan {
        let options = PHFetchOptions(); options.includeHiddenAssets = true; options.includeAllBurstAssets = true
        options.predicate = NSPredicate(format:"mediaType == %d OR mediaType == %d",PHAssetMediaType.image.rawValue,PHAssetMediaType.video.rawValue)
        let sizes = Set(items.map(\.size))
        let assets = PHAsset.fetchAssets(with:options), wanted = Set(items.map(mediaKey)), maximum = items.map(\.size).max() ?? 0
        var result = LibraryScan(matches:[:],complete:PHPhotoLibrary.authorizationStatus(for:.readWrite) == .authorized)
        for i in 0..<assets.count {
            if cancelled() { throw SaveFailure("PAUSED") }
            autoreleasepool {
                let asset = assets.object(at:i), resources = PHAssetResource.assetResources(for:asset)
                if resources.isEmpty { result.unknownResources = true }
                for resource in resources {
                    if cancelled() { break }
                    var knownSize: Int64?
                    if #available(macOS 27.0, *) { knownSize = resource.dataSize.map { Int64($0) } }
                    if let size = knownSize, !sizes.contains(size) { result.excludedBySize += 1; continue }
                    var value = read(resource,limit:maximum,network:false)
                    if value.0 == "not_available_locally" {
                        result.cloudRequired += 1
                        if network && !cancelled() {
                            value = read(resource,limit:maximum,network:true)
                            if value.0 == "hashed" { result.cloudRead += 1 }
                        }
                    }
                    let (status,size,digest) = value
                    if let digest = digest, wanted.contains("\(size):\(digest)") { result.matches["\(size):\(digest)"] = asset.localIdentifier }
                    else if status != "hashed" && status != "larger_than_archive_maximum" {
                        if let size = knownSize { result.unresolvedSizes.insert(size) } else { result.unknownResources = true }
                    }
                }
            }
            if i % 20 == 0 { progress(i+1,assets.count) }
        }
        if changed { result.complete = false }; return result
    }
    func verify(_ id: String, item: ArchiveItem, network: Bool) -> Bool {
        guard let asset = PHAsset.fetchAssets(withLocalIdentifiers:[id],options:nil).firstObject else { return false }
        for resource in PHAssetResource.assetResources(for:asset) {
            let (status,size,digest) = read(resource,limit:item.size,network:network)
            if status == "hashed" && size == item.size && digest == item.sha256 { return true }
        }
        return false
    }
    func create(_ file: URL, item: ArchiveItem, name: String) throws -> String {
        var identifier: String?
        try PHPhotoLibrary.shared().performChangesAndWait {
            let request = PHAssetCreationRequest.forAsset()
            let options = PHAssetResourceCreationOptions(); options.originalFilename = name; options.shouldMoveFile = false
            request.addResource(with:["mp4","mov"].contains(item.kind) ? .video : .photo,fileURL:file,options:options)
            identifier = request.placeholderForCreatedAsset?.localIdentifier
        }
        guard let identifier = identifier else { throw SaveFailure("PHOTOS_COMMIT_UNCERTAIN") }; return identifier
    }
}

// Atomic durable receipts are separate from the read-only archive catalog.
// An intent is persisted BEFORE PhotoKit can commit. Any uncertain transaction
// blocks another import until a complete matching resource can be re-read.
final class PhotoSaving {
    let folder: URL, archive: URL, items: [ArchiveItem], library: SavingLibrary, network: Bool
    private var journal: [String:[String:String]] = [:]
    private(set) var scanResult: LibraryScan?
    private let lock = NSLock(); private var cancelled = false
    private var leases: [Int32] = []
    var stopped: Bool { lock.lock(); defer { lock.unlock() }; return cancelled }
    func cancel() { lock.lock(); cancelled = true; lock.unlock(); library.cancel() }
    init(folder: URL, network: Bool, library: SavingLibrary) throws {
        self.folder = folder; self.network = network; self.library = library
        guard folder.resolvingSymlinksInPath().path == folder.path else { throw SaveFailure("UNSAFE_SAVE_PATH") }
        let values = try folder.resourceValues(forKeys:[.isDirectoryKey,.isSymbolicLinkKey])
        guard values.isDirectory == true && values.isSymbolicLink != true else { throw SaveFailure("UNSAFE_SAVE_PATH") }
        let attributes = try FileManager.default.attributesOfItem(atPath:folder.path)
        guard (attributes[.ownerAccountID] as? NSNumber)?.uint32Value == getuid(), ((attributes[.posixPermissions] as? NSNumber)?.intValue ?? 0) & 0o077 == 0 else { throw SaveFailure("UNSAFE_SAVE_PATH") }
        guard let context = try JSONSerialization.jsonObject(with:Data(contentsOf:folder.appendingPathComponent("context.json"))) as? [String:String] else { throw SaveFailure("INVALID_SAVE_INPUT") }
        guard let path = context["archive"] else { throw SaveFailure("INVALID_SAVE_INPUT") }
        archive = URL(fileURLWithPath:path)
        items = try JSONDecoder().decode(Input.self,from:Data(contentsOf:folder.appendingPathComponent("input.json"))).items
        guard !items.isEmpty, Set(items.map(mediaKey)).count == items.count else { throw SaveFailure("INVALID_SAVE_INPUT") }
        // Serialize all app Photos saves across archives and app instances,
        // and hold the extraction archive lease for the entire read/commit.
        for url in [archive.appendingPathComponent(".lock"),folder.deletingLastPathComponent().deletingLastPathComponent().appendingPathComponent(".photos-import.lock"),folder.appendingPathComponent(".lock")] {
            let fd = open(url.path,O_RDWR|O_NOFOLLOW|(url == archive.appendingPathComponent(".lock") ? 0 : O_CREAT),0o600)
            var st = stat()
            guard fd >= 0, fstat(fd,&st) == 0, st.st_uid == getuid(), st.st_nlink == 1, (st.st_mode & S_IFMT) == S_IFREG, flock(fd,LOCK_EX|LOCK_NB) == 0 else {
                if fd >= 0 { close(fd) }; leases.forEach { close($0) }; leases = []; throw SaveFailure("SAVE_BUSY")
            }
            leases.append(fd)
        }
        do {
            let url = folder.appendingPathComponent("journal.json")
            if FileManager.default.fileExists(atPath:url.path) {
                guard url.resolvingSymlinksInPath().path == url.path else { throw SaveFailure("UNSAFE_SAVE_PATH") }
                journal = try JSONDecoder().decode([String:[String:String]].self,from:Data(contentsOf:url))
            }
        } catch { leases.forEach { close($0) }; leases = []; throw error }
    }
    deinit { leases.forEach { close($0) } }
    func persist() throws {
        let url = folder.appendingPathComponent("journal.json")
        guard url.resolvingSymlinksInPath().path == url.path else { throw SaveFailure("UNSAFE_SAVE_PATH") }
        let data = try JSONEncoder().encode(journal)
        try data.write(to:url,options:.atomic)
        let fd = open(url.path,O_RDONLY|O_NOFOLLOW|O_NONBLOCK); guard fd >= 0 else { throw SaveFailure("RECEIPT_WRITE_FAILED") }
        defer { close(fd) }; guard fsync(fd) == 0 else { throw SaveFailure("RECEIPT_WRITE_FAILED") }
        let dir = open(folder.path,O_RDONLY|O_DIRECTORY); guard dir >= 0 else { throw SaveFailure("RECEIPT_WRITE_FAILED") }
        defer { close(dir) }; guard fsync(dir) == 0 else { throw SaveFailure("RECEIPT_WRITE_FAILED") }
    }
    func plan(progress: (Int,Int) -> Void) throws -> (existing:Int,new:Int,blocked:Int) {
        for item in items { _ = try verifiedSource(item) }
        let result = try library.scan(items,network:network,cancelled:{ self.stopped },progress:progress)
        if stopped { throw SaveFailure("PAUSED") }; scanResult = result
        var existing = 0, fresh = 0, blocked = 0
        for item in items {
            if result.matches[mediaKey(item)] != nil { existing += 1 }
            else if journal[mediaKey(item)] != nil || !result.covered(item) { blocked += 1 }
            else { fresh += 1 }
        }
        let review: [[String:Any]] = items.map { item in
            ["relative":item.relative,"status":result.matches[mediaKey(item)] != nil ? "exact" : (journal[mediaKey(item)] == nil && result.covered(item) ? "eligible" : "blocked")]
        }
        try JSONSerialization.data(withJSONObject:["items":review,"cloud_resources_required":result.cloudRequired,"cloud_resources_read":result.cloudRead,"excluded_by_known_size":result.excludedBySize,"network_allowed":network,"scope":"accessible_PhotoKit_resources_only","updated":ISO8601DateFormatter().string(from:Date())],options:.sortedKeys).write(to:folder.appendingPathComponent("plan.json"),options:.atomic)
        return (existing,fresh,blocked)
    }
    func verifiedSource(_ item: ArchiveItem) throws -> URL {
        guard item.relative == "unknown-date/\(item.sha256).\(item.kind)", item.size > 0,
              let url = localMediaURL(archive:archive,relative:item.relative), try fileDigest(url) == mediaKey(item) else { throw SaveFailure("SOURCE_VERIFICATION_FAILED") }
        return url
    }
    func execute(progress:(Int,Int) -> Void) throws -> (verified:Int,blocked:Int) {
        guard let result = scanResult else { throw SaveFailure("PLAN_REQUIRED") }
        guard !library.changed else { throw SaveFailure("PHOTOS_CHANGED_REPLAN") }
        var verified = 0, blocked = 0
        for item in items {
            if stopped { throw SaveFailure("PAUSED") }
            let key = mediaKey(item), source = try verifiedSource(item)
            if let id = result.matches[key] {
                guard library.verify(id,item:item,network:network) else { throw SaveFailure("PHOTOS_RECHECK_FAILED") }
                journal[key] = ["state":"verified_existing","asset_id":id,"sha256":item.sha256,"size":String(item.size),"verified_at":ISO8601DateFormatter().string(from:Date())]
                try persist(); verified += 1
            } else if journal[key] != nil || !result.covered(item) { blocked += 1 }
            else {
                let stage = folder.appendingPathComponent(UUID().uuidString+"."+item.kind)
                try FileManager.default.copyItem(at:source,to:stage)
                defer { try? FileManager.default.removeItem(at:stage) }
                guard try fileDigest(stage) == key else { throw SaveFailure("STAGING_VERIFICATION_FAILED") }
                if stopped { throw SaveFailure("PAUSED") }
                let name = "wamedia-"+item.sha256+"."+item.kind
                journal[key] = ["state":"import_requested","filename":name,"sha256":item.sha256,"size":String(item.size)]
                try persist()
                // On any thrown/unknown commit outcome, keep intent and NEVER
                // retry blindly or remove the potentially created Photos asset.
                let id = try library.create(stage,item:item,name:name)
                journal[key]?["asset_id"] = id; journal[key]?["state"] = "imported_unverified"; try persist()
                guard library.verify(id,item:item,network:network) else { throw SaveFailure("PHOTOS_IMPORT_UNVERIFIED") }
                journal[key]?["state"] = "verified_import"; journal[key]?["verified_at"] = ISO8601DateFormatter().string(from:Date()); try persist(); verified += 1
            }
            progress(verified+blocked,items.count)
        }
        return (verified,blocked)
    }
}

func fileDigest(_ url: URL) throws -> String {
    guard url.resolvingSymlinksInPath().path == url.path else { throw SaveFailure("UNSAFE_SAVE_PATH") }
    let fd = open(url.path,O_RDONLY|O_NOFOLLOW|O_NONBLOCK); guard fd >= 0 else { throw SaveFailure("FILE_READ_FAILED") }; defer { close(fd) }
    var before = stat(); guard fstat(fd,&before) == 0, (before.st_mode & S_IFMT) == S_IFREG else { throw SaveFailure("UNSAFE_SAVE_PATH") }
    var hash = SHA256(), size: Int64 = 0; var buffer = [UInt8](repeating:0,count:1024*1024)
    while true {
        let n = read(fd,&buffer,buffer.count); if n < 0 { throw SaveFailure("FILE_READ_FAILED") }; if n == 0 { break }
        hash.update(data:Data(buffer[0..<n])); size += Int64(n)
    }
    var after = stat(); guard fstat(fd,&after) == 0, before.st_size == after.st_size, before.st_mtimespec.tv_sec == after.st_mtimespec.tv_sec, before.st_mtimespec.tv_nsec == after.st_mtimespec.tv_nsec, before.st_ctimespec.tv_sec == after.st_ctimespec.tv_sec, before.st_ctimespec.tv_nsec == after.st_ctimespec.tv_nsec else { throw SaveFailure("FILE_CHANGED") }
    return "\(size):"+hash.finalize().map { String(format:"%02x",$0) }.joined()
}
