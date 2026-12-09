import AppKit
import Quartz

// Minimal layout dependency; the actual production controller and QLPreviewView
// are linked below. No visible window, personal media or Photos access.
func pin(_ child:NSView,in parent:NSView,insets:NSEdgeInsets) {
    child.translatesAutoresizingMaskIntoConstraints=false;parent.addSubview(child)
    NSLayoutConstraint.activate([child.leadingAnchor.constraint(equalTo:parent.leadingAnchor,constant:insets.left),child.trailingAnchor.constraint(equalTo:parent.trailingAnchor,constant:-insets.right),child.topAnchor.constraint(equalTo:parent.topAnchor,constant:insets.top),child.bottomAnchor.constraint(equalTo:parent.bottomAnchor,constant:-insets.bottom)])
}
// Hidden windows do not create the field editor used by a visible label.
// Keep the NSTextField itself as responder to exercise the production predicate.
final class FocusedTestField:NSTextField {
    override var acceptsFirstResponder:Bool { true }
    override func becomeFirstResponder()->Bool { true }
}
@main struct FastReviewLifecycleTests {
    static func main() throws {
        var limit=rlimit(rlim_cur:0,rlim_max:0);setrlimit(RLIMIT_CORE,&limit)
        _ = NSApplication.shared
        let (archive,rows)=try galleryFixture()
        defer { try? FileManager.default.removeItem(at:archive) }
        weak var weakController:FastReviewController?
        autoreleasepool {
            var controller:FastReviewController?=FastReviewController()
            weakController=controller
            // Route real NSEvents locally to an offscreen window with a fake
            // callback. No review store or personal retention choice is used.
            let window=controller!.window
            func key(_ value:String,_ flags:NSEvent.ModifierFlags=[],repeated:Bool=false)->NSEvent {
                NSEvent.keyEvent(with:.keyDown,location:.zero,modifierFlags:flags,timestamp:0,windowNumber:window.windowNumber,context:nil,characters:value,charactersIgnoringModifiers:value,isARepeat:repeated,keyCode:0)!
            }
            var actions:[String]=[];window.action={ actions.append($0) }
            let label=FocusedTestField(labelWithString:"Informational label")
            window.contentView!.addSubview(label)
            precondition(window.makeFirstResponder(label))
            // Reproduces the user's focus on an informational label.
            precondition(window.firstResponder is NSTextField || window.firstResponder is NSTextView)
            window.sendEvent(key("c"));window.sendEvent(key("n"));window.sendEvent(key("D"))
            precondition(actions==["keep","reject","doubt"])
            precondition(window.reviewAction(for:key("c",.command))==nil)
            precondition(window.reviewAction(for:key("n",.option))==nil)
            precondition(window.reviewAction(for:key("c",.control))==nil)
            precondition(window.reviewAction(for:key("n",repeated:true))==nil)
            let editor=NSTextView(frame:NSRect(x:0,y:0,width:100,height:30))
            window.contentView!.addSubview(editor);editor.isEditable=true
            precondition(window.makeFirstResponder(editor))
            precondition(window.reviewAction(for:key("c"))==nil && window.reviewAction(for:key("n"))==nil)
            editor.isEditable=false
            precondition(window.reviewAction(for:key("c"))=="keep")
            let field=FocusedTestField(frame:NSRect(x:0,y:0,width:100,height:30));field.isEditable=true
            window.contentView!.addSubview(field)
            precondition(window.makeFirstResponder(field))
            precondition(window.reviewAction(for:key("c"))==nil)
            window.makeFirstResponder(nil);label.removeFromSuperview();editor.removeFromSuperview();field.removeFromSuperview()
            precondition(actions==["keep","reject","doubt"])
            var closed=0;controller!.onClose={ closed += 1 }
            if CommandLine.arguments.contains("--legacy-auto-close") { controller!.preview.shouldCloseWithWindow=true }
            for n in 0..<4 {
                let row=rows[n%rows.count]
                controller!.show(row,archive:archive,cursor:n,total:rows.count,source:"Invented",presentWindow:false)
                precondition(!controller!.window.isVisible && controller!.preview.previewItem != nil)
                // A never-shown NSWindow does not deliver windowWillClose. Simulate
                // that notification and Quick Look's documented automatic close.
                controller!.windowWillClose(Notification(name:NSWindow.willCloseNotification,object:controller!.window))
                if controller!.preview.shouldCloseWithWindow { controller!.preview.close() }
                RunLoop.current.run(until:Date(timeIntervalSinceNow:0.02))
                precondition(controller!.preview.previewItem == nil && !controller!.window.isVisible)
            }
            precondition(closed==4)
            // Missing/end-of-queue then resume with the same renderer.
            controller!.show(nil,archive:archive,cursor:rows.count,total:rows.count,source:"Invented",presentWindow:false)
            controller!.show(rows[0],archive:archive,cursor:0,total:rows.count,source:"Invented",presentWindow:false)
            precondition(controller!.preview.previewItem != nil)
            controller!.windowWillClose(Notification(name:NSWindow.willCloseNotification,object:controller!.window));controller=nil
        }
        precondition(weakController==nil)
        print("Fast review: label and editor keyboard routing, four close/reopen cycles, empty queue, resume and teardown passed; no visible windows.")
    }
}
