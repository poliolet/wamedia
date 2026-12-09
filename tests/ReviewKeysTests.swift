import Foundation
@main struct ReviewKeysTests {
    static func main() {
        for key in ["c","n","d","z","\u{f702}","\u{f703}"] {
            precondition(reviewKey(key,command:false,repeated:true,typing:false,sheet:false) == nil)
            precondition(reviewKey(key,command:false,repeated:false,typing:true,sheet:false) == nil)
            precondition(reviewKey(key,command:false,repeated:false,typing:false,sheet:true) == nil)
        }
        precondition(reviewKey("c",command:false,repeated:false,typing:false,sheet:false) == "keep")
        precondition(reviewKey("n",command:false,repeated:false,typing:false,sheet:false) == "reject")
        precondition(reviewKey("d",command:false,repeated:false,typing:false,sheet:false) == "doubt")
        precondition(reviewKey("z",command:true,repeated:false,typing:false,sheet:false) == "undo")
        precondition(reviewKey("c",command:true,repeated:false,typing:false,sheet:false) == nil)
        precondition(reviewKey(" ",command:false,repeated:false,typing:false,sheet:false) == nil)
        print("Review keyboard routing passed without opening windows.")
    }
}
