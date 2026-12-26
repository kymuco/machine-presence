# Reliable presence observations

A failed presence request or failed refresh preflight makes the current state unverified.
The panel displays unknown and an explicit unavailable summary, clearing old confidence
and evidence. This does not assert that a machine is offline. A successful current
observation restores the normal status and evidence. Observation IDs are monotonic,
per-machine acceptance is independent, and obsolete cycle failures cannot invalidate
newer observations. No hardware operations are needed for regression testing.

Run `node --test tests/server/presence_observation.test.cjs` or
`pytest tests/server/test_presence_observation.py`. The Pytest wrapper skips explicitly
when Node is unavailable locally, but fails in GitHub Actions. A successful run of all five
JavaScript tests emits the standalone marker `PRESENCE_JS_REGRESSIONS_OK: 5/5`. Browser accessibility and responsive rendering require separate checks.
