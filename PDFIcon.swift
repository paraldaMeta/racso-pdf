import AppKit
let img = NSImage(size: NSSize(width:1024,height:1024))
img.lockFocus()
let box = NSBezierPath(roundedRect:NSRect(x:78,y:78,width:868,height:868), xRadius:196,yRadius:196)
NSGradient(starting:NSColor(srgbRed:0.22,green:0.20,blue:0.26,alpha:1), ending:NSColor(srgbRed:0.05,green:0.045,blue:0.08,alpha:1))!.draw(in:box,angle:-68)
NSColor.white.withAlphaComponent(0.18).setStroke();box.lineWidth=4;box.stroke()
for i in 0...2 {
 let x=CGFloat(247+i*89), y=CGFloat(244+i*28), w:CGFloat=354, h=1024-2*y
 let p=NSBezierPath()
 p.move(to:.init(x:x+42,y:y))
 for (a,b) in [(w,CGFloat(0)),(w,h-112),(w-112,h),(0,h),(0,0)] {
   let pt=NSPoint(x:x+a,y:y+b)
   let next:NSPoint
   if b==0 && a==w {next = .init(x:x+w,y:y+h-112)}
   else if b==h-112 {next = .init(x:x+w-112,y:y+h)}
   else if b==h && a>0 {next = .init(x:x,y:y+h)}
   else if b==h {next = .init(x:x,y:y)}
   else {next = .init(x:x+w,y:y)}
   p.appendArc(from:pt,to:next,radius: a==w-112 || b==h-112 ? 16 : 42)
 }
 p.close()
 NSGradient(starting:NSColor(srgbRed:1,green:0.9,blue:0.74,alpha:0.44+CGFloat(i)*0.28),ending:NSColor(srgbRed:0.98,green:0.46,blue:0.46,alpha:0.36+CGFloat(i)*0.32))!.draw(in:p,angle:-62)
 if i==2 {
  let fold=NSBezierPath()
  fold.move(to:.init(x:x+w-112,y:y+h-3))
  fold.line(to:.init(x:x+w-112,y:y+h-79))
  fold.appendArc(from:.init(x:x+w-112,y:y+h-112),to:.init(x:x+w,y:y+h-112),radius:33)
  fold.line(to:.init(x:x+w-3,y:y+h-112));fold.close()
  NSColor(white:1,alpha:0.68).setFill();fold.fill()
  let attrs:[NSAttributedString.Key:Any] = [.font:NSFont.systemFont(ofSize:113,weight:.heavy),.foregroundColor:NSColor(srgbRed:0.17,green:0.11,blue:0.18,alpha:1)]
  let label="PDF" as NSString
  label.draw(at:.init(x:x+(w-label.size(withAttributes:attrs).width)/2,y:y+54),withAttributes:attrs)
 }
}
img.unlockFocus()
try NSBitmapImageRep(data:img.tiffRepresentation!)!.representation(using:.png,properties:[:])!.write(to:URL(fileURLWithPath:"icon.png"))
