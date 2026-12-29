import AppKit
import Foundation

// Named palettes only. Never accept an image, a path or drawing code from a page.
// The same drawing supplies the installed icon and the running app's Dock tile.
struct StudioMark: Equatable {
    enum Accent: String, CaseIterable {
        case Orange, Cobalt, Lagoon, Iris, Rose

        // Keep these pairs in sync with themes.css. Light and dark are editor schemes.
        var colors: (light: Int, dark: Int) {
            switch self {
            case .Orange: return (0x9b3c0a, 0xff994f)
            case .Cobalt: return (0x274fd6, 0x9abaff)
            case .Lagoon: return (0x006d71, 0x64d9cf)
            case .Iris: return (0x7340bd, 0xcaacff)
            case .Rose: return (0xae315c, 0xff9fbe)
            }
        }
    }
    let accent: Accent
    let dark: Bool

    init(accent: Accent, dark: Bool) {
        self.accent = accent
        self.dark = dark
    }

    init?(_ body: Any) {
        guard let data = body as? [String: String], data.count == 2,
              let name = data["accent"], let accent = Accent(rawValue: name),
              let scheme = data["scheme"], scheme == "Dark" || scheme == "Light" else { return nil }
        self.init(accent: accent, dark: scheme == "Dark")
    }

    private func color(_ value: Int) -> NSColor {
        NSColor(srgbRed: CGFloat((value >> 16) & 255) / 255,
                green: CGFloat((value >> 8) & 255) / 255,
                blue: CGFloat(value & 255) / 255, alpha: 1)
    }

    func bitmap(_ px: Int) -> NSBitmapImageRep? {
        guard let bitmap = NSBitmapImageRep(bitmapDataPlanes:nil, pixelsWide:px, pixelsHigh:px,
            bitsPerSample:8, samplesPerPixel:4, hasAlpha:true, isPlanar:false,
            colorSpaceName:.deviceRGB, bytesPerRow:0, bitsPerPixel:0),
              let context = NSGraphicsContext(bitmapImageRep:bitmap) else { return nil }
        NSGraphicsContext.saveGraphicsState()
        defer { NSGraphicsContext.restoreGraphicsState() }
        NSGraphicsContext.current = context
        context.cgContext.scaleBy(x:CGFloat(px)/1024, y:CGFloat(px)/1024)
        let card = NSBezierPath(roundedRect:NSRect(x:92,y:92,width:840,height:840),xRadius:200,yRadius:200)
        let base = color(dark ? accent.colors.dark : accent.colors.light)
        let low = base.blended(withFraction: 0.12, of:.black) ?? base
        let high = base.blended(withFraction: 0.09, of:.white) ?? base
        NSGradient(colors:[low,base,high])?.draw(in:card,angle:72)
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
        color(dark ? 0x24190e : 0xffffff).setStroke()
        path.stroke()
        return bitmap
    }

    func image() -> NSImage? {
        let size = NSSize(width: 256, height: 256)
        let image = NSImage(size:size)
        for px in [64, 128, 256, 512] {
            guard let rep = bitmap(px) else { return nil }
            rep.size = size
            image.addRepresentation(rep)
        }
        return image
    }
}

#if EXPORT_STUDIO_ICON
@main
enum ExportIcon {
    static func chunk(_ tag: String, _ payload: Data) -> Data {
        var header = Data(tag.utf8)
        var length = UInt32(payload.count + 8).bigEndian
        withUnsafeBytes(of: &length) { header.append(contentsOf: $0) }
        header.append(payload)
        return header
    }

    static func main() throws {
        let file = URL(fileURLWithPath: CommandLine.arguments[1])
        let tags = [16:["icp4","ic11"], 32:["icp5","ic12"], 128:["ic07","ic13"],
                    256:["ic08","ic14"], 512:["ic09","ic10"]]
        let mark = StudioMark(accent:.Orange, dark:true)
        var payload = Data()
        for base in [16, 32, 128, 256, 512] {
            for scale in [1,2] {
                guard let data = mark.bitmap(base * scale)?.representation(using:.png,properties:[:])
                else { exit(2) }
                payload.append(chunk(tags[base]![scale-1], data))
            }
        }
        try chunk("icns", payload).write(to:file, options:.withoutOverwriting)
        guard let image = NSImage(contentsOf:file), image.isValid,
              Set(image.representations.map { $0.pixelsWide }).isSuperset(of:[16,32,64,128,256,512,1024])
        else { exit(3) }
    }
}
#endif
