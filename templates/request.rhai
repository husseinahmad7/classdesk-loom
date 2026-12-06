fn before_insert(doc) {
    if !doc.contains("subject") || type_of(doc.subject) != "string" {
        throw "Subject must be text";
    }
    if !doc.contains("purpose") || type_of(doc.purpose) != "string" {
        throw "Purpose must be text";
    }
    let subject = doc.subject;
    let purpose = doc.purpose;
    subject.trim();
    purpose.trim();
    if subject == "" || purpose == "" {
        throw "Subject and purpose must not be blank";
    }
    #{ workflow_state: "Draft", docstatus: 0, owner: loom_session_user() }
}
