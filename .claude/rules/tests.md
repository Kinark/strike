---
paths:
  - "agent-suite/tests/**"
  - "panel/tests/**"
  - "panel/static/tests/**"
  - "portal/static/tests/**"
---

# Test rules

- **No test reaches a browser, the Keychain or Stripe.** Every suite test module imports
  `tests/_guard.py` first; the engine runs on a recording fake wire.
- **Fixtures are invented and gate-clean**: ids built by concatenation, `@example.com`
  addresses, no real name, address or phone. Run `python3 -I tools/gate.py` on the file.
- **Deterministic**: fixed clocks, no sleeps for correctness, no order dependence.
- **Mutation-check a new test**: remove the rule it covers and see it fail.
- New Python test files go in the package's `test` script and must pass on
  `/usr/bin/python3` 3.9.
