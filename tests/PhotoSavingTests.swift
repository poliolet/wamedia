import Foundation
import CryptoKit

final class FakeSavingLibrary: SavingLibrary {
    var changed = false
    var complete = true
    var values: [String:String] = [:]
    var creates = 0
    var wrongRead = false
    var uncertainCommit = false
    var unresolvedSizes: Set<Int64> = []
    var unknown = false
    func scan(_ items: [ArchiveItem], network: Bool, cancelled: () -> Bool, progress: (Int,Int) -> Void) throws -> LibraryScan {
        if cancelled() { throw SaveFailure("PAUSED") }
        return LibraryScan(matches:values,complete:complete,unresolvedSizes:unresolvedSizes,unknownResources:unknown)
    }
    func verify(_ id: String,item:ArchiveItem,network:Bool) -> Bool { !wrongRead && values[mediaKey(item)] == id }
    func create(_ file: URL,item:ArchiveItem,name:String) throws -> String {
        precondition(try! fileDigest(file) == mediaKey(item)); creates += 1; values[mediaKey(item)] = "invented-id"
        if uncertainCommit { throw SaveFailure("INVENTED_INTERRUPTION") }; return "invented-id"
    }
    func cancel() {}
}

@main enum PhotoSavingTests {
    static func main() throws {
        umask(0o077)
        let root = URL(fileURLWithPath:NSTemporaryDirectory()).appendingPathComponent("wamedia-save-tests-"+UUID().uuidString)
        try FileManager.default.createDirectory(at:root,withIntermediateDirectories:true,attributes:[.posixPermissions:0o700])
        let canonical = root.resolvingSymlinksInPath(); defer { try? FileManager.default.removeItem(at:canonical) }
        for scenario in ["new","existing","partial","wrong-read","uncertain","changed","cancel","sized-unknown","unknown-size"] {
            let folder = canonical.appendingPathComponent(scenario+"/state/photos"), archive = canonical.appendingPathComponent(scenario+"/archive")
            try FileManager.default.createDirectory(at:folder,withIntermediateDirectories:true,attributes:[.posixPermissions:0o700])
            let exports = archive.appendingPathComponent("exports/unknown-date")
            try FileManager.default.createDirectory(at:exports,withIntermediateDirectories:true,attributes:[.posixPermissions:0o700])
            try Data().write(to:archive.appendingPathComponent(".lock"))
            let data = Data("INVENTED-PHOTO".utf8), hash = SHA256.hash(data:Data("INVENTED-PHOTO".utf8)).map { String(format:"%02x",$0) }.joined()
            let item = ArchiveItem(relative:"unknown-date/"+hash+".png",sha256:hash,size:Int64(data.count),kind:"png")
            let source = archive.appendingPathComponent("exports").appendingPathComponent(item.relative); try data.write(to:source)
            let sourceBefore = try FileManager.default.attributesOfItem(atPath:source.path)[.modificationDate] as! Date
            try JSONEncoder().encode(Input(items:[item])).write(to:folder.appendingPathComponent("input.json"))
            try JSONSerialization.data(withJSONObject:["archive":archive.path]).write(to:folder.appendingPathComponent("context.json"))
            let fake = FakeSavingLibrary()
            if scenario == "existing" { fake.values[mediaKey(item)] = "existing-id" }
            if scenario == "partial" { fake.complete = false }
            if scenario == "wrong-read" { fake.wrongRead = true }
            if scenario == "uncertain" { fake.uncertainCommit = true }
            if scenario == "sized-unknown" { fake.unresolvedSizes = [item.size+1] }
            if scenario == "unknown-size" { fake.unknown = true }
            var saving: PhotoSaving? = try PhotoSaving(folder:folder,network:false,library:fake)
            let plan = try saving!.plan { _,_ in }
            if scenario == "changed" { fake.changed = true }
            if scenario == "cancel" { saving!.cancel() }
            var failure: String?
            do { let result = try saving!.execute { _,_ in }; precondition(result.verified == (scenario == "partial" || scenario == "unknown-size" ? 0 : 1)) }
            catch { failure = (error as? SaveFailure)?.code ?? "unexpected" }
            switch scenario {
            case "new","sized-unknown":precondition(plan.new == 1 && fake.creates == 1 && failure == nil)
            case "existing":precondition(plan.existing == 1 && fake.creates == 0)
            case "partial","unknown-size":precondition(plan.blocked == 1 && fake.creates == 0)
            case "wrong-read":precondition(failure == "PHOTOS_IMPORT_UNVERIFIED")
            case "uncertain":precondition(failure == "INVENTED_INTERRUPTION")
            case "changed":precondition(failure == "PHOTOS_CHANGED_REPLAN" && fake.creates == 0)
            case "cancel":precondition(failure == "PAUSED" && fake.creates == 0)
            default:break
            }
            if ["new","wrong-read","uncertain"].contains(scenario) {
                let creates = fake.creates; saving = nil; fake.wrongRead = false; fake.uncertainCommit = false
                saving = try PhotoSaving(folder:folder,network:false,library:fake)
                _ = try saving!.plan { _,_ in }; _ = try saving!.execute { _,_ in }; precondition(fake.creates == creates)
                // If a previously committed item disappears, block reimport.
                fake.values = [:]; saving = nil; saving = try PhotoSaving(folder:folder,network:false,library:fake)
                let next = try saving!.plan { _,_ in }; precondition(next.blocked == 1)
                _ = try saving!.execute { _,_ in }; precondition(fake.creates == creates)
            }
            let afterData = try Data(contentsOf:source); precondition(afterData == data)
            let afterDate = try FileManager.default.attributesOfItem(atPath:source.path)[.modificationDate] as! Date; precondition(afterDate == sourceBefore)
        }
        print("Photos saving adapter checks passed; no real PhotoKit access or library writes.")
    }
}
