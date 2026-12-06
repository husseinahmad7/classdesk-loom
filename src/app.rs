use crate::Result;
use serde_json::{Value, json};
use std::{fs, path::Path};

pub fn scaffold(slug: &str, project: &Path) -> Result<()> {
    if slug.is_empty()
        || slug.len() > 24
        || !slug.as_bytes()[0].is_ascii_lowercase()
        || slug.split('_').any(str::is_empty)
        || !slug
            .bytes()
            .all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || b == b'_')
    {
        return Err("app slug must be lowercase snake_case, at most 24 ASCII characters".into());
    }
    let title = slug
        .split('_')
        .map(|part| format!("{}{}", part[..1].to_ascii_uppercase(), &part[1..]))
        .collect::<Vec<_>>()
        .join(" ");
    let request = format!("{title} Request");
    let clerk = format!("{title} Clerk");
    let reviewer = format!("{title} Reviewer");
    let app = project.join("apps").join(slug);
    let metadata = json!({
        "name": request, "module": title, "naming_rule": "autoincrement",
        "title_field": "subject", "search_fields": ["subject"], "is_submittable": true,
        "fields": [
            {"fieldname":"subject","label":"Subject","fieldtype":"Data","reqd":true,"in_list_view":true},
            {"fieldname":"purpose","label":"Purpose","fieldtype":"Text","reqd":true},
            {"fieldname":"workflow_state","label":"State","fieldtype":"Data","read_only":true,"in_list_view":true}
        ],
        "permissions": [
            {"role":clerk,"read":true,"create":true},
            {"role":reviewer,"read":true,"submit":true,"cancel":true}
        ],
        "workflow":{
            "name":format!("{title} Review"),"document_type":request,"is_active":true,
            "states":[{"state":"Draft","doc_status":0},{"state":"Approved","doc_status":1},{"state":"Cancelled","doc_status":2}],
            "transitions":[
                {"state":"Draft","action":"Submit","next_state":"Approved","allowed":reviewer},
                {"state":"Approved","action":"Cancel","next_state":"Cancelled","allowed":reviewer}
            ]
        }
    });
    let roles = json!([
        {"id":clerk,"role_name":clerk,"module":title,"description":"Creates and reads requests"},
        {"id":reviewer,"role_name":reviewer,"module":title,"description":"Reviews and transitions requests"}
    ]);
    let ui = json!({"title":title,"request":request,"clerk":clerk,"reviewer":reviewer});
    let toml = format!(
        "[app]\nname = \"{slug}\"\nversion = \"0.1.0\"\ntitle = \"{title}\"\nmodules = [\"{title}\"]\n"
    );
    // create_dir rejects an existing project, regular file or symlink.
    fs::create_dir(project).map_err(|e| format!("{}: {e}", project.display()))?;
    let build = || -> Result<()> {
        for dir in ["doctypes", "fixtures", "desk"] {
            fs::create_dir_all(app.join(dir)).map_err(|e| e.to_string())?;
        }
        let write = |name: &str, contents: &str| {
            fs::write(app.join(name), contents).map_err(|e| e.to_string())
        };
        let json_write = |name: &str, data: &Value| {
            write(
                name,
                &(serde_json::to_string_pretty(data).map_err(|e| e.to_string())? + "\n"),
            )
        };
        write("loom_app.toml", &toml)?;
        json_write(&format!("doctypes/{slug}_request.json"), &metadata)?;
        json_write("fixtures/role.json", &roles)?;
        json_write("desk/config.json", &ui)?;
        write(
            &format!("doctypes/{slug}_request.rhai"),
            include_str!("../templates/request.rhai"),
        )?;
        write("desk/index.html", include_str!("../templates/index.html"))?;
        write("desk/app.js", include_str!("../templates/app.js"))?;
        write("desk/style.css", include_str!("../templates/style.css"))?;
        Ok(())
    };
    build().map_err(|e| {
        format!(
            "{e}. A partial scaffold may remain at {}; inspect before removing it.",
            project.display()
        )
    })?;
    println!("Created {title} at {}", app.display());
    Ok(())
}
