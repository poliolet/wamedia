// Read-only PhotoKit comparison. Cloud resource reads require explicit opt-in.
import CryptoKit
import Foundation
import Photos

struct ArchiveItem: Codable {
    let relative: String
    let sha256: String
    let size: Int64
    let kind: String
}
struct Input: Codable { let items: [ArchiveItem] }

final class StreamHash {
    private let lock = NSLock()
    private var hash = SHA256()
    private var size: Int64 = 0
    private var finished = false
    private var oversized = false
    private var request: PHAssetResourceDataRequestID?
    private var failure: String?
    let limit: Int64
    let ready = DispatchSemaphore(value: 0)
    init(limit: Int64) { self.limit = limit }
    func attach(_ id: PHAssetResourceDataRequestID) {
        lock.lock(); request = id; let cancel = oversized || finished; lock.unlock()
        if cancel { PHAssetResourceManager.default().cancelDataRequest(id) }
    }
    func receive(_ data: Data) {
        lock.lock()
        if finished || oversized { lock.unlock(); return }
        size += Int64(data.count)
        if size > limit {
            oversized = true; let id = request; lock.unlock()
            if let id = id { PHAssetResourceManager.default().cancelDataRequest(id) }
            ready.signal(); return
        }
        hash.update(data: data); lock.unlock()
    }
    func complete(_ error: Error?) {
        lock.lock()
        if !finished {
            if let e = error as NSError? {
                failure = e.domain == PHPhotosErrorDomain && e.code == PHPhotosError.Code.networkAccessRequired.rawValue
                    ? "not_available_locally" : "resource_read_error"
            }
            finished = true
        }
        lock.unlock(); ready.signal()
    }
    func cancel() {
        lock.lock(); finished = true; failure = "cancelled"; let id = request; lock.unlock()
        if let id = id { PHAssetResourceManager.default().cancelDataRequest(id) }
        ready.signal()
    }
    func result(timeout: TimeInterval = 60) -> (String, Int64, String?) {
        let timedOut = ready.wait(timeout: .now() + timeout) == .timedOut
        lock.lock()
        if timedOut { finished = true; failure = "resource_timeout" }
        let id = request
        let status = oversized ? "larger_than_archive_maximum" : (failure ?? "hashed")
        let digest = status == "hashed" ? hash.finalize().map { String(format: "%02x", $0) }.joined() : nil
        let count = size; lock.unlock()
        if timedOut, let id = id { PHAssetResourceManager.default().cancelDataRequest(id) }
        return (status, count, digest)
    }
}

// Coverage is per candidate size. An unreadable unknown-size resource blocks
// every negative conclusion; a known-size failure blocks only that size.
struct ComparisonCoverage {
    let sizes: Set<Int64>
    var unresolvedSizes: Set<Int64> = []
    var unknownResource = false
    mutating func observe(_ status: String, knownSize: Int64?) {
        guard status != "hashed" && status != "larger_than_archive_maximum" && status != "excluded_by_known_size" else { return }
        if let size = knownSize, size >= 0 { unresolvedSizes.insert(size) }
        else { unknownResource = true }
    }
    func covers(_ size: Int64, completed: Bool, authorized: Bool, changed: Bool) -> Bool {
        completed && authorized && !changed && !unknownResource && sizes.contains(size) && !unresolvedSizes.contains(size)
    }
}

