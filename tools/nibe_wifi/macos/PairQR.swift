import AppKit
import CoreImage

let input = FileHandle.standardInput.readDataToEndOfFile()
let filter = CIFilter(name: "CIQRCodeGenerator")!
filter.setValue(input, forKey: "inputMessage")
filter.setValue("M", forKey: "inputCorrectionLevel")
let image = filter.outputImage!.transformed(by: CGAffineTransform(scaleX: 8, y: 8))
let bitmap = NSBitmapImageRep(cgImage: CIContext().createCGImage(image, from: image.extent)!)
FileHandle.standardOutput.write(bitmap.representation(using: .png, properties: [:])!)
