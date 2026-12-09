import Foundation

// A Photos comparison updates evidence, never personal review decisions.
// Report rows use content-addressed relative paths; older reports omit sha256.
// Retain store fields only for the same archive/path/size and any explicit hash.
func comparisonReviewRows(_ files:[[String:Any]], previous:[[String:Any]], sameArchive:Bool)->[[String:Any]] {
    var prior:[String:[String:Any]]=[:]
    if sameArchive { for row in previous { if let path=row["relative"] as? String { prior[path]=row } } }
    let evidence=["relative","sha256","size","kind","status","photos"]
    let personal=["sha256","asset","decision","keep","individual_decision","duplicate","photos_receipt_state","photos_verified_at","folder_proof","ai"]
    return files.enumerated().map { index,file in
        var row:[String:Any]=[:]
        for key in evidence { row[key]=file[key] }
        row["keep"]=false
        if let path=file["relative"] as? String, let old=prior[path],
           (file["sha256"] == nil || file["sha256"] as? String == old["sha256"] as? String),
           let size=file["size"] as? NSNumber, old["size"] as? NSNumber == size {
            for key in personal { row[key]=old[key] }
        }
        let video=["mp4","mov"].contains(file["kind"] as? String ?? "")
        row["display_name"]="\(video ? L("Vídeo") : L("Foto")) \(index+1)"
        return row
    }
}
