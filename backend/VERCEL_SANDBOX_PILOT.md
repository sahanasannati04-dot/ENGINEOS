# ENGINEOS Vercel Sandbox: opt-in calculator pilot

This is a **restricted pilot** for the trusted two-file ENGINEOS calculator fixture only, not a general cloud execution backend. DockerSandbox remains the default. Enable the pilot only using a nonempty ENGINEOS_VERCEL_WORKSPACE_ID.

The adapter validates the workspace path; accepts only calculator.py and test_calculator.py (plus README.md, LICENSE, .gitignore); uploads only the two Python files from an existing filtered snapshot; installs pinned pytest before denying egress; executes pytest with a short timeout; limits logs; and destroys the sandbox.

This is not equivalent to the DockerSandbox security configuration. Review Vercel Sandbox isolation and quotas and do not run arbitrary code without a broader security audit. Do not put secrets in repository source files.

For Render: leave its current start command in place, install root requirements.txt (which includes vercel-sandbox), and configure VERCEL_TOKEN, VERCEL_PROJECT_ID, VERCEL_TEAM_ID, and ENGINEOS_VERCEL_WORKSPACE_ID privately. Do not store these in code or frontend variables. Verify SDK authentication with a temporary sandbox before production activation.

Only the selected fixture's tests can execute when enabled; other repositories are intentionally rejected. The existing restore helper can reconstruct one pinned public checkout after a restart only when saved chunks match and no unresolved modifications exist. This is not durable workspace persistence or complete workflow validation.

All changes are intentionally isolated on a feature branch until CI and live integration checks pass.
