import Foundation
import EventKit
import AppKit

let store = EKEventStore()
func report(_ status:String, _ rows:[[String:Any]] = [], count:Int = 0) {
    if let data = try? JSONSerialization.data(withJSONObject:["status":status,"items":rows,"calendars":count]) {
        FileHandle.standardOutput.write(data)
    }
}
func readCalendar() {
    guard EKEventStore.authorizationStatus(for:.event) == .fullAccess else {report("permission");return}
    let calendars = store.calendars(for:.event).filter {
        !$0.isSubscribed && ($0.type == .local || $0.type == .calDAV || $0.type == .exchange)
    }
    if calendars.isEmpty {report("empty");return}
    let now=Date()
    let query=store.predicateForEvents(withStart:now.addingTimeInterval(-86400),end:now.addingTimeInterval(7*86400),calendars:calendars)
    var rows:[[String:Any]]=[]
    for event in store.events(matching:query) {
        if event.status == .canceled || event.isAllDay || event.availability == .free {continue}
        if event.attendees?.contains(where:{$0.isCurrentUser && $0.participantStatus == .declined}) == true {continue}
        guard let start=event.startDate, let end=event.endDate else {continue}
        rows.append(["title":event.title ?? "", "uid":event.calendarItemExternalIdentifier ?? "",
                     "start":start.timeIntervalSince1970,"end":end.timeIntervalSince1970])
    }
    report("ok",rows,count:calendars.count)
}
if CommandLine.arguments.contains("--request") && EKEventStore.authorizationStatus(for:.event) == .notDetermined {
    let app=NSApplication.shared
    store.requestFullAccessToEvents { _,_ in
        DispatchQueue.main.async { report(EKEventStore.authorizationStatus(for:.event) == .fullAccess ? "authorized":"permission"); exit(0) }
    }
    app.run()
} else if CommandLine.arguments.contains("--read") {readCalendar()}
else {report(EKEventStore.authorizationStatus(for:.event) == .fullAccess ? "authorized":"permission")}
