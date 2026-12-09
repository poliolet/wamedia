import Foundation

func isDuplicateRepresentative(_ row:[String:Any]) -> Bool {
    guard let group=row["duplicate"] as? [String:Any], let representative=group["representative"] as? String else { return true }
    return row["asset"] as? String == representative
}

func duplicateRepresentative(_ row:[String:Any]?,in rows:[[String:Any]]) -> [String:Any]? {
    guard let rep=(row?["duplicate"] as? [String:Any])?["representative"] as? String else { return row }
    return rows.first { $0["asset"] as? String==rep }
}


// Snapshot the successor IDs before saving. Apply it only to an acknowledged
// response: removing the current/merged group must not skip the next item.
struct DuplicateReviewCursor {
    var ids:[String]=[]
    var index=0
    private var successors:[String]?
    var current:String? { index<ids.count ? ids[index]:nil }
    var finished:Bool { !ids.isEmpty && index==ids.count }
    mutating func beginSaving(removing:Set<String>=[]) {
        successors=Array(ids.dropFirst(index+1)).filter { !removing.contains($0) }
    }
    mutating func failed() { successors=nil }
    mutating func replace(_ values:[String],focus:String?=nil) {
        let old=focus ?? current
        if let next=successors {
            index=next.compactMap { values.firstIndex(of:$0) }.first ?? values.count
        } else if let old=old,let found=values.firstIndex(of:old) { index=found }
        else { index=min(index,max(0,values.count-1)) }
        ids=values;successors=nil
    }
    mutating func move(_ step:Int) { index=max(0,min(max(0,ids.count-1),index+step)) }
}


// A thumbnail click stages a representative. Only group confirmation persists
// it; loading/navigating resets the draft to the stored representative.
struct DuplicateVariantChoice {
    private(set) var rows:[[String:Any]]=[]
    private(set) var representative:String?
    mutating func load(_ rows:[[String:Any]],representative:String?) {
        self.rows=rows
        self.representative=rows.contains { $0["asset"] as? String==representative } ? representative:nil
    }
    mutating func select(_ index:Int?) -> Bool {
        guard let index=index,rows.indices.contains(index),let asset=rows[index]["asset"] as? String,
              asset != representative else { return false }
        representative=asset;return true
    }
    var decorated:[[String:Any]] {
        rows.enumerated().map { index,item in
            var row=item
            let chosen=item["asset"] as? String==representative
            row["display_name"]=L("{0}Variant {1} · {2} × {3}{4}", item["duplicate_origin"] as? String ?? "", index+1, item["width"] ?? 0, item["height"] ?? 0, chosen ? L(" · Versió triada"):"")
            row["duplicate_caption"]="\(chosen ? "★ ":"")\(item["duplicate_origin"] as? String ?? "")\(item["width"] ?? 0) × \(item["height"] ?? 0)"
            return row
        }
    }
}
