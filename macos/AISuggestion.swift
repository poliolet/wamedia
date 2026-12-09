import Foundation

func isAISuggestion(_ row:[String:Any]) -> Bool {
    guard let ai = row["ai"] as? [String:Any], ai["state"] as? String == "complete", ai["rejected"] as? Bool != true,
          let prediction = ai["prediction"] as? [String:Any] else { return false }
    return prediction["meme"] as? String == "yes"
}
func mayHideAISuggestion(_ row:[String:Any]) -> Bool {
    let decision = row["decision"] as? String ?? "pending"
    return isAISuggestion(row) && decision != "keep" && decision != "doubt"
}
