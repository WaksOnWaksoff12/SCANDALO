"""RGB/depth-to-3D observation layer (Virgin 9 geometric infrastructure).

This package is reusable, testable infrastructure built on top of the
already source-verified, already empirically-validated camera pipeline
in backend/experiments/pixel_to_3d_validation.py (see
docs/registration_validation_need_ni_waks.md). It is explicitly NOT
full AI-to-3D structural-component recognition: no trained model, no
component classification, and no automatic 2D-detection-to-dimension
conversion live here. See docs/virgin9_geometric_integration.md.

backend/observations/ has no import relationship with backend/geometry
or backend/measurements in either direction -- this stays separate
infrastructure, never a silent rewrite of the existing, tested
measurement engine.
"""
