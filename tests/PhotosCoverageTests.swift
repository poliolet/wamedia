import Foundation
@main struct PhotosCoverageTests {
    static func main() {
        var coverage = ComparisonCoverage(sizes:[3,8])
        func covered(_ c: ComparisonCoverage, _ size: Int64, _ complete: Bool = true, _ authorized: Bool = true, _ changed: Bool = false) -> Bool {
            c.covers(size,completed:complete,authorized:authorized,changed:changed)
        }
        precondition(covered(coverage,3) && covered(coverage,8))
        precondition(!covered(coverage,12) && !covered(coverage,3,false) && !covered(coverage,3,true,false) && !covered(coverage,3,true,true,true))
        for status in ["hashed","larger_than_archive_maximum","excluded_by_known_size"] { coverage.observe(status,knownSize:nil) }
        precondition(covered(coverage,3))
        coverage.observe("not_available_locally",knownSize:8)
        precondition(covered(coverage,3) && !covered(coverage,8))
        coverage.observe("resource_timeout",knownSize:nil)
        precondition(!covered(coverage,3) && !covered(coverage,8))
        var cancelled = ComparisonCoverage(sizes:[3]); cancelled.observe("cancelled",knownSize:3)
        precondition(!covered(cancelled,3))
        precondition(resourceCoverageIssue([]) == "assets_without_resources")
        precondition(resourceCoverageIssue([3,7,19]) == "assets_without_supported_visual_resources")
        precondition(resourceCoverageIssue([1,999]) == nil)
        precondition(shouldCompareResource(999) && !isKnownResourceType(999))
        precondition(!shouldCompareResource(3) && !shouldCompareResource(7) && !shouldCompareResource(19))
        var unfamiliar = ComparisonCoverage(sizes:[3,8])
        unfamiliar.observe("resource_read_error",knownSize:8)
        precondition(covered(unfamiliar,3) && !covered(unfamiliar,8))
        unfamiliar.observe("resource_timeout",knownSize:nil)
        precondition(!covered(unfamiliar,3))
        var readUnknown = ComparisonCoverage(sizes:[3])
        readUnknown.observe("hashed",knownSize:nil)
        precondition(covered(readUnknown,3))
        precondition(resourceCoverageIssue([1,2,7]) == nil)
        print("coverage checks passed")
    }
}
