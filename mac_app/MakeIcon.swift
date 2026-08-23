// 生成「洒脱」图标:米白圆角底 + 赭红「洒」字
import AppKit

let size: CGFloat = 1024
let img = NSImage(size: NSSize(width: size, height: size))
img.lockFocus()

let rect = NSRect(x: 60, y: 60, width: size - 120, height: size - 120)
let path = NSBezierPath(roundedRect: rect, xRadius: 220, yRadius: 220)
NSColor(calibratedRed: 0.968, green: 0.957, blue: 0.937, alpha: 1).setFill()
path.fill()

let ch = "洒" as NSString
let font = NSFont(name: "PingFangSC-Semibold", size: 620)
    ?? NSFont.systemFont(ofSize: 620, weight: .semibold)
let attrs: [NSAttributedString.Key: Any] = [
    .font: font,
    .foregroundColor: NSColor(calibratedRed: 0.66, green: 0.30, blue: 0.21, alpha: 1),
]
let chSize = ch.size(withAttributes: attrs)
ch.draw(at: NSPoint(x: (size - chSize.width) / 2, y: (size - chSize.height) / 2 - 20),
        withAttributes: attrs)

img.unlockFocus()

guard let tiff = img.tiffRepresentation,
      let rep = NSBitmapImageRep(data: tiff),
      let png = rep.representation(using: .png, properties: [:]) else {
    fatalError("render failed")
}
let out = CommandLine.arguments.count > 1 ? CommandLine.arguments[1] : "icon_1024.png"
try png.write(to: URL(fileURLWithPath: out))
print("written: \(out)")
