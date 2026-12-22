# Cloud validation for the calculator fixture

The Render API sends the two selected Python files from its filtered snapshot to the production function at `https://engineos.vercel.app/api/validate`. The function uses its own Vercel deployment identity to create a disposable Sandbox. The existing user approval and rollback rules still apply. No laptop process is required.

## Scope and controls

- Enable this only for the trusted ENGINEOS calculator fixture. Other workspaces and commands are rejected in this mode. Only `calculator.py` and `test_calculator.py` are uploaded, each limited to 64 KiB. Keep both files free of credentials.
- The fixed HTTPS request is signed using HMAC-SHA256. It has a 45-second clock tolerance and duplicate detection within each warm function instance. There is no global replay cache.
- A fresh Python 3.14 VM installs pytest 8.4.2 with access restricted to PyPI hosts. Outbound access is denied before upload. The function runs the fixed pytest command with a 30-second timeout, limits each output stream to 32 KiB, and requests destruction on exit. The VM execution limit is 90 seconds. Each run consumes provider quota.
- A timeout, malformed result or infrastructure error cannot produce a passing result. An approved edit can still be marked applied if validation is unavailable. Review it before making more edits.

## Production setup

1. Deploy the Next.js project with root `frontend` and the existing Render start command for the pinned public checkout.
2. Configure the same random 32-byte hexadecimal `ENGINEOS_VALIDATION_KEY` as a sensitive production variable in Vercel and a private environment variable in Render. Keep it out of client variables, previews, logs and Git. No general Vercel token is required on Render.
3. On Render, set `ENGINEOS_VERCEL_WORKSPACE_ID` to the intended workspace ID. Redeploy both services after coordinating a key rotation. Clear the workspace selector to return to Docker mode on hosts with a configured Docker runtime.
4. To smoke test the untouched pinned calculator, optionally set `ENGINEOS_VALIDATION_PROBE` to a new 6–32 character lowercase alphanumeric or hyphen label on Render. The background check uses a 24-hour Redis claim per label. It checks for five passing tests through the normal pipeline and one expected failure in a separate VM. Set the label to `off` after checking the logs. No approval or database modification is performed.

## Restart behavior

The restore command verifies the public repository, branch, revision and stored index. For the selected fixture it reconstructs only matching, approved edits to the two existing files in a private staging directory. Prepared proposals and rolled-back edits are skipped. Inconsistent histories, unexpected file changes and index mismatches stop restoration. An existing workspace is left alone. This does not push edits to GitHub or provide general persistent storage.
