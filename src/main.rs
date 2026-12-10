mod app;
mod helpdesk;
mod metadata_app;

use serde::Deserialize;
use serde_json::{Value, json};
use std::collections::HashSet;
use std::fs;
use std::io::Write;
use std::path::{Path, PathBuf};

type Result<T> = std::result::Result<T, String>;

#[derive(Default, Deserialize)]
#[serde(untagged)]
enum Flag {
    Bool(bool),
    Int(u8),
    #[default]
    Missing,
}

impl Flag {
    fn value(&self, path: &str) -> Result<bool> {
        match self {
            Self::Bool(value) => Ok(*value),
            Self::Int(1) => Ok(true),
            Self::Int(0) | Self::Missing => Ok(false),
            _ => Err(format!("{path}: expected true, false, 1, or 0")),
        }
    }

    fn require_disabled(&self, path: &str, why: &str) -> Result<()> {
        if self.value(path)? {
            return Err(format!("{path}: {why}"));
        }
        Ok(())
    }
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct DocType {
    doctype: String,
    name: String,
    module: String,
    autoname: String,
    #[serde(default)]
    title_field: Option<String>,
    #[serde(default)]
    search_fields: Option<String>,
    #[serde(default)]
    field_order: Option<Vec<String>>,
    #[serde(default)]
    istable: Flag,
    #[serde(default)]
    issingle: Flag,
    #[serde(default)]
    is_submittable: Flag,
    #[serde(default)]
    is_virtual: Flag,
    #[serde(default)]
    is_tree: Flag,
    fields: Vec<Field>,
    permissions: Vec<Permission>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Field {
    fieldname: String,
    fieldtype: String,
    label: String,
    #[serde(default)]
    description: Option<String>,
    #[serde(default)]
    in_list_view: Flag,
    #[serde(default)]
    reqd: Flag,
    #[serde(default)]
    unique: Flag,
    #[serde(default)]
    read_only: Flag,
    #[serde(default)]
    hidden: Flag,
    #[serde(default)]
    permlevel: u8,
    #[serde(default)]
    options: Option<String>,
    #[serde(default)]
    default: Option<String>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Permission {
    role: String,
    #[serde(default)]
    permlevel: u8,
    #[serde(default)]
    if_owner: Flag,
    #[serde(default)]
    read: Flag,
    #[serde(default)]
    write: Flag,
    #[serde(default)]
    create: Flag,
    #[serde(default)]
    delete: Flag,
}

fn check_text(value: &str, path: &str) -> Result<()> {
    if value.is_empty() || value.trim() != value || value.chars().any(char::is_control) {
        return Err(format!(
            "{path}: expected nonblank text without control characters"
        ));
    }
    Ok(())
}

fn check_name(value: &str, path: &str, max_len: usize) -> Result<()> {
    if value.is_empty()
        || value.len() > max_len
        || !value.as_bytes()[0].is_ascii_alphabetic()
        || !value
            .bytes()
            .all(|c| c.is_ascii_alphanumeric() || c == b' ')
        || value.split(' ').any(str::is_empty)
    {
        return Err(format!(
            "{path}: expected a plain ASCII name of at most {max_len} characters"
        ));
    }
    Ok(())
}

fn check_fieldname(value: &str) -> Result<()> {
    let reserved = [
        "id",
        "name",
        "doctype",
        "owner",
        "creation",
        "modified",
        "modified_by",
        "docstatus",
        "idx",
        "parent",
        "parentfield",
        "parenttype",
    ];
    if value.is_empty()
        || value.len() > 32
        || !value.as_bytes()[0].is_ascii_lowercase()
        || !value
            .bytes()
            .all(|c| c.is_ascii_lowercase() || c.is_ascii_digit() || c == b'_')
        || reserved.contains(&value)
    {
        return Err(format!("fieldname {value:?}: invalid or reserved"));
    }
    Ok(())
}

#[derive(Default)]
struct Diagnostics(Vec<String>);

impl Diagnostics {
    fn check(&mut self, check: Result<()>) {
        if let Err(error) = check {
            self.0.push(error);
        }
    }

    fn require(&mut self, condition: bool, error: impl Into<String>) {
        if !condition {
            self.0.push(error.into());
        }
    }

    fn flag(&mut self, flag: &Flag, path: &str) -> bool {
        match flag.value(path) {
            Ok(value) => value,
            Err(error) => {
                self.0.push(error);
                false
            }
        }
    }
}

fn convert(doc: &DocType) -> std::result::Result<Value, Vec<String>> {
    let mut errors = Diagnostics::default();
    errors.require(doc.doctype == "DocType", "doctype: expected DocType");
    errors.require(
        doc.autoname == "autoincrement",
        "autoname: expected explicit autoincrement; other naming rules are not supported",
    );
    // A demo-only namespace avoids accidental overlap with Loom's core DocTypes.
    errors.check(check_name(&doc.name, "name", 32));
    errors.require(
        doc.name.starts_with("ClassDesk "),
        "name: this prototype only accepts the ClassDesk demo namespace",
    );
    errors.check(check_name(&doc.module, "module", 32));
    for (path, flag) in [
        ("istable", &doc.istable),
        ("issingle", &doc.issingle),
        ("is_submittable", &doc.is_submittable),
        ("is_virtual", &doc.is_virtual),
        ("is_tree", &doc.is_tree),
    ] {
        errors.check(flag.require_disabled(path, "this DocType mode is not supported"));
    }
    errors.require(
        (1..=20).contains(&doc.fields.len()),
        "fields: expected 1 to 20",
    );

    let mut names = HashSet::new();
    let mut fields = Vec::new();
    for field in &doc.fields {
        let name = &field.fieldname;
        let path = format!("fields.{name}");
        errors.check(check_fieldname(name));
        errors.require(
            names.insert(name.as_str()),
            format!("{path}: duplicate fieldname"),
        );
        errors.check(check_text(&field.label, &format!("{path}.label")));
        if let Some(desc) = &field.description {
            errors.check(check_text(desc, &format!("{path}.description")));
        }
        for (key, flag, why) in [
            (
                "reqd",
                &field.reqd,
                "Loom does not enforce nonempty values on every write",
            ),
            (
                "read_only",
                &field.read_only,
                "read-only field semantics are outside this bridge",
            ),
            (
                "hidden",
                &field.hidden,
                "hidden fields are outside this bridge",
            ),
            (
                "unique",
                &field.unique,
                "Frappe and Loom may differ on empty values; not mapped",
            ),
        ] {
            errors.check(flag.require_disabled(&format!("{path}.{key}"), why));
        }
        errors.require(
            field.permlevel == 0,
            format!("{path}.permlevel: nonzero field permissions are not supported"),
        );
        errors.require(
            field.options.as_deref().is_none_or(str::is_empty),
            format!("{path}.options: nonempty options are not supported"),
        );
        errors.require(
            field.default.as_deref().is_none_or(str::is_empty),
            format!("{path}.default: nonempty defaults are not supported"),
        );
        let in_list_view = errors.flag(&field.in_list_view, &format!("{path}.in_list_view"));
        let fieldtype = match field.fieldtype.as_str() {
            "Data" => "Data",
            "Long Text" => "LongText",
            _ => {
                errors.0.push(format!(
                    "{path}.fieldtype: {:?} is not supported",
                    field.fieldtype
                ));
                continue;
            }
        };
        let mut output = json!({
            "fieldname": name, "label": field.label, "fieldtype": fieldtype,
            "in_list_view": in_list_view
        });
        if let Some(desc) = &field.description {
            output["description"] = json!(desc);
        }
        fields.push(output);
    }

    if let Some(order) = &doc.field_order {
        let expected = doc.fields.iter().map(|f| &f.fieldname);
        errors.require(
            order.iter().eq(expected),
            "field_order: must match the fields array exactly",
        );
    }
    errors.require(
        doc.title_field.as_deref().is_none_or(|s| names.contains(s)),
        "title_field: expected a declared field",
    );
    let search_fields = doc
        .search_fields
        .as_deref()
        .filter(|s| !s.is_empty())
        .map(|s| s.split(',').map(str::trim).collect::<Vec<_>>())
        .unwrap_or_default();
    let mut search_seen = HashSet::new();
    errors.require(
        search_fields
            .iter()
            .all(|&s| names.contains(s) && search_seen.insert(s)),
        "search_fields: expected distinct declared fieldnames",
    );

    let mut roles = HashSet::new();
    let mut permissions = Vec::new();
    for (index, permission) in doc.permissions.iter().enumerate() {
        let role = permission.role.as_str();
        let path = format!("permissions[{index}]");
        errors.require(
            roles.insert(role),
            format!("{path}.role: duplicate role {role:?}"),
        );
        errors.require(
            permission.permlevel == 0,
            format!("{path}.permlevel: nonzero permission levels are not supported"),
        );
        errors.check(
            permission
                .if_owner
                .require_disabled(&format!("{path}.if_owner"), "owner scope is not supported"),
        );
        let mode = [
            errors.flag(&permission.read, &format!("{path}.read")),
            errors.flag(&permission.write, &format!("{path}.write")),
            errors.flag(&permission.create, &format!("{path}.create")),
            errors.flag(&permission.delete, &format!("{path}.delete")),
        ];
        match (role, mode) {
            ("System Manager", [true, true, true, true]) => permissions.push(json!({
                "role": "Administrator", "read": true, "write": true, "create": true, "delete": true
            })),
            ("All", [true, false, false, false]) => permissions.push(json!({
                "role": "All", "read": true, "write": false, "create": false, "delete": false
            })),
            _ => errors
                .0
                .push(format!("{path}: unsupported role or grants for {role:?}")),
        }
    }
    errors.require(
        roles.contains("System Manager"),
        "permissions: explicit full System Manager CRUD rule required",
    );
    if !errors.0.is_empty() {
        return Err(errors.0);
    }
    let mut meta = json!({
        "name": doc.name, "module": doc.module,
        "naming_rule": "autoincrement",
        "search_fields": search_fields,
        "fields": fields, "permissions": permissions
    });
    if let Some(title) = &doc.title_field {
        meta["title_field"] = json!(title);
    }
    Ok(meta)
}

fn read_input(input: &Path) -> Result<DocType> {
    use std::io::Read;
    let file = fs::File::open(input).map_err(|err| err.to_string())?;
    let mut bytes = Vec::new();
    file.take(65_537)
        .read_to_end(&mut bytes)
        .map_err(|err| err.to_string())?;
    if bytes.len() > 65_536 {
        return Err("input exceeds 64 KiB".into());
    }
    serde_json::from_slice(&bytes).map_err(|err| format!("unsupported or malformed DocType: {err}"))
}

const MAPPINGS: &[&str] = &[
    "Frappe name → Loom id",
    "Frappe System Manager → Loom Administrator (demo account only)",
];

fn report(input: &Path) -> i32 {
    let candidate = read_input(input)
        .map_err(|error| vec![error])
        .and_then(|doc| convert(&doc));
    let (status, diagnostics) = match candidate {
        Ok(_) => ("convertible_with_demo_mappings", Vec::new()),
        Err(diagnostics) => ("refused", diagnostics),
    };
    let report = json!({
        "report_version": 1, "status": status, "wrote_files": false,
        "mappings": MAPPINGS, "diagnostics": diagnostics,
    });
    println!(
        "{}",
        serde_json::to_string_pretty(&report).expect("known JSON report")
    );
    if diagnostics.is_empty() { 0 } else { 2 }
}

fn write_schema(input: &Path, output: &Path) -> Result<()> {
    let doc = read_input(input)?;
    let meta = convert(&doc).map_err(|errors| errors.join("\n  "))?;
    let payload = serde_json::to_string_pretty(&meta).map_err(|err| err.to_string())? + "\n";
    // create_new applies the no-overwrite rule atomically, including for symlinks.
    let mut file = fs::OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(output)
        .map_err(|err| format!("{}: {err}", output.display()))?;
    if let Err(err) = file.write_all(payload.as_bytes()) {
        drop(file);
        let _ = fs::remove_file(output);
        return Err(format!("{}: {err}", output.display()));
    }
    eprintln!("Converted demo schema only. Frappe name → Loom id; System Manager → Administrator.");
    eprintln!("No source documents, accounts, scripts, or role assignments were copied.");
    Ok(())
}

const USAGE: &str = "Usage:
  classdesk-loom-bridge check INPUT.json
  classdesk-loom-bridge convert --accept-demo-mappings INPUT.json NEW_OUTPUT.json
  classdesk-loom-bridge app from-spec INPUT.json NEW_PROJECT_DIRECTORY
  classdesk-loom-bridge app new SLUG NEW_PROJECT_DIRECTORY
  classdesk-loom-bridge app helpdesk v1|v2 NEW_PROJECT_DIRECTORY

check prints a JSON compatibility report without writing any files.
convert refuses unsupported metadata and never overwrites an existing file.";

fn run() -> Result<i32> {
    let args: Vec<_> = std::env::args_os().skip(1).collect();
    match args.as_slice() {
        [flag] if flag == "--help" || flag == "-h" => println!("{USAGE}"),
        [flag] if flag == "--version" || flag == "-V" => {
            println!("classdesk-loom-bridge {}", env!("CARGO_PKG_VERSION"))
        }
        [group, command, version, destination] if group == "app" && command == "helpdesk" => {
            helpdesk::scaffold(
                version.to_str().ok_or("version is not UTF-8")?,
                &PathBuf::from(destination),
            )?;
        }
        [group, command, input, destination] if group == "app" && command == "from-spec" => {
            metadata_app::scaffold(&PathBuf::from(input), &PathBuf::from(destination))?;
        }
        [group, command, slug, destination] if group == "app" && command == "new" => {
            app::scaffold(
                slug.to_str().ok_or("app slug is not UTF-8")?,
                &PathBuf::from(destination),
            )?;
        }
        [mode, input] if mode == "check" => return Ok(report(&PathBuf::from(input))),
        [mode, flag, input, output] if mode == "convert" && flag == "--accept-demo-mappings" => {
            write_schema(&PathBuf::from(input), &PathBuf::from(output))?;
        }
        [flag, input, output] if flag == "--accept-demo-mappings" => {
            write_schema(&PathBuf::from(input), &PathBuf::from(output))?;
        }
        _ => return Err(USAGE.into()),
    }
    Ok(0)
}

fn main() {
    match run() {
        Ok(0) => {}
        Ok(code) => std::process::exit(code),
        Err(error) => {
            eprintln!("Error: {error}");
            std::process::exit(2);
        }
    }
}
