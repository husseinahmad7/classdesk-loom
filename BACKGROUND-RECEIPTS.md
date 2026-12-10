# Optional background receipt proof

This test-only check uses the current generated Course Enrolment app with an existing managed reviewer. It does not add a route, permission, login type, notification, timer, or Loom migration. The worker reads a fresh role-checked loopback response from the same resource as the reviewer queue. It writes no application fields to its own private SQLite ledger, only stable IDs for submitted applications in the current page. Booking is not part of the receipt workload.

## What the check proves

The same operator [verification command](QUICKSTART.md) exercises these cases on fictional applications:

1. An existing applicant cannot list the reviewer queue, and Booking roles cannot read it.
2. Approved applications on the returned page are eligible; pending rows are not.
3. A simulated failure after insert but before commit rolls the transaction back. A new iteration can reconcile the same approved rows.
4. Replaying the same approved page inserts no duplicate receipts. Another test process reopens the ledger after Loom restarts and reconciles that page again without changes.

The ledger has a per-database primary key on the application ID, so it is valid only for this temporary site and its current data history. Do not share it across sites or reuse it after restoring/reseeding the source: an ID alone cannot identify the same application across independent histories. The reviewer response can contain ordinary application fields in memory; this is not a field-limited service account. This path cannot prove discovery of records outside the current page, automatic retry scheduling, end-to-end atomicity with approval, a delivery deadline, or production durability. No passwords, approvals, or receipt data are written to a real service. The proof's temporary directory and ledger are removed by the existing harness.

## Why this does not use Loom's native queue

The pinned upstream [queue](https://github.com/shridarpatil/loom/blob/08d59c2af7a20b5c3bd80c33650f75b92a6face3/crates/loom_queue/src/queue.rs) retries handled failures, but its claim selects queued rows and marks them running. That path does not provide a lease or crash reclaim for an already running row. The [Rhai enqueue](https://github.com/shridarpatil/loom/blob/08d59c2af7a20b5c3bd80c33650f75b92a6face3/crates/loom_core/src/script/context.rs) inserts via the pool rather than participating in the approval transaction and logs insert failures. The [native worker](https://github.com/shridarpatil/loom/blob/08d59c2af7a20b5c3bd80c33650f75b92a6face3/crates/loom_queue/src/worker.rs) executes with administrator context and marks completion separately from the receipt. Those are not the authority and transaction boundaries wanted here.

A full feature would need a separately reviewed, scoped service identity, durable approval/outbox coupling or a complete paginated reconciliation path, a stable site/application/event key, and atomic receipt/acknowledgment or lease-based replay. Test process death while a job is owned, approval replay after restart, reviewer revocation, and cross-site IDs before offering such a feature. Do not route through privileged scripts to bypass these boundaries.
