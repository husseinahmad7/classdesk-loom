fn before_insert(doc) {
    if doc.contains("creation") || doc.contains("modified") ||
        doc.contains("modified_by") || doc.contains("owner") ||
        doc.contains("docstatus") || doc.contains("workflow_state") {
        throw "Owner, state and timestamps are set by the server";
    }
    if !doc.contains("subject") || type_of(doc.subject) != "string" ||
        !doc.contains("details") || type_of(doc.details) != "string" {
        throw "Subject and details must be text";
    }
    let subject = doc.subject;
    let details = doc.details;
    subject.trim();
    details.trim();
    if subject == "" || details == "" || subject.len > 140 || details.len > 5000 {
        throw "Subject and details are required and limited to 140 and 5000 characters";
    }
    if doc.contains("category") && doc.category != () &&
        (type_of(doc.category) != "string" || !["Access", "Billing", "Other"].contains(doc.category)) {
        throw "Choose a category, or leave it blank";
    }
    #{ workflow_state: "Open", docstatus: 0, owner: loom_session_user() }
}
