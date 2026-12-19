// Build the app icon from the same four-point compass used by the navigation bar.
import Cocoa

let folder = URL(fileURLWithPath: CommandLine.arguments[1])
for size in [16,32,128,256,512] {
    for scale in [1,2] {
        let px = size * scale
        let bitmap = NSBitmapImageRep(bitmapDataPlanes:nil, pixelsWide:px, pixelsHigh:px,
            bitsPerSample:8, samplesPerPixel:4, hasAlpha:true, isPlanar:false,
            colorSpaceName:.deviceRGB, bytesPerRow:0, bitsPerPixel:0)!
        NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep:bitmap)
        let ctx = NSGraphicsContext.current!.cgContext
        ctx.scaleBy(x:CGFloat(px)/100,y:CGFloat(px)/100)
        NSColor(red:0.08, green:0.25, blue:0.22, alpha:1).setFill()
        NSBezierPath(roundedRect:NSRect(x:7,y:7,width:86,height:86),xRadius:20,yRadius:20).fill()
        NSColor(red:0.93, green:0.89, blue:0.69, alpha:1).set()
        ctx.setLineWidth(1.6)
        ctx.strokeEllipse(in:CGRect(x:25,y:25,width:50,height:50))
        ctx.translateBy(x:50,y:50)
        ctx.move(to:CGPoint(x:0,y:35))
        for _ in 0..<4 {
            ctx.addQuadCurve(to:CGPoint(x:-35,y:0),control:CGPoint(x:-3,y:3))
            ctx.rotate(by:.pi/2)
        }
        ctx.fillPath()
        NSColor(red:0.08, green:0.25, blue:0.22, alpha:1).setFill()
        ctx.fillEllipse(in:CGRect(x:-5,y:-5,width:10,height:10))
        let name = "icon_" + String(size) + "x" + String(size) + (scale == 2 ? "@2x" : "") + ".png"
        try bitmap.representation(using:.png,properties:[:])!.write(to:folder.appendingPathComponent(name))
    }
}
