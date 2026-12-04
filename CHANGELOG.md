# Release notes

## 0.2.0

- Added a read-only, versioned JSON compatibility report. Refused parsed
  schemas list all recognized validation errors instead of stopping at the
  first one. Unsupported input still produces no converted file.
- Added a separate administrator-only notes fixture and an example refused
  for multiple reasons. Both supported fixtures can be verified with the
  same disposable Loom/PostgreSQL test script.
- Added GitHub Pages documentation and a converter CI workflow. No framework
  source, binary, data export, or user account is distributed here.
