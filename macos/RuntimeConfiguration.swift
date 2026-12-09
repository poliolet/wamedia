import Foundation

// Portable builds never fall back to a host interpreter. Resolve after launch
// so moving the app (including App Translocation) cannot stale the runtime path.
func runtimePython(resources: URL) throws -> URL {
    enum ConfigurationError: Error { case invalid }
    let data = try Data(contentsOf: resources.appendingPathComponent("runtime-config.json"))
    guard let config = try JSONSerialization.jsonObject(with: data) as? [String: String] else { throw ConfigurationError.invalid }
    if config["mode"] == "bundled" {
        guard let relative = config["python_relative"], !relative.isEmpty,
              !relative.hasPrefix("/"), !relative.split(separator:"/").contains("..") else { throw ConfigurationError.invalid }
        let root = resources.resolvingSymlinksInPath().standardizedFileURL
        let executable = root.appendingPathComponent(relative).resolvingSymlinksInPath().standardizedFileURL
        guard executable.path.hasPrefix(root.path + "/"), FileManager.default.isExecutableFile(atPath: executable.path) else { throw ConfigurationError.invalid }
        return executable
    }
    guard config["mode"] == "development", let path = config["python"], path.hasPrefix("/") else { throw ConfigurationError.invalid }
    return URL(fileURLWithPath:path)
}

func configureRuntimeProcess(_ process: Process, resources: URL, storage: URL) throws {
    process.executableURL = try runtimePython(resources: resources)
    process.arguments = ["-B", "-I", "-S", resources.appendingPathComponent("runtime/preview/gui_bridge.py").path, storage.path]
    process.environment = ["PATH": "/usr/bin:/bin", "LANG": "en_US.UTF-8"]
}

// A diagnostic entrypoint for packaging tests: no UI, no Photos and no real
// application storage. Uses the identical process configuration as the bridge.
func runtimeSmoke(output: URL) throws {
    enum SmokeError: Error { case failed }
    let root=URL(fileURLWithPath:"/private/tmp",isDirectory:true).appendingPathComponent("wamedia-runtime-"+UUID().uuidString)
    try FileManager.default.createDirectory(at:root,withIntermediateDirectories:true,attributes:[.posixPermissions:0o700])
    defer { try? FileManager.default.removeItem(at:root) }
    let process=Process(), input=Pipe(), out=Pipe(), error=Pipe()
    try configureRuntimeProcess(process,resources:Bundle.main.resourceURL!,storage:root.appendingPathComponent("empty-storage"))
    process.standardInput=input;process.standardOutput=out;process.standardError=error
    try process.run()
    try input.fileHandleForWriting.write(contentsOf:Data("{\"operation\":\"list\"}\n".utf8))
    try input.fileHandleForWriting.close()
    let bytes=out.fileHandleForReading.readDataToEndOfFile()
    let errors=error.fileHandleForReading.readDataToEndOfFile()
    process.waitUntilExit()
    guard process.terminationStatus==0, errors.isEmpty,
          let result=try JSONSerialization.jsonObject(with:bytes) as? [String:Any],
          result["type"] as? String == "archives",let data=result["data"] as? [String:Any],
          let archives=data["archives"] as? [Any],archives.isEmpty else { throw SmokeError.failed }
    try JSONSerialization.data(withJSONObject:["result":"passed","native_bridge":true,"personal_data_accessed":false],options:.sortedKeys).write(to:output,options:.withoutOverwriting)
}
