# Security Policy

## Reporting a vulnerability

Do **not** open a public issue for anything that could expose operator data,
payment rails, or credentials. Use GitHub's private vulnerability reporting on
this repository (Security → Report a vulnerability). If that is unavailable,
contact the operator through their published channels. You will get a human
answer, usually within days.

## Hard rules for this repository

1. **No secrets in git.** `.env`, payment handles, tokens, keys, and personal
   payment rails live in `.env` (gitignored) or the environment — never in
   source. `.env.example` ships blanks only.
2. **CI gates on secrets.** Every push/PR runs a tracked-files secret sweep
   (AWS keys, private key blocks, GitHub/OpenAI/Slack/Google tokens) in
   `.github/workflows/ci.yml` and fails the build on any finding.
3. **GIT-MRI is the ship gate.** `python -m factory mri .` must report
   `MRI-PASS` before release. Blockers: tracked `.env`, secret findings,
   health < 40.
4. **OFFLINE_FALLBACK stays on.** The factory works with no network and no
   API keys; cloud lanes (Gemini, Composio) are additive, never required.
5. **Money is zero-trust.** Agents draft; only the operator taps
   (RSIS808_MANUAL_TAP). No code path may mark a payment complete — that is
   frozen in `core/FROZEN_CONTRACT.json`.
6. **Comms are drafts.** `adapters/comms-gate.contract.json` maps every
   send-capable surface to DRAFT ONLY. Sending requires the operator's
   manual tap; there is no internal send tool and never will be one.
7. **PII hygiene.** OCR outbox, meeting notes, and vault exports may contain
   PII: encrypt at rest on any host, keep retention ≤ 90 days, and never
   commit them (`.data/`, `.factory/` are gitignored).
8. **Git history is not scrubbable by edit.** Removing a secret from a file
   does not purge it from history. If a real credential ever lands in git:
   rotate it first, then rewrite history (`git filter-repo`) with the
   operator's explicit approval and a force-push window.
