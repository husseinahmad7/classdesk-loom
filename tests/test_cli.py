"""Exercise the built Rust CLI without PostgreSQL or third-party Python packages."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
BINARY = str(Path(sys.argv.pop(1)).resolve())
SAMPLE = json.loads((ROOT / "fixtures/registration.json").read_text(encoding="utf8"))


class BridgeTests(unittest.TestCase):
    def test_app_scaffold_supports_multiple_names_and_isolated_native_roles(self):
        with tempfile.TemporaryDirectory() as scratch:
            for slug, title in (("equipment_booking", "Equipment Booking"), ("study_room", "Study Room")):
                project = Path(scratch, slug)
                result = subprocess.run([BINARY, "app", "new", slug, project],
                                        capture_output=True, text=True, timeout=5)
                self.assertEqual(result.returncode, 0, result.stderr)
                app = project / "apps" / slug
                expected = {"loom_app.toml", "fixtures/role.json", f"doctypes/{slug}_request.json",
                            f"doctypes/{slug}_request.rhai", "desk/config.json", "desk/index.html",
                            "desk/style.css", "desk/app.js"}
                self.assertEqual({str(p.relative_to(app)) for p in app.rglob("*") if p.is_file()}, expected)
                config = json.loads((app / "desk/config.json").read_text())
                meta = json.loads((app / f"doctypes/{slug}_request.json").read_text())
                clerk, reviewer = config["clerk"], config["reviewer"]
                self.assertEqual(config["title"], title)
                self.assertEqual(meta["name"], config["request"])
                self.assertEqual([p["role"] for p in meta["permissions"]], [clerk, reviewer])
                self.assertEqual({t["allowed"] for t in meta["workflow"]["transitions"]}, {reviewer})
                self.assertEqual({r["role_name"] for r in json.loads((app / "fixtures/role.json").read_text())},
                                 {clerk, reviewer})

    def test_app_scaffold_refuses_existing_destinations_and_invalid_slug(self):
        with tempfile.TemporaryDirectory() as scratch:
            folder = Path(scratch)
            marker = folder / "keep"
            marker.write_text("unchanged")
            target = folder / "fresh"
            for slug in ("../other", "Upper", "bad__slug", "a" * 25):
                result = subprocess.run([BINARY, "app", "new", slug, target], capture_output=True, timeout=5)
                self.assertEqual(result.returncode, 2)
                self.assertFalse(target.exists())
            for existing in (folder, marker):
                result = subprocess.run([BINARY, "app", "new", "valid", existing], capture_output=True, timeout=5)
                self.assertEqual(result.returncode, 2)
            self.assertEqual(list(folder.iterdir()), [marker])
            self.assertEqual(marker.read_text(), "unchanged")

    def test_helpdesk_versions_are_distinct_and_requesters_have_no_generic_read(self):
        with tempfile.TemporaryDirectory() as scratch:
            for version in ("v1", "v2"):
                project = Path(scratch, version)
                result = subprocess.run([BINARY, "app", "helpdesk", version, project],
                                        capture_output=True, text=True, timeout=5)
                self.assertEqual(result.returncode, 0, result.stderr)
                app = project / "apps/classdesk_helpdesk"
                config = json.loads((app / "desk/config.json").read_text())
                schema = json.loads((app / "doctypes/classdesk_help_desk_ticket.json").read_text())
                self.assertEqual(config["version"], version)
                self.assertEqual(config["category"], version == "v2")
                fields = [f for f in schema["fields"] if f["fieldname"] == "category"]
                self.assertEqual(len(fields), int(version == "v2"))
                if fields:
                    self.assertFalse(fields[0].get("reqd", False))
                requester = next(p for p in schema["permissions"] if p["role"] == config["requester"])
                self.assertEqual(requester, {"role":config["requester"], "create":True})
                self.assertEqual({p["allowed"] for p in schema["workflow"]["transitions"]}, {config["agent"]})

    def test_helpdesk_upgrade_refuses_modified_sources(self):
        with tempfile.TemporaryDirectory() as scratch:
            project = Path(scratch, "active")
            subprocess.run([BINARY, "app", "helpdesk", "v1", project], check=True, capture_output=True, timeout=5)
            path = project / "apps/classdesk_helpdesk/desk/config.json"
            path.write_text("local change")
            result = subprocess.run([sys.executable, ROOT / "scripts/upgrade-helpdesk.py", BINARY, project],
                                    capture_output=True, text=True, timeout=5)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("no files changed", result.stderr)
            self.assertEqual(path.read_text(), "local change")

    def invoke(self, doc, *, accepted=True, preexisting=False):
        with tempfile.TemporaryDirectory() as scratch:
            source, out = Path(scratch, "input.json"), Path(scratch, "output.json")
            source.write_text(doc if isinstance(doc, str) else json.dumps(doc), encoding="utf8")
            if preexisting:
                out.write_text("original", encoding="utf8")
            flags = ["convert", "--accept-demo-mappings"] if accepted else ["convert"]
            result = subprocess.run(
                [BINARY, *flags, str(source), str(out)], capture_output=True, text=True, timeout=5
            )
            return result, out.read_text(encoding="utf8") if out.is_file() else None

    def mutate(self, path, value):
        doc = copy.deepcopy(SAMPLE)
        target = doc
        for key in path[:-1]:
            target = target[key]
        target[path[-1]] = value
        return doc

    def reject(self, doc, diagnostic, **kwargs):
        result, output = self.invoke(doc, **kwargs)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn(diagnostic, result.stderr)
        self.assertIsNone(output)

    def report(self, fixture):
        with tempfile.TemporaryDirectory() as scratch:
            directory = Path(scratch)
            result = subprocess.run(
                [BINARY, "check", str(ROOT / "fixtures" / fixture)],
                cwd=directory, capture_output=True, text=True, timeout=5,
            )
            self.assertEqual(list(directory.iterdir()), [])
            self.assertEqual(result.stderr, "")
            report = json.loads(result.stdout)
            self.assertEqual(report["report_version"], 1)
            self.assertFalse(report["wrote_files"])
            return result, report

    def test_nonwriting_compatibility_report_accepts_two_fixtures(self):
        for fixture in ("registration.json", "private-notes.json"):
            with self.subTest(fixture=fixture):
                result, report = self.report(fixture)
                self.assertEqual(result.returncode, 0)
                self.assertEqual(report["status"], "convertible_with_demo_mappings")
                self.assertEqual(report["diagnostics"], [])
                self.assertEqual(len(report["mappings"]), 2)

    def test_nonwriting_report_lists_all_recognized_refusals_deterministically(self):
        result, report = self.report("refused.json")
        repeat, _ = self.report("refused.json")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, repeat.stdout)
        self.assertEqual(report["status"], "refused")
        self.assertEqual([msg.split(":")[0] for msg in report["diagnostics"]], [
            "autoname", "fields.student_name.reqd", "fields.status.options",
            "fields.status.fieldtype", "permissions[1].if_owner",
        ])

    def test_refused_conversion_emits_no_schema(self):
        fixture = json.loads((ROOT / "fixtures/refused.json").read_text(encoding="utf8"))
        self.reject(fixture, "permissions[1].if_owner")

    def test_administrator_only_fixture_does_not_create_all_grant(self):
        fixture = json.loads((ROOT / "fixtures/private-notes.json").read_text(encoding="utf8"))
        result, output = self.invoke(fixture)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([p["role"] for p in json.loads(output)["permissions"]], ["Administrator"])

    def test_help_and_version(self):
        for flag, fragment in [("--help", "check INPUT.json"), ("--version", "0.3.0")]:
            result = subprocess.run([BINARY, flag], capture_output=True, text=True, timeout=5)
            self.assertEqual(result.returncode, 0)
            self.assertIn(fragment, result.stdout)

    def test_converts_synthetic_metadata(self):
        result, output = self.invoke(SAMPLE)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("name → Loom id", result.stderr)
        self.assertIn("System Manager → Administrator", result.stderr)
        meta = json.loads(output)
        self.assertEqual(meta["naming_rule"], "autoincrement")
        self.assertEqual(meta["search_fields"], ["student_name", "note"])
        self.assertEqual(meta["title_field"], "student_name")
        self.assertEqual(meta["fields"], [
            {"fieldname": "student_name", "fieldtype": "Data",
             "label": "اسم الطالب / Student name", "in_list_view": True},
            {"fieldname": "note", "fieldtype": "LongText",
             "label": "ملاحظة / Note", "in_list_view": False},
        ])
        self.assertEqual(meta["permissions"], [
            {"role": "Administrator", "read": True, "write": True, "create": True, "delete": True},
            {"role": "All", "read": True, "write": False, "create": False, "delete": False},
        ])

    def test_explicit_mapping_acknowledgment(self):
        self.reject(SAMPLE, "Usage:", accepted=False)

    def test_output_never_overwrites(self):
        result, output = self.invoke(SAMPLE, preexisting=True)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(output, "original")

    def test_rejects_unmapped_naming_and_modes(self):
        for path, value, message in [
            (["name"], "User", "demo namespace"),
            (["autoname"], "naming_series:", "other naming rules"),
            (["istable"], 1, "DocType mode"),
            (["is_submittable"], True, "DocType mode"),
        ]:
            with self.subTest(path=path):
                self.reject(self.mutate(path, value), message)

    def test_rejects_discarding_rules(self):
        for key, value in [("reqd", 1), ("unique", 1), ("read_only", 1),
                           ("hidden", 1), ("default", "Student"), ("depends_on", "eval:doc.note"),
                           ("options", "Email"), ("permlevel", 1), ("in_list_view", 2)]:
            with self.subTest(key=key):
                self.reject(self.mutate(["fields", 0, key], value), key if key != "permlevel" else "field permissions")

    def test_rejects_unmapped_field_types(self):
        for kind in ("Select", "Link", "Table", "Currency"):
            with self.subTest(kind=kind):
                self.reject(self.mutate(["fields", 0, "fieldtype"], kind), kind)

    def test_rejects_permissions_changes(self):
        for path, value, why in [
            (["permissions"], [], "System Manager"),
            (["permissions", 1, "write"], 1, "grants"),
            (["permissions", 1, "if_owner"], 1, "owner scope"),
            (["permissions", 1, "role"], "Guest", "unsupported role"),
            (["permissions", 1, "export"], 1, "unknown field"),
        ]:
            with self.subTest(path=path):
                self.reject(self.mutate(path, value), why)

    def test_rejects_invalid_identifiers_or_references(self):
        for path, value, why in [
            (["fields", 1, "fieldname"], "id", "reserved"),
            (["fields", 1, "fieldname"], "student_name", "duplicate"),
            (["fields", 1, "fieldname"], 'x"bad', "invalid"),
            (["title_field"], "name", "declared field"),
            (["search_fields"], "name", "declared field"),
            (["field_order"], ["note", "student_name"], "field_order"),
        ]:
            with self.subTest(path=path):
                self.reject(self.mutate(path, value), why)

    def test_rejects_duplicate_keys_invalid_json_and_oversize(self):
        self.reject(json.dumps(SAMPLE).replace('"permissions":', '"permissions":[],"permissions":'), "duplicate field")
        self.reject("{", "malformed")
        self.reject(" " * 65_537, "exceeds 64 KiB")


    def test_metadata_scaffold_builds_a_different_app_from_the_same_desk(self):
        spec = json.loads((ROOT / "fixtures/course-enrolment-app.json").read_text())
        spec.update(slug="seminar_signup", title="Seminar Signup", title_ar="التسجيل في الندوة")
        spec["fields"] = spec["fields"][:1]
        spec["fields"][0]["key"] = "participant"
        with tempfile.TemporaryDirectory() as tmp:
            source, project = Path(tmp) / "spec.json", Path(tmp) / "new"
            source.write_text(json.dumps(spec))
            args = [BINARY, "app", "from-spec", source, project]
            result = subprocess.run(args, capture_output=True, text=True, timeout=5)
            self.assertEqual(result.returncode, 0, result.stderr)
            app = project / "apps" / "seminar_signup"
            self.assertEqual((app / ".classdesk-managed-metadata").read_text(), "1\n")
            config = json.loads((app / "desk" / "config.json").read_text())
            schema = json.loads((app / "doctypes" / "seminar_signup_application.json").read_text())
            self.assertEqual(config["fields"][0]["key"], "participant")
            self.assertEqual(config["type"], schema["name"])
            self.assertEqual(schema["title_field"], "participant")
            self.assertEqual(schema["permissions"], [
                {"role": "Seminar Signup Applicant", "create": True},
                {"role": "Seminar Signup Reviewer", "read": True, "submit": True},
            ])
            self.assertNotIn("Seminar Signup", (app / "desk" / "app.js").read_text())
            refused = subprocess.run(args, capture_output=True, text=True, timeout=5)
            self.assertEqual(refused.returncode, 2)
            self.assertEqual(config, json.loads((app / "desk" / "config.json").read_text()))

    def test_metadata_scaffold_versions_optional_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "v2"
            spec = ROOT / "fixtures/course-enrolment-app-v2.json"
            result = subprocess.run([BINARY, "app", "from-spec", spec, project],
                                    capture_output=True, text=True, timeout=5)
            self.assertEqual(result.returncode, 0, result.stderr)
            app = project / "apps" / "course_enrolment"
            self.assertIn('version = "0.2.0"', (app / "loom_app.toml").read_text())
            config = json.loads((app / "desk" / "config.json").read_text())
            schema = json.loads((app / "doctypes" / "course_enrolment_application.json").read_text())
            self.assertEqual((config["fields"][-1]["key"], config["fields"][-1]["required"]),
                             ("preferred_schedule", False))
            optional = next(field for field in schema["fields"] if field["fieldname"] == "preferred_schedule")
            self.assertIs(optional["reqd"], False)

    def test_metadata_scaffold_refuses_unsupported_specs_without_writing(self):
        case = json.loads((ROOT / "fixtures/course-enrolment-app.json").read_text())
        for change in [{"schema_version": 2}, {"slug": "../escape"}, {"fields": case["fields"] * 2},
                       {"fields": [{**case["fields"][0], "kind": "Link"}]},
                       {"fields": [{**case["fields"][0], "key": "modified_by"}]},
                       {"title": "bad\nname"}, {"permissions": []}, {"app_version": "0.2.0-dev"},
                       {"app_version": "0.02.0"}, {"app_version": "0.2.65536"},
                       {"fields": [{**case["fields"][0], "required": False}]}]:
            with self.subTest(change=change), tempfile.TemporaryDirectory() as tmp:
                source, project = Path(tmp) / "spec.json", Path(tmp) / "new"
                source.write_text(json.dumps({**case, **change}))
                refused = subprocess.run([BINARY, "app", "from-spec", source, project],
                                         capture_output=True, text=True, timeout=5)
                self.assertEqual(refused.returncode, 2)
                self.assertFalse(project.exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
