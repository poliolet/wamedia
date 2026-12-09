import Foundation
@main struct LocalizationTests {
 static func main() throws {
    let root=URL(fileURLWithPath:CommandLine.arguments[1])
    let suite="Wamedia.LocalizationTest."+UUID().uuidString
    let defaults=UserDefaults(suiteName:suite)!
    defer { defaults.removePersistentDomain(forName:suite) }
    let url=root.appendingPathComponent("macos/Localization/catalog.json")
    defaults.set("es",forKey:L10n.preferenceKey)
    L10n.configure(url:url,defaults:defaults,preferred:["ca-ES"])
    precondition(L("Conservar")=="Conservar" && L("Veure")=="Ver")
    precondition(L10n.resolve("system",preferred:["fr-FR","es-MX"])=="es")
    precondition(L10n.resolve("system",preferred:["fr-FR"])=="en")
    precondition(L10n.resolve("ca",preferred:["en-US"])=="ca")
    for language in ["ca","es","en"] {
        L10n.select(language,defaults:defaults)
        L10n.configure(url:url,defaults:defaults,preferred:["fr"])
        precondition(L10n.language==language)
        for (key,entry) in L10n.catalog {
            let template=entry[language]!
            precondition(!template.isEmpty)
            let tokens=try NSRegularExpression(pattern:"\\{([0-9]+)\\}").matches(in:template,range:NSRange(template.startIndex...,in:template))
            let count=tokens.compactMap { Range($0.range(at:1),in:template).flatMap { Int(template[$0]) } }.max().map { $0+1 } ?? 0
            let rendered=L10n.text(key,(0..<count).map { "value\($0)" })
            precondition(!rendered.contains("{0}") && !rendered.contains("{1}"))
        }
    }
    L10n.select("en",defaults:defaults)
    precondition(L10n.storedLabel("Per conservar")=="To keep" && L10n.storedLabel("Para conservar")=="To keep")
    precondition(L("{0} còpies",1)=="1 copy" && L("{0} còpies",2)=="2 copies")
    precondition(L("{0} · {1} · Doble clic per veure’l.","{1}","example")=="{1} · example · Double-click to open.")
    precondition(localizedBytes(1500)=="1.5 KB")
    L10n.select("es",defaults:defaults);precondition(localizedBytes(1500)=="1,5 KB")
    L10n.catalog["fallback"]=["en":"English fallback"]
    precondition(L("fallback")=="English fallback")
    let before=defaults.dictionaryRepresentation();L10n.select("../../x",defaults:defaults)
    precondition(NSDictionary(dictionary:before).isEqual(to:defaults.dictionaryRepresentation()))
    print("Localization: persistence, regional/system fallback, all templates, plurals, safe interpolation and formats passed.")
 }
}
