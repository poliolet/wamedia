import Foundation
@main struct ComparisonReviewTests {
 static func main() {
  let old:[[String:Any]]=[
   ["relative":"a","sha256":"aaa","size":12,"kind":"jpg","asset":"aaa:12","decision":"keep","keep":true,"photos_receipt_state":"verified_import","duplicate":["representative":"aaa:12"],"ai":["state":"complete"]],
   ["relative":"b","sha256":"bbb","size":24,"kind":"jpg","asset":"bbb:24","decision":"reject","keep":false]]
  let fresh:[[String:Any]]=[
   ["relative":"a","sha256":"aaa","size":12,"kind":"jpg","status":"exact","photos":["invented-id"],"decision":"reject"],
   ["relative":"b","sha256":"bbb","size":24,"kind":"jpg","status":"not_confirmed"],
   ["relative":"c","sha256":"ccc","size":36,"kind":"mp4","status":"exact","keep":true,"photos_receipt_state":"verified_import"]]
  let rows=comparisonReviewRows(fresh,previous:old,sameArchive:true)
  precondition(rows[0]["decision"] as? String == "keep" && rows[0]["keep"] as? Bool == true)
  precondition(rows[0]["photos_receipt_state"] as? String == "verified_import")
  precondition(rows[0]["duplicate"] != nil && rows[0]["ai"] != nil)
  precondition(rows[0]["status"] as? String == "exact")
  precondition(rows[1]["decision"] as? String == "reject")
  precondition(rows[2]["keep"] as? Bool == false && rows[2]["photos_receipt_state"] == nil)
  let other=comparisonReviewRows(fresh,previous:old,sameArchive:false)
  precondition(other[0]["decision"] == nil && other[0]["photos_receipt_state"] == nil)
  var changed=fresh;changed[0]["size"]=99
  precondition(comparisonReviewRows(changed,previous:old,sameArchive:true)[0]["decision"] == nil)
  changed=fresh;changed[0]["sha256"]="different"
  precondition(comparisonReviewRows(changed,previous:old,sameArchive:true)[0]["decision"] == nil)
  var savedReport=fresh
  for i in savedReport.indices { savedReport[i].removeValue(forKey:"sha256") }
  let repeated=comparisonReviewRows(savedReport,previous:rows,sameArchive:true)
  precondition(repeated[0]["photos_receipt_state"] as? String == "verified_import")
  precondition(repeated[0]["sha256"] as? String == "aaa")
  precondition(repeated[1]["decision"] as? String == "reject")
  print("Comparison refresh preserves decisions, receipts and groups; fresh evidence and archive boundaries passed.")
 }
}
