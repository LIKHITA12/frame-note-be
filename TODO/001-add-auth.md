# TODO 001 — Add user authentication and project ownership

Title: Add user authentication and project ownership

Description: Implement user accounts, JWT auth, and associate `Project`, `Video`, and `Note` records with `user_id`. Add signup, login, and protect API routes.

Acceptance Criteria:
1. Signup/login work (email+password), passwords hashed.
2. JWT issued and required for protected endpoints.
3. Users cannot access other users' projects, videos, or notes.
4. Unit tests exist for auth flows and access control.

Files to update:
- `frame-note-be/app/config.py`
- `frame-note-be/app/database.py`
- `frame-note-be/app/router.py`
- `frame-note-be/app/main.py`

Suggested steps:
1. Add `users` table and Alembic migration.
2. Implement bcrypt password hashing and JWT utils.
3. Add auth dependency and protect routes; add tests.

Estimate: 7 business days
Priority: High
