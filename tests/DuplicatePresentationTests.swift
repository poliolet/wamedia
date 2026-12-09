import AppKit

// No NSApplication or windows: leaves an active personal review untouched.
@main struct DuplicatePresentationTests {
    static func main() {
        // Confirming keeps the group in the list, but advances only on reply.
        var cursor=DuplicateReviewCursor();cursor.replace(["a","b","c"])
        cursor.beginSaving();precondition(cursor.current=="a")
        cursor.replace(["a","b","c"],focus:"a");precondition(cursor.current=="b")
        // Dismissing removes the current row; do not jump over its successor.
        cursor.beginSaving();cursor.replace(["a","c"],focus:"b");precondition(cursor.current=="c")
        cursor.beginSaving();cursor.replace(["a","c"]);precondition(cursor.finished && cursor.current==nil)
        cursor.move(-1);precondition(cursor.current=="c")
        // Failure cancels pending movement, including a later refresh.
        cursor.replace(["a","c"],focus:"a");cursor.beginSaving();cursor.failed()
        cursor.replace(["a","c"]);precondition(cursor.current=="a")
        // Merging two groups skips the removed target but not unrelated rows,
        // even when the new group's sorted ID is before the current position.
        cursor.replace(["a","b","c","d"],focus:"b")
        cursor.beginSaving(removing:["c"]);cursor.replace(["0-merged","a","d"])
        precondition(cursor.current=="d")
        cursor.replace(["a","b"],focus:"a");cursor.beginSaving(removing:["b"])
        cursor.replace(["merged"]);precondition(cursor.finished)
        cursor.move(-1);precondition(cursor.current=="merged")
        cursor.beginSaving();cursor.replace([]);precondition(cursor.current==nil && cursor.index==0)
        cursor.replace(["new"]);precondition(cursor.current=="new")
        let group:[String:Any]=["id":"invented-group","representative":"large","count":2,"conflict":false]
        let rows:[[String:Any]]=[["asset":"small","duplicate":group],["asset":"large","duplicate":group],["asset":"unrelated"]]
        precondition(rows.filter(isDuplicateRepresentative).count==2)
        precondition(duplicateRepresentative(rows[0],in:rows)?["asset"] as? String=="large")
        precondition(duplicateRepresentative(nil,in:rows)==nil)
        precondition(duplicateRepresentative(rows[0],in:[rows[0]])==nil) // Never silently fall back to a worse/missing representative.
        // A lower-resolution choice is a draft until acknowledged by backend.
        var choice=DuplicateVariantChoice()
        let variants:[[String:Any]]=[["asset":"small","width":400,"height":300],["asset":"large","width":1600,"height":1200]]
        choice.load(variants,representative:"large")
        precondition(choice.select(0) && choice.representative=="small")
        precondition((choice.decorated[0]["duplicate_caption"] as? String)?.hasPrefix("★ ")==true)
        precondition((choice.decorated[1]["duplicate_caption"] as? String)?.hasPrefix("★ ")==false)
        precondition(!choice.select(nil) && !choice.select(9) && !choice.select(0))
        choice.load(variants,representative:"large") // navigation discards unconfirmed draft
        precondition(choice.representative=="large")
        choice.load(variants,representative:"small") // acknowledged/reloaded choice wins over resolution
        precondition(choice.representative=="small")
        choice.load(variants,representative:"missing");precondition(choice.representative==nil)
        let card=MediaCard(),cache=NSCache<NSString,NSImage>()
        card.configure(rows[1],url:nil,cache:cache,loaded:{})
        precondition(card.duplicateBadge.stringValue=="2 còpies" && !card.duplicateBadge.isHidden)
        card.configure(["duplicate_caption":"★ 1600 × 1200"],url:nil,cache:cache,loaded:{})
        precondition(card.duplicateBadge.stringValue=="★ 1600 × 1200")
        card.configure(rows[2],url:nil,cache:cache,loaded:{})
        precondition(card.duplicateBadge.isHidden) // Reused cards must not retain an old group badge.
        print("Duplicate representative, old queue lookup and reused badges passed; no windows or personal files.")
    }
}