// An aggregate diagnostic distinguishes uncovered assets without exposing IDs,
// filenames, thumbnails or resource bytes. Unknowns still block negative proof.
// Only explicitly known non-media resources are excluded. An unfamiliar raw
// type is not assumed safe or ignored: it must pass size/hash reading too.
func shouldCompareResource(_ type: Int) -> Bool { ![3,7,19].contains(type) }
func isKnownResourceType(_ type: Int) -> Bool { [1,2,3,4,5,6,7,8,9,10,11,12,19].contains(type) }
func resourceCoverageIssue(_ types: [Int]) -> String? {
    if types.isEmpty { return "assets_without_resources" }
    if !types.contains(where:shouldCompareResource) { return "assets_without_supported_visual_resources" }
    return nil
}
func coverageMetadataCheck() -> [String:Any] {
    let authorization = PHPhotoLibrary.authorizationStatus(for:.readWrite)
    guard authorization == .authorized else { return ["state":"blocked","code":"DIAGNOSTIC_CONTEXT_NOT_AUTHORIZED","authorization_status":authorization.rawValue] }
    let options = PHFetchOptions()
    options.predicate = NSPredicate(format:"mediaType == %d OR mediaType == %d",PHAssetMediaType.image.rawValue,PHAssetMediaType.video.rawValue)
    options.includeHiddenAssets = true; options.includeAllBurstAssets = true
    let assets = PHAsset.fetchAssets(with:options)
    guard assets.count <= 250000 else { return ["state":"blocked","code":"METADATA_DIAGNOSTIC_LIMIT"] }
    var counts: [String:Int] = [:], types: [String:Int] = [:]
    for i in 0..<assets.count {
        autoreleasepool {
            let asset = assets.object(at:i)
            let resources = PHAssetResource.assetResources(for:asset)
            for resource in resources { types[String(resource.type.rawValue),default:0] += 1 }
            if let issue = resourceCoverageIssue(resources.map { $0.type.rawValue }) {
                counts[issue,default:0] += 1
                if asset.isHidden { counts["uncovered_hidden_assets",default:0] += 1 }
            }
        }
    }
    return ["state":"completed","photos_assets":assets.count,"coverage_issues":counts,"resource_types":types,
            "resource_bytes_requested":false,"network_downloads_requested":false,"library_mutations_requested":false]
}

