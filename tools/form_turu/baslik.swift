// Derleme    : swiftc -O -swift-version 5 tools/form_turu/baslik.swift -o /tmp/baslik
// Çalıştırma : /tmp/baslik data/sayfa_basliklari.csv 0 ~/TRSM:MUGLA ~/TRSM-devamı   (~17 dk)
import Foundation
import PDFKit
import Vision
import AppKit
import CoreImage

// Her sayfanın üst şeridinden form kodunu (RH.FR.xxx / F-TRSM-xx) bulur.
// Ekrana yalnızca toplu sayılar yazar. Sayfa sayfa sonuç CSV'ye yazılır (yerel, açılmaz).
let args = CommandLine.arguments
let outCSV = args[1]
let limit = Int(args[2]) ?? 0
let roots = Array(args.dropFirst(3))

var pdfs: [URL] = []
for root in roots {
    if let en = FileManager.default.enumerator(at: URL(fileURLWithPath: root), includingPropertiesForKeys: nil) {
        for case let u as URL in en where u.pathExtension.lowercased() == "pdf" { pdfs.append(u) }
    }
}
pdfs.sort { $0.path < $1.path }
if limit > 0 { pdfs = Array(pdfs.prefix(limit)) }

let ciCtx = CIContext()
let codeRegex = try! NSRegularExpression(pattern: #"R\s?H\s?[.\-,]?\s?F\s?R\s?[.\-,]?\s?([0-9OoIl]{3})"#)
let trsmRegex = try! NSRegularExpression(pattern: #"F\s?[-–]\s?TRSM\s?[-–]\s?([0-9OoIl]{2})"#)

func fixDigits(_ s: String) -> String {
    String(s.map { c -> Character in
        switch c { case "O", "o": return "0"; case "I", "l": return "1"; default: return c }
    })
}

func findCode(_ text: String) -> String? {
    let up = text.uppercased()
    let ns = up as NSString
    let full = NSRange(location: 0, length: ns.length)
    if let m = codeRegex.firstMatch(in: up, range: full) {
        return "RH.FR." + fixDigits(ns.substring(with: m.range(at: 1)))
    }
    if let m = trsmRegex.firstMatch(in: up, range: full) {
        return "F-TRSM-" + fixDigits(ns.substring(with: m.range(at: 1)))
    }
    return nil
}

func ocrText(_ cg: CGImage) -> String {
    let req = VNRecognizeTextRequest()
    req.recognitionLevel = .accurate
    req.recognitionLanguages = ["tr-TR", "en-US"]
    req.usesLanguageCorrection = false
    let h = VNImageRequestHandler(cgImage: cg, options: [:])
    try? h.perform([req])
    return (req.results ?? []).compactMap { $0.topCandidates(1).first?.string }.joined(separator: " ")
}

func renderPage(_ page: PDFPage, longSide: CGFloat) -> CGImage? {
    let b = page.bounds(for: .cropBox)
    guard b.width > 0, b.height > 0 else { return nil }
    let s = longSide / max(b.width, b.height)
    let img = page.thumbnail(of: CGSize(width: b.width * s, height: b.height * s), for: .cropBox)
    return img.cgImage(forProposedRect: nil, context: nil, hints: nil)
}

func topStrip(_ cg: CGImage, orientation: CGImagePropertyOrientation) -> CGImage? {
    let ci = CIImage(cgImage: cg).oriented(orientation)
    let e = ci.extent
    let strip = CGRect(x: e.minX, y: e.minY + e.height * 0.78, width: e.width, height: e.height * 0.22)
    return ciCtx.createCGImage(ci.cropped(to: strip), from: strip)
}

// (kod, yön) — yön: 0 düz, 1 sağa, 2 sola, 3 ters; kod nil ise sınıflanamadı
func classify(_ page: PDFPage) -> (String?, Int) {
    guard let cg = renderPage(page, longSide: 2000) else { return (nil, -1) }
    let tries: [(CGImagePropertyOrientation, Int)] = [(.up, 0), (.right, 1), (.left, 2), (.down, 3)]
    for (o, id) in tries {
        if let strip = topStrip(cg, orientation: o), let code = findCode(ocrText(strip)) { return (code, id) }
    }
    return (nil, -1)
}

let lock = NSLock()
var rows: [(String, String, Int)] = []   // kod, yol, sayfa
var yonSayac = [Int: Int]()
var toplamSayfa = 0
var bitenPdf = 0
let t0 = Date()

DispatchQueue.concurrentPerform(iterations: pdfs.count) { i in
    autoreleasepool {
        guard let d = PDFDocument(url: pdfs[i]) else { return }
        var local: [(String, String, Int)] = []
        var yon = [Int: Int]()
        for p in 0..<d.pageCount {
            autoreleasepool {
                guard let page = d.page(at: p) else { return }
                let (code, o) = classify(page)
                local.append((code ?? "SINIFLANAMADI", pdfs[i].path, p + 1))
                yon[o, default: 0] += 1
            }
        }
        lock.lock()
        rows += local
        for (k, v) in yon { yonSayac[k, default: 0] += v }
        toplamSayfa += d.pageCount
        bitenPdf += 1
        lock.unlock()
    }
}

var csv = "kod,yol,sayfa\n"
for r in rows { csv += "\(r.0),\"\(r.1)\",\(r.2)\n" }
try? csv.write(toFile: outCSV, atomically: true, encoding: .utf8)

let sure = Date().timeIntervalSince(t0)
var dag = [String: Int]()
for r in rows { dag[r.0, default: 0] += 1 }
print("İşlenen PDF:", bitenPdf, "| sayfa:", toplamSayfa, "| süre: \(Int(sure)) sn | sayfa başına: \(String(format: "%.2f", sure / Double(max(toplamSayfa, 1)))) sn")
print("Form türü dağılımı (sayfa):")
for (k, v) in dag.sorted(by: { $0.value > $1.value }) { print("  \(k): \(v)") }
print("Yön (0 düz, 1 sağa, 2 sola, 3 ters, -1 bulunamadı):", yonSayac.sorted { $0.key < $1.key }.map { "\($0.key): \($0.value)" })
