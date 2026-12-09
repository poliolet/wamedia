import Foundation
import Darwin
@main struct DuplicateSandboxCanary {
    static func main() {
        let forbidden=CommandLine.arguments[1],out=CommandLine.arguments[2]
        guard (try? Data(contentsOf:URL(fileURLWithPath:forbidden))) == nil else { exit(10) }
        do {try Data("invented".utf8).write(to:URL(fileURLWithPath:out));exit(11)} catch {}
        let fd=socket(AF_INET,SOCK_STREAM,0);guard fd>=0 else {exit(0)}
        defer {close(fd)}
        var address=sockaddr_in();address.sin_family=sa_family_t(AF_INET);address.sin_port=UInt16(9).bigEndian
        address.sin_addr.s_addr=inet_addr("127.0.0.1")
        let result=withUnsafePointer(to:&address) { ptr in ptr.withMemoryRebound(to:sockaddr.self,capacity:1) { connect(fd,$0,socklen_t(MemoryLayout<sockaddr_in>.size)) } }
        guard result == -1 && errno == EPERM else { exit(12) }
        print("read, write, network denied")
    }
}