final class Comparison: NSObject, PHPhotoLibraryChangeObserver {
    let output: URL
    let items: [ArchiveItem]
    let network: Bool
    private let stateLock = NSLock()
    private var libraryChanged = false
    private var cancelled = false
    private var activeStream: StreamHash?
    var isCancelled: Bool { stateLock.lock(); defer { stateLock.unlock() }; return cancelled }
    func cancel() {
        stateLock.lock(); cancelled = true; let stream = activeStream; stateLock.unlock()
        stream?.cancel()
    }
    init(input: URL, output: URL, network: Bool = false) throws {
        self.items = try JSONDecoder().decode(Input.self, from: Data(contentsOf: input)).items
        self.output = output; self.network = network
        super.init()
    }
    func photoLibraryDidChange(_ changeInstance: PHChange) {
        stateLock.lock(); libraryChanged = true; stateLock.unlock()
    }
    func write(_ value: [String: Any], name: String) throws {
        let data = try JSONSerialization.data(withJSONObject: value, options: [.sortedKeys])
        try data.write(to: output.appendingPathComponent(name), options: .atomic)
    }
    private func read(_ resource: PHAssetResource, maximum: Int64, network: Bool) -> (String,Int64,String?) {
        let options = PHAssetResourceRequestOptions(); options.isNetworkAccessAllowed = network
        let stream = StreamHash(limit:maximum)
        stateLock.lock(); activeStream = stream; let stop = cancelled; stateLock.unlock()
        if stop { stream.cancel(); return ("cancelled",0,nil) }
        let request = PHAssetResourceManager.default().requestData(for:resource,options:options,
            dataReceivedHandler:{ stream.receive($0) },completionHandler:{ stream.complete($0) })
        stream.attach(request)
        let result = stream.result(timeout:network ? 600 : 60)
        stateLock.lock(); activeStream = nil; stateLock.unlock()
        return result
    }
    func scan(authorization: PHAuthorizationStatus, progress: @escaping ([String: Any]) -> Void = { _ in }, completion: @escaping () -> Void = {}) {
        do {
            PHPhotoLibrary.shared().register(self)
            defer { PHPhotoLibrary.shared().unregisterChangeObserver(self) }
            let options = PHFetchOptions()
            options.predicate = NSPredicate(format:"mediaType == %d OR mediaType == %d",PHAssetMediaType.image.rawValue,PHAssetMediaType.video.rawValue)
            options.includeHiddenAssets = true; options.includeAllBurstAssets = true
            let assets = PHAsset.fetchAssets(with:options)
            let expected = Set(items.map { "\($0.size):\($0.sha256)" })
            let maximum = items.map(\.size).max() ?? 0
            var coverage = ComparisonCoverage(sizes:Set(items.map(\.size)))
            var matches: [String:[[String:Any]]] = [:]
            var counts: [String:Int] = [:], resourceTypes: [String:Int] = [:]
            var processed = 0, resourceCount = 0, excluded = 0
            var lastSave = Date.distantPast
            let started = ISO8601DateFormatter().string(from:Date())
            func summary(_ state: String) -> [String:Any] {
                stateLock.lock(); let changed = libraryChanged; stateLock.unlock()
                let fullAccess = authorization == .authorized && PHPhotoLibrary.authorizationStatus(for:.readWrite) == .authorized
                let covered = coverage.sizes.filter { coverage.covers($0,completed:state == "completed",authorized:fullAccess,changed:changed) }.sorted()
                return ["state":state,"started":started,"updated":ISO8601DateFormatter().string(from:Date()),
                        "authorization":fullAccess ? "authorized" : "limited",
                        "archive_files":items.count,"photos_assets":assets.count,"assets_scanned":processed,
                        "resources_seen":resourceCount,"resources_excluded":excluded,"resource_outcomes":counts,"resource_type_counts":resourceTypes,
                        "matched_archive_files":matches.count,"library_change_observed":changed,
                        "network_downloads_allowed":network,"hidden_assets_included":true,
                        "scope":"accessible_PhotoKit_image_video_resources_only",
                        "comparison":"complete_resource_sha256_and_size","library_mutations_requested":false,
                        "coverage_version":1,"covered_sizes":covered,"unresolved_sizes":coverage.unresolvedSizes.sorted(),
                        "unknown_resource":coverage.unknownResource]
            }
            try write(summary("scanning"),name:"progress.json"); progress(summary("scanning"))
            for i in 0..<assets.count {
                if isCancelled { break }
                autoreleasepool {
                    let asset = assets.object(at:i)
                    let resources = PHAssetResource.assetResources(for:asset)
                    let readable = resources.filter { shouldCompareResource($0.type.rawValue) }
                    for resource in resources { resourceTypes[String(resource.type.rawValue),default:0] += 1 }
                    if let issue = resourceCoverageIssue(resources.map { $0.type.rawValue }) {
                        coverage.unknownResource = true; counts[issue,default:0] += 1
                    }
                    resourceCount += resources.count; excluded += resources.count-readable.count
                    for resource in readable {
                        if isCancelled { break }
                        let unfamiliar = !isKnownResourceType(resource.type.rawValue)
                        if unfamiliar { counts["unfamiliar_resources_checked",default:0] += 1 }
                        var knownSize: Int64?
                        if #available(macOS 27.0, *) { knownSize = resource.dataSize.map { Int64($0) } }
                        if let size = knownSize, size >= 0, !coverage.sizes.contains(size) {
                            counts["excluded_by_known_size",default:0] += 1; continue
                        }
                        var result = read(resource,maximum:maximum,network:false)
                        if result.0 == "not_available_locally" {
                            counts["cloud_required",default:0] += 1
                            if network && !isCancelled {
                                counts["cloud_download_requested",default:0] += 1
                                progress(summary("scanning"))
                                result = read(resource,maximum:maximum,network:true)
                                if result.0 == "hashed" { counts["cloud_read",default:0] += 1 }
                            }
                        }
                        let (status,size,digest) = result
                        counts[status,default:0] += 1; coverage.observe(status,knownSize:knownSize)
                        if unfamiliar { counts["unfamiliar_"+status,default:0] += 1 }
                        if let digest = digest, expected.contains("\(size):\(digest)") {
                            matches["\(size):\(digest)",default:[]].append(["asset_id":asset.localIdentifier,
                                "filename":resource.originalFilename,"resource_type":resource.type.rawValue])
                        }
                    }
                }
                if isCancelled { break }
                processed += 1
                if Date().timeIntervalSince(lastSave) >= 2 {
                    try write(summary("scanning"),name:"progress.json"); progress(summary("scanning")); lastSave = Date()
                }
            }
            let state = isCancelled ? "cancelled" : "completed"
            var result = summary(state); result["matches"] = matches
            try write(result,name:"result.json"); try write(summary(state),name:"progress.json"); progress(summary(state))
        } catch {
            try? write(["state":"failed","code":"COMPARISON_LOCAL_FAILURE"],name:"progress.json")
        }
        completion()
    }
}
