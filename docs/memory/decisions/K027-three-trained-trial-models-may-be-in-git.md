# K27: The three trained karma_train models may be in git; all other model files and all student data stay out

- Date: 2026-12-24
- Decision: `region_detector.pt`, `evidence_detector.pt` and `criterion_matcher.joblib` may be committed to `research/karma_train/models/`, each with its SHA-256 in `MANIFEST.tsv`. Every other model file, and all scans, handwriting, readings and marks, stay out of git
- Rationale: User. The team can get the trial models straight from the repo
- Known risk: the models were trained on students' answer books, written training rights are unconfirmed, and the repo is public, so a published file cannot be fully taken back. They are trial models, not for the product
- Changes repo decision: K21 (models are shared only as a private zip), and is an exception to D5 (commercial-licence data only in training). D23 stands: MAT-03 is never used for training
