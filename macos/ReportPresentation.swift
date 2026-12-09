import Foundation

// A fresh localized presentation of saved evidence. Never rewrite saved
// comparison JSON/HTML or reinterpret the scan's coverage or match status.
func localizedReportHTML(review: Data, archive: URL, resources: URL) throws -> String {
    enum ReportError: Error { case invalid }
    guard let object = try JSONSerialization.jsonObject(with:review) as? [String:Any],
          let rows = object["files"] as? [[String:Any]], let summary = object["summary"] as? [String:Any] else { throw ReportError.invalid }
    var html = try String(contentsOf:resources.appendingPathComponent("runtime/preview/photos/report.html"),encoding:.utf8)
    let data: [String:Any] = ["rows":rows,"summary":summary,"base":archive.appendingPathComponent("exports",isDirectory:true).absoluteString,"language":L10n.language]
    func inert(_ value: Any) throws -> String { String(decoding:try JSONSerialization.data(withJSONObject:value,options:.sortedKeys),as:UTF8.self).replacingOccurrences(of:"<",with:"\\u003c") }
    html = html.replacingOccurrences(of:"TRANSLATIONS_PLACEHOLDER",with:try inert(L10n.catalog))
    return html.replacingOccurrences(of:"DATA_PLACEHOLDER",with:try inert(data))
}
