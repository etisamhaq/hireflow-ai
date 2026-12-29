# Changing running code: patching and Worker Versioning

A candidate's workflow can run for weeks. If you deploy new workflow code meanwhile, old workflows replay their history against the new code. If the new code makes different decisions (different activities, in a different order), the replay fails with a **non-determinism error**.

## Patching (used in HireFlow)

`workflows/candidate.py`:

```python
cv = self.app.cv_text
if workflow.patched("anonymize-cv-before-screening"):
    cv = await call(services.anonymize_cv, self.app.name, self.app.cv_text)
```

- Workflows that **started before** this code existed replay without the extra activity: `patched` returns `False`, because their history has no patch marker.
- **New** workflows record the marker and take the new path.

When no old workflows are left, change it to `workflow.deprecate_patch("anonymize-cv-before-screening")`. In a later release, remove the `if` entirely.

## Worker Versioning (the alternative)

Instead of `if` branches, run old and new code side by side:
- Each worker deployment has a version (`WorkerDeploymentConfig`).
- **Pinned** workflows stay on the version they started on until they finish.
- **Auto-upgrade** workflows move to the newest version.
- You promote a version with `temporal worker deployment set-current-version`.

This suits long workflows like HireFlow's well, but it needs a deployment process. See [exercises](exercises.md).

## Safety net

`tests/test_candidate.py::test_replay_is_deterministic` replays a full history against the current code. Run it, or replay histories downloaded from production, before deploying.
