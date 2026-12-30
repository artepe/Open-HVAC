// Encode the panel URL on the Mac. No external QR service or temporary image.
import Foundation
import CoreImage
import AppKit

let filter = CIFilter(name: "CIQRCodeGenerator")!
filter.setValue(Data(CommandLine.arguments[1].utf8), forKey: "inputMessage")
filter.setValue("M", forKey: "inputCorrectionLevel")
let image = filter.outputImage!.transformed(by: CGAffineTransform(scaleX: 12, y: 12))
let cg = CIContext(options: nil).createCGImage(image, from: image.extent)!
let bitmap = NSBitmapImageRep(cgImage: cg)
FileHandle.standardOutput.write(bitmap.representation(using: .png, properties: [:])!)
