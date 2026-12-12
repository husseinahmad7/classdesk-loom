use crate::{Result, check_fieldname, check_name, check_text};
use serde::Deserialize;
use serde_json::{Value, json};
use std::{collections::HashSet, fs, io::Read, path::Path};

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Spec {
    schema_version: u8,
    #[serde(default)]
    app_version: Option<String>,
    slug: String,
    title: String,
    title_ar: String,
    fields: Vec<Field>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Field {
    key: String,
    label: String,
    label_ar: String,
    kind: Kind,
    #[serde(default = "required_by_default")]
    required: bool,
}

fn required_by_default() -> bool {
    true
}

#[derive(Deserialize)]
enum Kind {
    Data,
    Text,
}

fn label(value: &str, name: &str) -> Result<()> {
    check_text(value, name)?;
    if value.chars().count() > 80 {
        return Err(format!("{name}: at most 80 characters"));
    }
    Ok(())
}

pub fn scaffold(input: &Path, project: &Path) -> Result<()> {
    const LIMIT: u64 = 16 * 1024;
    let mut raw = Vec::new();
    fs::File::open(input)
        .and_then(|file| file.take(LIMIT + 1).read_to_end(&mut raw))
        .map_err(|e| format!("{}: {e}", input.display()))?;
    if raw.len() as u64 > LIMIT {
        return Err("app specification exceeds 16 KiB".into());
    }
    let spec: Spec = serde_json::from_slice(&raw).map_err(|e| e.to_string())?;
    if spec.schema_version != 1 {
        return Err("app specification: expected schema_version 1".into());
    }
    let version = spec.app_version.as_deref().unwrap_or("0.1.0");
    let pieces: Vec<_> = version.split('.').collect();
    if version.len() > 17
        || pieces.len() != 3
        || pieces.iter().any(|p| {
            p.is_empty()
                || !p.bytes().all(|b| b.is_ascii_digit())
                || (p.len() > 1 && p.starts_with('0'))
                || p.parse::<u16>().is_err()
        })
    {
        return Err("app_version: expected three bounded numeric components".into());
    }
    if spec.slug.len() > 20
        || !spec
            .slug
            .as_bytes()
            .first()
            .is_some_and(u8::is_ascii_lowercase)
        || spec.slug.split('_').any(str::is_empty)
        || !spec
            .slug
            .bytes()
            .all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || b == b'_')
        || matches!(
            spec.slug.as_str(),
            "core" | "system" | "classdesk_helpdesk" | "equipment_booking"
        )
    {
        return Err(
            "app slug: use an unreserved lowercase snake_case identifier up to 20 bytes".into(),
        );
    }
    check_name(&spec.title, "title", 24)?;
    label(&spec.title_ar, "title_ar")?;
    if spec.fields.is_empty()
        || spec.fields.len() > 8
        || !matches!(spec.fields[0].kind, Kind::Data)
        || !spec.fields[0].required
    {
        return Err(
            "fields: expected one to eight fields, first field of kind Data and required".into(),
        );
    }
    let mut seen = HashSet::new();
    for f in &spec.fields {
        check_fieldname(&f.key)?;
        if matches!(
            f.key.as_str(),
            "workflow_state" | "modified_by" | "__proto__" | "constructor" | "prototype"
        ) || !seen.insert(&f.key)
        {
            return Err(format!("field {}: duplicate or reserved", f.key));
        }
        label(&f.label, "label")?;
        label(&f.label_ar, "label_ar")?;
    }

    let title = &spec.title;
    let slug = &spec.slug;
    let type_name = format!("{title} Application");
    let stem = type_name.to_ascii_lowercase().replace(' ', "_");
    let applicant = format!("{title} Applicant");
    let reviewer = format!("{title} Reviewer");
    let mut fields = Vec::new();
    let mut view = Vec::new();
    let mut hook = String::from("fn before_insert(doc) {\n");
    for f in &spec.fields {
        let (kind, limit) = match f.kind {
            Kind::Data => ("Data", 140),
            Kind::Text => ("Text", 2000),
        };
        let k = &f.key;
        fields.push(
            json!({"fieldname":k,"label":f.label,"fieldtype":kind,"reqd":f.required,"in_list_view":true}),
        );
        let mut field_view =
            json!({"key":k,"label":f.label,"label_ar":f.label_ar,"kind":kind,"limit":limit});
        if !f.required {
            field_view["required"] = json!(false);
        }
        view.push(field_view);
        if f.required {
            hook.push_str(&format!(
            "    if !doc.contains(\"{k}\") || type_of(doc.{k}) != \"string\" {{ throw \"{k} must be text\"; }}\n    let value = doc.{k};\n    value.trim();\n    if value == \"\" || value.len > {limit} {{ throw \"Invalid {k} length\"; }}\n"
            ));
        } else {
            hook.push_str(&format!(
                "    if doc.contains(\"{k}\") {{\n        let value = doc.{k};\n        if type_of(value) != \"string\" || value.len > {limit} {{ throw \"Invalid optional {k}\"; }}\n    }}\n"
            ));
        }
    }
    hook.push_str(
        "    #{ workflow_state: \"Pending\", docstatus: 0, owner: loom_session_user() }\n}\n",
    );
    fields.push(json!({"fieldname":"workflow_state","label":"State","fieldtype":"Data","read_only":true,"in_list_view":true}));
    let doc = json!({
        "name":type_name,"module":title,"naming_rule":"autoincrement","title_field":spec.fields[0].key,
        "search_fields":[spec.fields[0].key],"is_submittable":true,"fields":fields,
        "permissions":[{"role":applicant,"create":true},{"role":reviewer,"read":true,"submit":true}],
        "workflow": {"name":format!("{title} Review"),"document_type":type_name,"is_active":true,
            "states":[{"state":"Pending","doc_status":0},{"state":"Approved","doc_status":1}],
            "transitions":[{"state":"Pending","action":"Submit","next_state":"Approved","allowed":reviewer}]}
    });
    let roles = json!([
        {"id":applicant,"role_name":applicant,"module":title,"is_custom":true,"description":"Submit a new application without reading the queue"},
        {"id":reviewer,"role_name":reviewer,"module":title,"is_custom":true,"description":"Read and approve submissions"}
    ]);
    let ui = json!({"title":title,"title_ar":spec.title_ar,"type":type_name,"applicant":applicant,"reviewer":reviewer,"fields":view});
    let manifest = format!(
        "[app]\nname = \"{slug}\"\nversion = \"{version}\"\ntitle = \"{title}\"\nmodules = [\"{title}\"]\n"
    );
    // The new directory is our only write destination; existing directories and symlinks are never followed.
    fs::create_dir(project).map_err(|e| format!("{}: {e}", project.display()))?;
    let app = project.join("apps").join(slug);
    let result = (|| -> std::io::Result<()> {
        for sub in ["doctypes", "fixtures", "desk"] {
            fs::create_dir_all(app.join(sub))?;
        }
        let write_json = |path: &str, data: &Value| {
            fs::write(
                app.join(path),
                format!("{}\n", serde_json::to_string_pretty(data)?),
            )
        };
        fs::write(app.join("loom_app.toml"), manifest)?;
        fs::write(app.join(".classdesk-managed-metadata"), "1\n")?;
        write_json(&format!("doctypes/{stem}.json"), &doc)?;
        fs::write(app.join(format!("doctypes/{stem}.rhai")), hook)?;
        write_json("fixtures/role.json", &roles)?;
        write_json("desk/config.json", &ui)?;
        fs::write(
            app.join("desk/index.html"),
            include_str!("../templates/metadata/index.html"),
        )?;
        fs::write(
            app.join("desk/app.js"),
            include_str!("../templates/metadata/app.js"),
        )?;
        fs::write(
            app.join("desk/style.css"),
            include_str!("../templates/metadata/style.css"),
        )
    })();
    result.map_err(|e| {
        format!(
            "{e}; a partial scaffold may remain at {}",
            project.display()
        )
    })?;
    println!("Created {title} at {}", app.display());
    Ok(())
}
