// Draws the app icon (1024x1024 PNG). Usage: swift make_icon.swift out.png
import AppKit

let size: CGFloat = 1024
let out = CommandLine.arguments.count > 1 ? CommandLine.arguments[1] : "icon.png"

let rep = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: Int(size), pixelsHigh: Int(size),
                           bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false,
                           colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
NSGraphicsContext.saveGraphicsState()
NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: rep)

// rounded-square background with a gradient
let inset: CGFloat = 100
let rect = NSRect(x: inset, y: inset, width: size - 2 * inset, height: size - 2 * inset)
let shape = NSBezierPath(roundedRect: rect, xRadius: 185, yRadius: 185)
NSGradient(colors: [NSColor(calibratedRed: 0.10, green: 0.16, blue: 0.42, alpha: 1),
                    NSColor(calibratedRed: 0.42, green: 0.20, blue: 0.70, alpha: 1)])!
    .draw(in: shape, angle: -60)

// waveform bars on the left
NSColor.white.setFill()
let heights: [CGFloat] = [120, 260, 380, 220, 330, 160]
for (i, h) in heights.enumerated() {
    let x = 210 + CGFloat(i) * 52
    NSBezierPath(roundedRect: NSRect(x: x, y: 512 - h / 2, width: 30, height: h), xRadius: 15, yRadius: 15).fill()
}

// arrow
let arrow = NSBezierPath()
arrow.move(to: NSPoint(x: 560, y: 512))
arrow.line(to: NSPoint(x: 760, y: 512))
arrow.lineWidth = 46
arrow.lineCapStyle = .round
NSColor.white.setStroke()
arrow.stroke()
let head = NSBezierPath()
head.move(to: NSPoint(x: 700, y: 600))
head.line(to: NSPoint(x: 800, y: 512))
head.line(to: NSPoint(x: 700, y: 424))
head.lineWidth = 46
head.lineCapStyle = .round
head.lineJoinStyle = .round
head.stroke()

// faders under the arrow
for (i, y) in [300.0, 250.0].enumerated() {
    let line = NSBezierPath()
    line.move(to: NSPoint(x: 580, y: y))
    line.line(to: NSPoint(x: 800, y: y))
    line.lineWidth = 12
    line.lineCapStyle = .round
    NSColor.white.withAlphaComponent(0.55).setStroke()
    line.stroke()
    NSColor.white.setFill()
    let kx: CGFloat = i == 0 ? 690 : 620
    NSBezierPath(roundedRect: NSRect(x: kx, y: y - 22, width: 44, height: 44), xRadius: 10, yRadius: 10).fill()
}

NSGraphicsContext.restoreGraphicsState()
try! rep.representation(using: .png, properties: [:])!.write(to: URL(fileURLWithPath: out))
