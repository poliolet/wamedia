import AppKit

// Off-screen AppKit regression: no NSApplication, window, Photos, or archive.
@main struct InspectorMetadataTests {
    static func main() {
        let grid = NSGridView(numberOfColumns: 2, rows: 0)
        for index in 0..<1000 {
            var facts = [("Tipus", index.isMultiple(of: 2) ? "Foto JPG" : "Vídeo MP4"),
                         ("Mida", "\(index) KB"), ("A l’arxiu", "Verificada")]
            if index.isMultiple(of: 3) {
                facts.append(("A Fotos com a", String(repeating: "invented-long-name-", count: 20)))
            }
            let oldViews = grid.subviews.filter { $0 is NSTextField }
            replaceInspectorFacts(in: grid, with: facts)
            precondition(oldViews.allSatisfy { $0.superview == nil }, "Previous facts must detach")
            precondition(grid.numberOfRows == facts.count)
            let visibleTexts = grid.subviews.compactMap { $0 as? NSTextField }
            precondition(visibleTexts.count == facts.count * 2, "No stale overlaid texts")
            for (row, pair) in facts.enumerated() {
                precondition((grid.cell(atColumnIndex: 0, rowIndex: row).contentView as? NSTextField)?.stringValue == pair.0)
                let value = grid.cell(atColumnIndex: 1, rowIndex: row).contentView as! NSTextField
                precondition(value.stringValue == pair.1 && value.toolTip == pair.1)
            }
            if index.isMultiple(of: 7) {
                replaceInspectorFacts(in: grid, with: [])
                precondition(grid.numberOfRows == 0 && !grid.subviews.contains { $0 is NSTextField })
            }
        }
        print("Inspector metadata regression passed: repeated selections, optional rows, long names and empty selection; no windows or personal data.")
    }
}
