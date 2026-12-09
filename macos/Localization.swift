import Foundation

// Presentation only. Never translate protocol values, content IDs, paths,
// decisions, receipts or persisted comparison evidence.
enum L10n {
    static let preferenceKey = "WamediaLanguage"
    static let supported = ["ca", "es", "en"]
    static var language = "en"
    static var preference = "system"
    static var locale: Locale { Locale(identifier: ["ca":"ca_ES", "es":"es_ES", "en":"en_US"][language] ?? "en_US") }
    static var preferences: UserDefaults = .standard
    static var catalog: [String:[String:String]] = [:]
    static func resolve(_ preference: String, preferred: [String]) -> String {
        if supported.contains(preference) { return preference }
        for value in preferred {
            let base = value.lowercased().split(whereSeparator: { $0 == "-" || $0 == "_" }).first.map(String.init) ?? ""
            if supported.contains(base) { return base }
        }
        return "en"
    }
    static func configure(url: URL? = Bundle.main.url(forResource:"catalog", withExtension:"json", subdirectory:"Localization"), defaults: UserDefaults = L10n.preferences, preferred: [String] = Locale.preferredLanguages) {
        if let url = url, let data = try? Data(contentsOf:url), let entries = try? JSONDecoder().decode([String:[String:String]].self, from:data) { catalog = entries }
        let saved = defaults.string(forKey:preferenceKey) ?? "system"
        preference = supported.contains(saved) ? saved : "system"
        language = resolve(preference, preferred:preferred)
        // A command-line override is restricted to the invented UI smoke test.
        if CommandLine.arguments.contains("--ui-smoke"), let i = CommandLine.arguments.firstIndex(of:"--test-language"), CommandLine.arguments.count > i+1, supported.contains(CommandLine.arguments[i+1]) { language = CommandLine.arguments[i+1] }
    }
    static func select(_ value: String, defaults: UserDefaults = L10n.preferences) {
        guard supported.contains(value) || value == "system" else { return }
        defaults.set(value, forKey:preferenceKey)
        preference = value; language = resolve(value, preferred:Locale.preferredLanguages)
    }
    static func storedLabel(_ value: String) -> String {
        // Historical session captions are display text, never identifiers.
        // Translate a known caption without rewriting the saved queue.
        if catalog[value] != nil { return text(value) }
        if let key = catalog.first(where: { $0.value.values.contains(value) })?.key { return text(key) }
        return value
    }
    static func number(_ number: NSNumber) -> String {
        let formatter = NumberFormatter(); formatter.locale = locale; formatter.numberStyle = .decimal
        return formatter.string(from:number) ?? number.stringValue
    }
    static func text(_ key: String, _ arguments: [Any] = []) -> String {
        let entries = catalog[key] ?? [:]
        let singular = arguments.first.flatMap { $0 as? NSNumber }?.doubleValue == 1
        let pattern = (singular ? entries[language+".one"] : nil) ?? entries[language] ?? entries["en"] ?? key
        // Single pass: inserted filenames/arguments are never reinterpreted as tokens.
        let expression = try! NSRegularExpression(pattern:"\\{([0-9]+)\\}")
        let matches = expression.matches(in:pattern, range:NSRange(pattern.startIndex...,in:pattern))
        var result = pattern
        for match in matches.reversed() {
            guard let tokenRange = Range(match.range(at:1),in:pattern), let i = Int(pattern[tokenRange]), i < arguments.count,
                  let range = Range(match.range,in:result) else { continue }
            let value = arguments[i]
            let rendered = (value as? NSNumber).map(number) ?? String(describing:value)
            result.replaceSubrange(range,with:rendered)
        }
        return result
    }
}
func L(_ key: String, _ arguments: Any...) -> String { L10n.text(key,arguments) }

// Decimal file sizes with the selected language's number formatting.
func localizedBytes(_ bytes: Int64) -> String {
    let units = ["B","KB","MB","GB","TB","PB","EB"]
    var amount = Double(bytes), index = 0
    while abs(amount) >= 1000 && index < units.count-1 { amount /= 1000; index += 1 }
    let format = NumberFormatter(); format.locale = L10n.locale; format.numberStyle = .decimal
    format.maximumFractionDigits = index == 0 ? 0 : 1
    return (format.string(from:NSNumber(value:amount)) ?? String(amount)) + " " + units[index]
}
