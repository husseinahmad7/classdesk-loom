use crate::Result;
use serde_json::{Value, json};
use std::{fs, path::Path};

const SLUG: &str = "classdesk_helpdesk";
const REQUESTER: &str = "ClassDesk Help Desk Requester";
const AGENT: &str = "ClassDesk Help Desk Agent";
const TICKET: &str = "ClassDesk Help Desk Ticket";
const MODULE: &str = "ClassDesk Help Desk";

pub fn scaffold(version: &str, project: &Path) -> Result<()> {
    let category = match version {
        "v1" => false,
        "v2" => true,
        _ => return Err("helpdesk version must be v1 or v2".into()),
    };

    let mut fields = vec![
        json!({"fieldname":"subject","label":"Subject","fieldtype":"Data","reqd":true,"in_list_view":true}),
        json!({"fieldname":"details","label":"Details","fieldtype":"Text","reqd":true}),
        json!({"fieldname":"workflow_state","label":"State","fieldtype":"Data","read_only":true,"in_list_view":true}),
    ];
    if category {
        // Nullable, no seed/backfill: an existing ticket can keep no category.
        fields.push(json!({"fieldname":"category","label":"Category","fieldtype":"Data","in_list_view":true}));
    }
    let ticket = json!({
        "name": TICKET, "module": MODULE, "naming_rule": "autoincrement",
        "title_field": "subject", "search_fields": ["subject"], "is_submittable": true,
        "fields": fields,
        "permissions": [
            {"role":REQUESTER,"create":true},
            {"role":AGENT,"read":true,"submit":true,"cancel":true}
        ],
        "workflow": {
            "name":"ClassDesk Help Desk Lifecycle","document_type":TICKET,"is_active":true,
            "states":[{"state":"Open","doc_status":0},{"state":"Resolved","doc_status":1},{"state":"Archived","doc_status":2}],
            "transitions":[
                {"state":"Open","action":"Submit","next_state":"Resolved","allowed":AGENT},
                {"state":"Resolved","action":"Cancel","next_state":"Archived","allowed":AGENT}
            ]
        }
    });
    let roles = json!([
        {"id":REQUESTER,"role_name":REQUESTER,"module":MODULE,"description":"Creates tickets and sees only their own via the app method"},
        {"id":AGENT,"role_name":AGENT,"module":MODULE,"description":"Reads the support queue and transitions tickets"}
    ]);
    let config = json!({
        "profile":"helpdesk", "version":version, "title":MODULE, "request":TICKET,
        "requester":REQUESTER, "agent":AGENT, "category":category, "handoffProvider":null
    });
    let app_toml = format!(
        "[app]\nname = \"{SLUG}\"\nversion = \"{}.0.0\"\ntitle = \"{MODULE}\"\nmodules = [\"{MODULE}\"]\n",
        if category { 2 } else { 1 }
    );

    fs::create_dir(project).map_err(|e| format!("{}: {e}", project.display()))?;
    let app = project.join("apps").join(SLUG);
    let write = |name: &str, body: &str| -> Result<()> {
        let path = app.join(name);
        fs::write(&path, body).map_err(|e| format!("{}: {e}", path.display()))
    };
    let write_json = |name: &str, body: &Value| -> Result<()> {
        write(
            name,
            &(serde_json::to_string_pretty(body).map_err(|e| e.to_string())? + "\n"),
        )
    };
    let build = || -> Result<()> {
        for dir in ["api", "desk", "doctypes", "fixtures"] {
            fs::create_dir_all(app.join(dir)).map_err(|e| e.to_string())?;
        }
        write("loom_app.toml", &app_toml)?;
        write_json("doctypes/classdesk_help_desk_ticket.json", &ticket)?;
        write_json("fixtures/role.json", &roles)?;
        write_json("desk/config.json", &config)?;
        let reader = include_str!("../templates/helpdesk/my_tickets.rhai");
        let reader = if category {
            reader.replace("\"docstatus\"]", "\"docstatus\", \"category\"]")
        } else {
            reader.to_owned()
        };
        write("api/my_tickets.rhai", &reader)?;
        write(
            "doctypes/classdesk_help_desk_ticket.rhai",
            include_str!("../templates/helpdesk/ticket.rhai"),
        )?;
        write(
            "desk/index.html",
            include_str!("../templates/helpdesk/index.html"),
        )?;
        write("desk/app.js", include_str!("../templates/helpdesk/app.js"))?;
        write("desk/style.css", include_str!("../templates/style.css"))
    };
    build().map_err(|e| format!("{e}; inspect the partial scaffold at {}", project.display()))?;
    println!("Created {MODULE} {version} in {}", project.display());
    Ok(())
}
