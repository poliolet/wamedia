import Foundation

@main struct RuntimeConfigurationTests {
    static func main() throws {
        let root=FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at:root,withIntermediateDirectories:true)
        defer { try? FileManager.default.removeItem(at:root) }
        let executable=root.appendingPathComponent("python/bin/python3")
        try FileManager.default.createDirectory(at:executable.deletingLastPathComponent(),withIntermediateDirectories:true)
        try Data("invented".utf8).write(to:executable)
        try FileManager.default.setAttributes([.posixPermissions:0o755],ofItemAtPath:executable.path)
        func config(_ value:[String:String]) throws {
            try JSONSerialization.data(withJSONObject:value).write(to:root.appendingPathComponent("runtime-config.json"))
        }
        try config(["mode":"bundled","python_relative":"python/bin/python3"])
        let initial=try runtimePython(resources:root)
        precondition(initial.path == executable.resolvingSymlinksInPath().path)
        for path in ["", "/usr/bin/python3", "../outside", "python/../../outside"] {
            try config(["mode":"bundled","python_relative":path,"python":"/usr/bin/python3"])
            do { _ = try runtimePython(resources:root); fatalError("Unsafe path accepted") } catch { }
        }
        let redirected=root.appendingPathComponent("redirect")
        try FileManager.default.createSymbolicLink(at:redirected,withDestinationURL:URL(fileURLWithPath:"/bin/sh"))
        try config(["mode":"bundled","python_relative":"redirect"])
        do { _ = try runtimePython(resources:root); fatalError("Symlink escape accepted") } catch { }
        try config(["mode":"bundled","python":"/usr/bin/python3"])
        do { _ = try runtimePython(resources:root); fatalError("Host fallback accepted") } catch { }
        let moved=root.deletingLastPathComponent().appendingPathComponent(root.lastPathComponent+" moved")
        try config(["mode":"bundled","python_relative":"python/bin/python3"])
        try FileManager.default.moveItem(at:root,to:moved)
        defer { try? FileManager.default.removeItem(at:moved) }
        let result=try runtimePython(resources:moved)
        precondition(result.path.hasPrefix(moved.resolvingSymlinksInPath().path+"/"))
        print("Runtime configuration: relocation, traversal, redirects and no fallback passed")
    }
}
