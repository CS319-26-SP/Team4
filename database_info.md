How to Run Migrations

# Step 1: Rebuild the backend image (picks up new migration files)
docker compose up -d --build fastapi-app

# Step 2: Run migrations
docker compose run --rm fastapi-app uv run alembic upgrade head

Via Docker (recommended)

  # From the project root (Team4/)

  # 1. Start just the database
  docker compose up -d postgres

  # 2. Wait for it to be healthy
  docker compose exec postgres pg_isready -U postgres

  # 3. Run migrations inside the backend container
  docker compose run --rm fastapi-app uv run alembic upgrade head

Useful Alembic commands (all run from the project root Team4/):

  # Check current migration state
  docker compose run --rm fastapi-app uv run alembic current

  # See migration history
  docker compose run --rm fastapi-app uv run alembic history

  # Rollback the Phase 1 migration
  docker compose run --rm fastapi-app uv run alembic downgrade 4d6a807db21c

  # Rollback everything
  docker compose run --rm fastapi-app uv run alembic downgrade base

  # Generate SQL without running it (dry run)
  docker compose run --rm fastapi-app uv run alembic upgrade head --sql

Known frontend impact: The register form sends full_name and bilkent_id which are no longer stored. The API won't error (Pydantic ignores extra fields) but those values are silently dropped. The frontend team should update the form for the new schema.


 Roadmap

  Phase 1: Fix users table + add foundational tables

  Priority: Highest — everything depends on these

  1. Rewrite users migration — align with implementation plan spec:
    - UUID PK (user_id), password_hash, role CHECK (author/reviewer/lab_director/system_admin), plus reviewer-only fields (expertise_topics, current_workload, reviewer_point) and
  admin-only fields (clearance_level, session_timeout, ai_service_enabled)
    - Update the SQLAlchemy model accordingly
  2. labs table — simple (lab_id UUID, name, created_at)
  3. lab_members junction table — (user_id, lab_id, joined_at)
  4. lab_directors junction table — (user_id, lab_id, assigned_at) with UNIQUE on lab_id
  5. sessions table — for token management (session_id, user_id, token, expires_at, session_time)

  Phase 2: Paper submission pipeline

  Priority: High — core domain

  6. venues table — (venue_id, name, type, deadline, is_ai_recommended)
  7. paper_types table — (type_id, name, checklist_template JSONB)
  8. papers table — the big one with all FKs (to venues, paper_types, labs), status CHECK constraint for the full workflow (draft -> accepted/rejected), author_ids UUID[],
  overleaf_link, use_ai, etc.
  9. co_authors table (from author-reviewer doc) — normalized co-author info (paper_id, name, email)
  10. paper_reviewer_history — tracks which reviewers previously reviewed a paper (used to exclude old reviewers on resubmission)

  Phase 3: Review system

  Priority: High — follows paper submission

  11. assignments table — reviewer-paper assignments with accept/decline, deadline extension fields
  12. review_templates table — AI-predefined templates per paper type (template_id, name, paper_type_id FK, criteria JSONB)
  13. reviews table — 1:1 with assignment (score, comments, confidential_remarks, recommendation, template_id FK)

  Phase 4: Author-Reviewer specific tables

  Priority: Medium — from the author-reviewer doc

  14. evaluation_questions — seed data (10 questions for evaluating reviewers)
  15. reviewer_evaluations — author evaluates reviewer (scores INTEGER[], average_score, comments, request_new_reviewer)
  16. discussions + discussion_replies — paper-level threaded comments with tags
  17. review_commits — git-style review history (hash, message, diff_data JSONB)

  Phase 5: Notifications & Gamification

  Priority: Lower — can be added last

  18. notifications table — (recipient_id, type, message, is_read)
  19. badges table — (badge_id, name, description, icon, criteria JSONB)
  20. user_badges junction — (user_id, badge_id, awarded_at)