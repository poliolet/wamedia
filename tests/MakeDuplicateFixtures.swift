import Foundation
import CoreGraphics
import ImageIO
import UniformTypeIdentifiers

// Draw an invented scene at several resolutions; no user images or windows.
@main struct MakeDuplicateFixtures {
    static func main() throws {
        let folder=URL(fileURLWithPath:CommandLine.arguments[1]);try FileManager.default.createDirectory(at:folder,withIntermediateDirectories:true)
        for (name,w,h,variant,orientation) in [("small",400,300,0,1),("large",1600,1200,0,1),("medium",800,600,0,1),("largest",2000,1500,0,1),("edited",800,600,1,1),("other",800,600,2,1),("rotated",300,400,0,6)] {
            let ctx=CGContext(data:nil,width:w,height:h,bitsPerComponent:8,bytesPerRow:w*4,space:CGColorSpace(name:CGColorSpace.sRGB)!,bitmapInfo:CGImageAlphaInfo.noneSkipLast.rawValue)!
            ctx.scaleBy(x:CGFloat(w)/400,y:CGFloat(h)/300)
            let colors=[CGColor(red:0.1,green:0.2,blue:0.8,alpha:1),CGColor(red:0.9,green:0.7,blue:0.2,alpha:1)] as CFArray
            ctx.drawLinearGradient(CGGradient(colorsSpace:CGColorSpace(name:CGColorSpace.sRGB),colors:colors,locations:[0,1])!,start:CGPoint(x:0,y:0),end:CGPoint(x:400,y:300),options:[])
            ctx.setFillColor(CGColor(red:0.8,green:0.1,blue:0.2,alpha:1));ctx.fillEllipse(in:CGRect(x:70,y:50,width:130,height:150))
            ctx.setFillColor(CGColor(red:0.2,green:0.8,blue:0.3,alpha:1));ctx.fill(CGRect(x:250,y:180,width:100,height:90))
            if variant==1 {ctx.setFillColor(CGColor(gray:1,alpha:1));ctx.fill(CGRect(x:20,y:10,width:350,height:50))}
            if variant==2 {ctx.setFillColor(CGColor(gray:0.1,alpha:1));ctx.fill(CGRect(x:0,y:0,width:300,height:250))}
            let dest=CGImageDestinationCreateWithURL(folder.appendingPathComponent(name+".jpg") as CFURL,UTType.jpeg.identifier as CFString,1,nil)!
            CGImageDestinationAddImage(dest,ctx.makeImage()!,[kCGImageDestinationLossyCompressionQuality:0.9,kCGImagePropertyOrientation:orientation] as CFDictionary)
            precondition(CGImageDestinationFinalize(dest))
        }
        try Data("invented invalid image".utf8).write(to:folder.appendingPathComponent("invalid.jpg"))
    }
}
