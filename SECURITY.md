# RetainAI Security

## Final security cleanup — 2 Jan 2027

### Checked
- Secrets scan of current code: no real API keys, private keys, or tokens
  found. Only test/dev placeholder constants and empty `.env.example`
  fields. `.env` is git-ignored; `.gitignore` now also covers `.env.*`
  (except `.env.example`), `*.pem`, `*.key`, model weights (`*.gguf`).
- Tenant isolation: org_id comes only from authenticated DB identity,
  never from request bodies/headers; queries are org-scoped, Postgres
  RLS + append-only hash-chained audit log in place.
- SQL: parameterised queries only; no string-formatted SQL found.
- XSS: dashboard escapes user/CSV values via `esc()` before HTML.
- Auth: RS256/JWKS in production, 20 auth attempts/minute/IP rate limit
  (refresh excluded), refresh cookie HttpOnly+Secure+SameSite=Lax.
- Password reset: hashed single-use tokens, 20-minute TTL, prior tokens
  invalidated, rate limited, sessions revoked, confirmation email.
  Note: reset intentionally confirms whether an account exists
  (owner's product decision, 31 Dec 2026).
- Headers live: HSTS, nosniff, Referrer-Policy, X-Frame-Options,
  Permissions-Policy, CSP in report-only mode (enforce after console
  check on custom domain). No permissive CORS middleware.
- Dependencies pinned in `production/requirements.txt`.

### Fixed in this cleanup
- Permission tightening: `GET /audit` now requires audit permission
  (owner/admin/analyst); `POST /uploads/complete` and
  `POST /uploads/{id}/restore` now require train permission
  (owner/admin/analyst). Viewer is read-only again and receives a
  clear 403 message. Admin/analyst accounts are unaffected.
- Owner API-keys connect/remove are record-only by design (key values
  are never stored or wired); endpoints now say so explicitly in
  their response instead of implying a live connection. Real provider
  keys belong in server environment only.
- `security.txt` contact updated to retainai.support@gmail.com.

### Remaining owner actions
- Rotate every password/app-password pasted in chat or screenshots
  (Gmail app passwords, owner/admin passwords).
- Enable Keycloak admin MFA; restrict SSH to known IPs / key only.
- Verify backups + restore test; Garage versioning/object-lock.
- Before real client data: penetration test, per-org AI usage limits,
  encrypt stored integration secrets at rest, CSP enforcing.
