// Person mask for a video, using Apple's Vision person segmentation (runs on this Mac, nothing downloaded).
//
// Usage: person_mask <input.mp4> [accurate|balanced]
// Writes raw 8-bit grayscale frames (input width x height, white = person) to stdout, one per video frame.
// Pipe it into ffmpeg:  person_mask in.mp4 | ffmpeg -f rawvideo -pix_fmt gray -s WxH -r FPS -i - mask.mp4
// Compiled on first use by render.py into DRAFTS/_work/../.. (cached next to this file as person_mask.bin).

import AVFoundation
import CoreImage
import Foundation
import Vision

let args = CommandLine.arguments
guard args.count >= 2 else {
    FileHandle.standardError.write("usage: person_mask <input.mp4> [accurate|balanced]\n".data(using: .utf8)!)
    exit(2)
}
let url = URL(fileURLWithPath: args[1])
let quality: VNGeneratePersonSegmentationRequest.QualityLevel = (args.count > 2 && args[2] == "balanced") ? .balanced : .accurate

let asset = AVURLAsset(url: url)
guard let track = asset.tracks(withMediaType: .video).first else {
    FileHandle.standardError.write("no video track\n".data(using: .utf8)!)
    exit(1)
}
let size = track.naturalSize.applying(track.preferredTransform)
let W = Int(abs(size.width).rounded()), H = Int(abs(size.height).rounded())

let reader = try! AVAssetReader(asset: asset)
let output = AVAssetReaderTrackOutput(track: track, outputSettings: [kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32BGRA])
output.alwaysCopiesSampleData = false
reader.add(output)
reader.startReading()

let ctx = CIContext(options: [.useSoftwareRenderer: false])
let request = VNGeneratePersonSegmentationRequest()
request.qualityLevel = quality
request.outputPixelFormat = kCVPixelFormatType_OneComponent8

var buf = [UInt8](repeating: 0, count: W * H)
let out = FileHandle.standardOutput
var n = 0
while let sample = output.copyNextSampleBuffer() {
    guard let pb = CMSampleBufferGetImageBuffer(sample) else { continue }
    let handler = VNImageRequestHandler(cvPixelBuffer: pb, options: [:])
    var wrote = false
    if (try? handler.perform([request])) != nil, let mask = request.results?.first?.pixelBuffer {
        let m = CIImage(cvPixelBuffer: mask)
        let sx = CGFloat(W) / m.extent.width, sy = CGFloat(H) / m.extent.height
        let scaled = m.transformed(by: CGAffineTransform(scaleX: sx, y: sy))
        buf.withUnsafeMutableBytes { p in
            ctx.render(scaled, toBitmap: p.baseAddress!, rowBytes: W, bounds: CGRect(x: 0, y: 0, width: W, height: H),
                       format: .L8, colorSpace: nil)
        }
        wrote = true
    }
    if !wrote { for i in 0..<buf.count { buf[i] = 0 } }
    out.write(Data(buf))
    n += 1
}
FileHandle.standardError.write("person_mask: \(n) frames \(W)x\(H)\n".data(using: .utf8)!)
