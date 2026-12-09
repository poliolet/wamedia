import Foundation
import ImageIO
import CoreGraphics
import CryptoKit

// A confined, read-only helper. No AppKit, Photos, metadata export or networking.
func feature(_ url: URL, expected: String) throws -> [String:Any] {
    let attrs = try FileManager.default.attributesOfItem(atPath:url.path)
    guard (attrs[.size] as? NSNumber)?.intValue ?? Int.max <= 64*1024*1024 else { return ["state":"unsupported"] }
    let data = try Data(contentsOf:url)
    guard SHA256.hash(data:data).map({String(format:"%02x",$0)}).joined() == expected else { throw NSError(domain:"digest",code:1) }
    guard let src = CGImageSourceCreateWithData(data as CFData,[kCGImageSourceShouldCache:false] as CFDictionary), CGImageSourceGetCount(src)==1,
          let props = CGImageSourceCopyPropertiesAtIndex(src,0,nil) as? [CFString:Any],
          let w = props[kCGImagePropertyPixelWidth] as? Int, let h = props[kCGImagePropertyPixelHeight] as? Int,
          w>0, h>0, w<=100000, h<=100000, w*h<=100_000_000,
          let image = CGImageSourceCreateThumbnailAtIndex(src,0,[kCGImageSourceCreateThumbnailFromImageAlways:true,kCGImageSourceCreateThumbnailWithTransform:true,kCGImageSourceThumbnailMaxPixelSize:128,kCGImageSourceShouldCacheImmediately:true] as CFDictionary) else { return ["state":"unsupported"] }
    // Reject alpha-bearing images: flattening can hide meaningful differences.
    guard [.none,.noneSkipFirst,.noneSkipLast].contains(image.alphaInfo) else { return ["state":"unsupported"] }
    let orientation = props[kCGImagePropertyOrientation] as? Int ?? 1
    let width = orientation>=5 ? h:w, height = orientation>=5 ? w:h
    let space = CGColorSpace(name:CGColorSpace.sRGB)!
    var pixels=[UInt8](repeating:0,count:16*16*4)
    let ok=pixels.withUnsafeMutableBytes { raw -> Bool in
        guard let ctx=CGContext(data:raw.baseAddress,width:16,height:16,bitsPerComponent:8,bytesPerRow:64,space:space,bitmapInfo:CGImageAlphaInfo.noneSkipLast.rawValue) else { return false }
        ctx.interpolationQuality = .high; ctx.draw(image,in:CGRect(x:0,y:0,width:16,height:16));return true
    }
    guard ok else { return ["state":"unsupported"] }
    var rgb=[Int]();for i in stride(from:0,to:pixels.count,by:4) { rgb += pixels[i..<i+3].map(Int.init) }
    var dh:UInt64=0
    for y in 0..<8 { for x in 0..<8 {
        let a=(y*2*16+x*2)*3,b=(y*2*16+min(15,x*2+1))*3
        let left=rgb[a]+rgb[a+1]+rgb[a+2],right=rgb[b]+rgb[b+1]+rgb[b+2]
        dh=(dh<<1)|(left>right ? 1:0)
    }}
    return ["state":"complete","width":width,"height":height,"rgb":rgb,"dhash":String(format:"%016llx",dh)]
}
@main struct ImageFeatures {
    static func main() {
        do {
            guard CommandLine.arguments.count==3 else { exit(2) }
            let result=try feature(URL(fileURLWithPath:CommandLine.arguments[1]),expected:CommandLine.arguments[2])
            FileHandle.standardOutput.write(try JSONSerialization.data(withJSONObject:result))
        } catch { exit(1) }
    }
}
