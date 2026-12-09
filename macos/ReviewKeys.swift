import Foundation

// Keystrokes are scoped to this window. Text fields, sheets and held keys win.
func reviewKey(_ key: String, command: Bool, repeated: Bool, typing: Bool, sheet: Bool) -> String? {
    guard !repeated, !typing, !sheet else { return nil }
    if command { return key == "z" ? "undo" : nil }
    return ["c":"keep", "n":"reject", "d":"doubt", "\u{1b}":"close", "\u{f702}":"previous", "\u{f703}":"next"][key]
}
