"""Virgin 11 (Checkpoint 4): engineering dimension-vs-scan comparison.

Deliberately its own top-level package, separate from `geometry/` and
`measurements/` (the actual, backend-authoritative geometric
measurement engine) and from `ai/` (dataset/inference infrastructure).
Nothing here computes a distance from point-cloud geometry -- it only
compares a design dimension (from an engineering drawing) against a
distance `measurements/` already computed, given an explicit, human-
confirmed association and an explicit, human-supplied engineering
tolerance. See CLAUDE.md section 7 ("Dimensional deviation") and
docs/scandalo_no_db_sprint_handoff.md section 6 for the approved scope.
"""
