import AppKit
import Foundation

// Use the same drawn mark as the editor. No external art or fonts.
let file = URL(fileURLWithPath: CommandLine.arguments[1])
func chunk(_ tag: String, _ payload: Data) -> Data {
    var header = Data(tag.utf8)
    var length = UInt32(payload.count + 8).bigEndian
    withUnsafeBytes(of: &length) { header.append(contentsOf: $0) }
    header.append(payload)
    return header
}
let tags = [16:["icp4","ic11"], 32:["icp5","ic12"], 128:["ic07","ic13"],
            256:["ic08","ic14"], 512:["ic09","ic10"]]
var payload = Data()
for base in [16, 32, 128, 256, 512] {
    for scale in [1,2] {
        let px = base * scale
        guard let bitmap = NSBitmapImageRep(bitmapDataPlanes:nil, pixelsWide:px, pixelsHigh:px,
            bitsPerSample:8, samplesPerPixel:4, hasAlpha:true, isPlanar:false,
            colorSpaceName:.deviceRGB, bytesPerRow:0, bitsPerPixel:0),
              let context = NSGraphicsContext(bitmapImageRep:bitmap) else { exit(1) }
        NSGraphicsContext.saveGraphicsState()
        NSGraphicsContext.current = context
        context.cgContext.scaleBy(x:CGFloat(px)/1024,y:CGFloat(px)/1024)
        let card = NSBezierPath(roundedRect:NSRect(x:92,y:92,width:840,height:840),xRadius:200,yRadius:200)
        NSGradient(starting:NSColor(srgbRed:0.07,green:0.18,blue:0.70,alpha:1),
                   ending:NSColor(srgbRed:0.23,green:0.42,blue:0.98,alpha:1))!.draw(in:card,angle:72)
        let path = NSBezierPath()
        path.lineCapStyle = .round
        path.lineJoinStyle = .round
        path.lineWidth = 70
        path.move(to:NSPoint(x:710,y:718))
        path.line(to:NSPoint(x:478,y:718))
        path.appendArc(withCenter:NSPoint(x:478,y:512),radius:206,startAngle:90,endAngle:270)
        path.line(to:NSPoint(x:710,y:306))
        path.move(to:NSPoint(x:466,y:512))
        path.line(to:NSPoint(x:769,y:512))
        path.move(to:NSPoint(x:640,y:609))
        path.line(to:NSPoint(x:769,y:512))
        path.line(to:NSPoint(x:640,y:415))
        NSColor.white.setStroke()
        path.stroke()
        NSGraphicsContext.restoreGraphicsState()
        guard let data = bitmap.representation(using:.png,properties:[:]) else { exit(2) }
        payload.append(chunk(tags[base]![scale-1], data))
    }
}
try chunk("icns", payload).write(to: file, options: .withoutOverwriting)
guard let image = NSImage(contentsOf: file), image.isValid,
      Set(image.representations.map { $0.pixelsWide }).isSuperset(of:[16,32,64,128,256,512,1024])
else { exit(3) }
