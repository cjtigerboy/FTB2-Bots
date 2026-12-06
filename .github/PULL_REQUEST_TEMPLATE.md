## Summary
Describe what this PR changes and why.

## Checklist
- [ ] No copyrighted game files, ISOs, extracted assets, decompilations, or encryption keys are included
- [ ] No personal paths, emails, or capture logs are included
- [ ] Runtime modules remain Python standard library only (no new third-party runtime dependencies)
- [ ] `python -W error::SyntaxWarning -m compileall -q work scripts` passes
- [ ] `python scripts/run_tests.py --core` passes (and `--all` if ISO-extracted data is present)
