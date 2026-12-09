import Foundation
@main struct AISuggestionTests {
    static func main() {
        for decision in ["keep","doubt","pending","reject"] {
            let row:[String:Any] = ["decision":decision,"ai":["state":"complete","prediction":["meme":"yes"]]]
            precondition(isAISuggestion(row))
            precondition(mayHideAISuggestion(row) == (decision == "pending" || decision == "reject"))
        }
        for ai:[String:Any] in [["state":"error"],["state":"unsupported"],["state":"complete","prediction":["meme":"unsure"]],["state":"complete","rejected":true,"prediction":["meme":"yes"]]] {
            precondition(!isAISuggestion(["ai":ai])); precondition(!mayHideAISuggestion(["ai":ai]))
        }
        print("AI filtering passed: keeps, doubts, errors, uncertainty and human corrections remain visible.")
    }
}
