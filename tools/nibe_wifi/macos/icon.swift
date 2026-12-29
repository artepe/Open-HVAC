// Build the icon at each macOS scale without external artwork.
import AppKit

let folder = URL(fileURLWithPath: CommandLine.arguments[1], isDirectory: true)
for size in [16, 32, 128, 256, 512] {
    for scale in [1, 2] {
        let pixels = size * scale
        let image = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: pixels, pixelsHigh: pixels,
                                     bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false,
                                     colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
        NSGraphicsContext.saveGraphicsState()
        let context = NSGraphicsContext(bitmapImageRep: image)!
        NSGraphicsContext.current = context
        context.cgContext.scaleBy(x: CGFloat(pixels) / 1024, y: CGFloat(pixels) / 1024)

        let tile = NSBezierPath(roundedRect: NSRect(x: 96, y: 96, width: 832, height: 832),
                                xRadius: 194, yRadius: 194)
        let top = NSColor(srgbRed: 0.08, green: 0.23, blue: 0.30, alpha: 1)
        let bottom = NSColor(srgbRed: 0.02, green: 0.065, blue: 0.15, alpha: 1)
        NSGradient(starting: top, ending: bottom)!.draw(in: tile, angle: -72)
        NSColor.white.withAlphaComponent(0.13).setStroke()
        tile.lineWidth = 6
        tile.stroke()

        // Match the three tilted waves in the dashboard.
        context.cgContext.translateBy(x: 512, y: 512)
        context.cgContext.rotate(by: 32 * .pi / 180)
        let heat = NSBezierPath()
        heat.lineCapStyle = .round
        heat.lineWidth = pixels < 64 ? 78 : 72
        for offset in [-152, 0, 152] {
            let y = CGFloat(offset)
            heat.move(to: NSPoint(x: -274, y: y))
            heat.curve(to: NSPoint(x: 0, y: y),
                       controlPoint1: NSPoint(x: -183, y: y + 72),
                       controlPoint2: NSPoint(x: -91, y: y + 72))
            heat.curve(to: NSPoint(x: 274, y: y),
                       controlPoint1: NSPoint(x: 91, y: y - 72),
                       controlPoint2: NSPoint(x: 183, y: y - 72))
        }
        NSColor(srgbRed: 0.38, green: 0.97, blue: 0.81, alpha: 1).setStroke()
        heat.stroke()
        NSGraphicsContext.restoreGraphicsState()

        let name = "icon_\(size)x\(size)\(scale == 1 ? "" : "@2x").png"
        try image.representation(using: .png, properties: [:])!.write(to: folder.appendingPathComponent(name))
    }
}
