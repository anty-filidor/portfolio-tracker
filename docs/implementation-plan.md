# MVP implementation plan

The [project brief](project-brief.md) defines scope and calculation rules. Build on
`feat/portfolio-mvp` in small commits, each with a working entry point and synthetic checks.

| Commit                                      | Deliverable                                                                                                                                                           |
| ------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Plan the MVP                                | Record the agreed stack and sequence.                                                                                                                                 |
| Add cash snapshot storage                   | Validate the seed's cash section, preserve original currency and provenance, and store dated snapshots in SQLite. Test repeated and conflicting imports.              |
| Add the local cash dashboard                | Select a JSON file, preview cash values, confirm the import, and reopen saved snapshots in Streamlit.                                                                 |
| Import securities and purchase history      | Add instruments, account-specific holdings, operations, and a purchase panel. Preserve verified holdings and unresolved cost details.                                 |
| Add bonds, property, and retirement         | Import and display remaining categories with their dates, estimates, and restrictions.                                                                                |
| Assemble totals and history                 | Reconcile PLN totals, separate investable assets and net worth, and show historical values once multiple snapshots exist. Add the available performance calculations. |
| Add backup and verify the private migration | Export and restore local JSON, validate the baseline locally against source references, and document run and backup commands.                                         |

The full import now previews all five asset categories and commits them together. The original cash
and securities import modes remain available under the import scope selector. A correction requires
confirmation for the stated date and archives the previous revision. The history view uses saved
valuations, and the JSON backup includes their source evidence and revisions.

Use synthetic data for committed tests. Keep the real seed, generated database, and reconciliation
outputs in `private/`. The [README](../README.md) contains run, import and backup commands.
