import AppKit
import Photos
import Foundation
final class Delegate: NSObject, NSApplicationDelegate {
    var comparison: Comparison?
    func applicationDidFinishLaunching(_ notification: Notification) {
        do {
            guard CommandLine.arguments.count == 3 else { NSApp.terminate(nil); return }
            let input = URL(fileURLWithPath: CommandLine.arguments[1])
            let output = URL(fileURLWithPath: CommandLine.arguments[2], isDirectory: true)
            let runner = try Comparison(input: input, output: output)
            comparison = runner
            try runner.write(["state": "awaiting_photos_permission"], name: "progress.json")
            PHPhotoLibrary.requestAuthorization(for: .readWrite) { status in
                if status == .authorized || status == .limited {
                    DispatchQueue.global(qos: .utility).async { runner.scan(authorization: status, completion: { DispatchQueue.main.async { NSApp.terminate(nil) } }) }
                } else {
                    try? runner.write(["state": "blocked", "code": "PHOTOS_PERMISSION_REQUIRED"], name: "progress.json")
                    DispatchQueue.main.async { NSApp.terminate(nil) }
                }
            }
        } catch { NSApp.terminate(nil) }
    }
}

@main enum HelperMain { static func main() {
umask(0o077)
if CommandLine.arguments == [CommandLine.arguments[0], "--self-test"] {
    let stream = StreamHash(limit: 100)
    stream.receive(Data("a".utf8)); stream.receive(Data("bc".utf8)); stream.complete(nil)
    let result = stream.result()
    precondition(result.0 == "hashed" && result.1 == 3 && result.2 == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")
    let large = StreamHash(limit: 2); large.receive(Data("abc".utf8))
    precondition(large.result().0 == "larger_than_archive_maximum")
    let missing = StreamHash(limit: 100)
    missing.receive(Data("partial".utf8))
    missing.complete(NSError(domain: PHPhotosErrorDomain, code: PHPhotosError.Code.networkAccessRequired.rawValue))
    precondition(missing.result().2 == nil)
    let timeout = StreamHash(limit: 100)
    precondition(timeout.result(timeout: 0.001).0 == "resource_timeout")
    let cancelled = StreamHash(limit: 100); cancelled.receive(Data("partial".utf8)); cancelled.cancel(); cancelled.complete(nil)
    let cancellation = cancelled.result(); precondition(cancellation.0 == "cancelled" && cancellation.2 == nil)
    print("Invented streaming hash tests passed; no Photos access requested.")
    exit(0)
}
let app = NSApplication.shared
let delegate = Delegate()
app.delegate = delegate
app.setActivationPolicy(.regular)
app.run()

}}
