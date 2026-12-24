# 2026-12-24 · Trained trial models allowed in git (K27)

## Done
- The forbidden-file check allows three named models in `research/karma_train/models/`, each with a checksum. Everything else stays blocked.

## Next
- Rajat adds the three files and their checksums.

## Gotchas
- The check cannot see inside a model file. Look for student text, names and personal paths before pushing.
