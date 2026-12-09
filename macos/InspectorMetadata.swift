import AppKit

// NSGridView.removeRow removes the row, but retains its content subviews.
// Detach those views explicitly so repeated selections cannot leave old text
// painted over the current facts. This only updates presentation.
func replaceInspectorFacts(in grid: NSGridView, with facts: [(String, String)]) {
    while grid.numberOfRows > 0 {
        let row = grid.row(at: 0)
        let views = (0..<grid.numberOfColumns).compactMap { row.cell(at: $0).contentView }
        grid.removeRow(at: 0)
        views.forEach { $0.removeFromSuperview() }
    }
    for (key, value) in facts {
        let label = NSTextField(labelWithString: key)
        label.font = .systemFont(ofSize: 12); label.textColor = .secondaryLabelColor
        label.setContentCompressionResistancePriority(.required, for: .horizontal)
        let text = NSTextField(labelWithString: value)
        text.font = .systemFont(ofSize: 12); text.lineBreakMode = .byTruncatingMiddle
        text.toolTip = value
        text.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)
        grid.addRow(with: [label, text])
    }
    if grid.numberOfRows > 0 {
        grid.column(at: 0).xPlacement = .leading
        grid.column(at: 1).xPlacement = .fill
    }
}
