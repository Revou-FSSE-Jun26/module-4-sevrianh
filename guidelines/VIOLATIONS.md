# Guideline Violations Report

This report lists guideline violations found in AI-generated code and documents, with the guideline each one breaks and the fix. Status is stated per entry. Checks were run on 2026-11-28 on the development machine; a "Fixed" entry names how the fix was verified. Entries V-08 to V-10 were found during the V10 and V11 design review of the spec and guideline files, so their file references point at documents, not code.

Guideline IDs: `TC-nn` and `ST-nn` are in `.kiro/steering/tech.md` and `structure.md`; `FE-nn`, `BE-nn`, `DB-nn` are in this folder.

## Entry template

```markdown
### V-nn
- **Guideline ID**: `<ID>`
- **File and Line**: `<path>:<line>`
- **What the AI Produced**: <what was wrong>
- **The Fix**: <what was changed>
- **Status**: Fixed | Pending (and how it was verified, or why it is open)
```

---

## Findings

### V-01
- **Guideline ID**: `TC-04`
- **File and Line**: `backend/tests/unit/auth/test_app_factory.py:5`
- **What the AI Produced**: An unused `rules` local variable remained in the app-factory test, producing Flake8 `F841`.
- **The Fix**: The variable and its route-comprehension expression were removed; the test asserts the health view through `app.view_functions` directly.
- **Status**: Fixed. `flake8 app tests` exits 0 with no output.

### V-02
- **Guideline ID**: `TC-04`
- **File and Line**: `backend/tests/unit/auth/test_route_inventory.py:29`
- **What the AI Produced**: A route-inventory tuple was 101 characters long, above the 100-character limit, producing Flake8 `E501`.
- **The Fix**: The tuple was moved onto its own line within the configured limit.
- **Status**: Fixed. `flake8 app tests` exits 0.

### V-03
- **Guideline ID**: `ST-05`, `FE-05`
- **File and Line**: `frontend/app/register/page.tsx:1`
- **What the AI Produced**: The `/register` page was 145 lines with form state, validation and the submit handler inline, above the 120-line limit for a `page.tsx` and against FE-05 (stateful logic belongs in a hook).
- **The Fix**: State, validation and submit moved to `frontend/hooks/useRegisterForm.ts`. The page now maps a `FIELDS` list to inputs and is 60 lines. A new test file `frontend/__tests__/useRegisterForm.test.tsx` covers validation boundaries, the trimmed-name request, redirect to `/login`, and the error path.
- **Status**: Fixed. Every `page.tsx` is at most 114 lines (`login`); Jest 24 suites and 133 tests pass, including the existing `auth-pages.test.tsx`; `tsc --noEmit` and ESLint report 0 problems.

### V-04
- **Guideline ID**: `ST-11`
- **File and Line**: `backend/tests/unit/comments/`
- **What the AI Produced**: The comments service and routes existed without the mirrored test files `test_comments_service.py` and `test_comments_routes.py`.
- **The Fix**: Both files were added. The route tests assert 201 (2 assertions), 400 (3), 401 (6) and 403 (5), which are the cases the rubric names.
- **Status**: Fixed. Both files exist and the backend suite passes (652 tests).

### V-05
- **Guideline ID**: `ST-11`
- **File and Line**: `backend/tests/unit/notifications/`
- **What the AI Produced**: The notifications implementation existed without `test_notifications_service.py` and `test_notifications_routes.py`.
- **The Fix**: Both files were added (mention, pagination, ownership, mark-read).
- **Status**: Fixed. Both files exist and the backend suite passes.

### V-06
- **Guideline ID**: `ST-11`, `TC-19`
- **File and Line**: `frontend/e2e/`
- **What the AI Produced**: Only `helpers/viewport.ts` existed. The Playwright config and the three spec files were missing.
- **The Fix**: `playwright.config.ts`, `e2e/auth.spec.ts`, `e2e/kanban.spec.ts`, `e2e/pages.spec.ts`, the API helpers and the `e2e` and `test:e2e` npm scripts were added.
- **Status**: Fixed for the files. `waitForTimeout` appears 0 times in `frontend/e2e`. **Not yet verified against a live URL**, because no deployment exists; the suite has not been run against Vercel.

### V-07
- **Guideline ID**: `ST-12`, `TC-21`
- **File and Line**: `README.md`, `backend/tools/`, `specs/`
- **What the AI Produced**: The README, the checker scripts and the submission copy of the spec files were missing.
- **The Fix**: The README was written, `backend/tools/` holds `check_changelog.py`, `check_guidelines.py` and `check_traceability.py`, and `specs/` was synchronised from `.kiro/specs/task-management-app/` (all four files are byte-identical on 2026-11-28).
- **Status**: Fixed. The README still marks deployment, live E2E and screenshots as not done.

### V-08
- **Guideline ID**: `FE-02`, `ST-07`
- **File and Line**: `guidelines/frontend.md:32`, `.kiro/steering/structure.md:124`
- **What the AI Produced**: The design placed an admin-only `AnalyticsPanel` in `components/board/`, but FE-02 did not list it. `structure.md` also carried a stale note that FE-02 still listed four `card/` components, so the three documents disagreed about folder contents.
- **The Fix**: FE-02 and the `structure.md` tree and ST-07 now list `AnalyticsPanel.tsx` in `board/`, the stale note was removed, and the rule for when it renders is the new `FE-33` (`guidelines/frontend.md:444`).
- **Status**: Fixed. The guideline checker reports every `FE-`, `BE-` and `DB-` heading with Rule, Rationale and Example (60 headings, 0 incomplete).

### V-09
- **Guideline ID**: `DB-09`
- **File and Line**: `guidelines/database.md:175`
- **What the AI Produced**: While syncing the V11 index changes, the `cards` row of the DB-09 schema table was merged into the `card_comments` row (a row ending in "and x |"), leaving the Card table definition incomplete.
- **The Fix**: The rows were split, the `cards` row was completed (partial unique index per DB-08 and the trigram index `ix_cards_title_lower_trgm`), and schema-test bullets were added for the 12 foreign-key indexes and the `pg_trgm` extension.
- **Status**: Fixed in the document. The matching schema tests are specified in task 3.4 and have not been shown to pass for the trigram index in this report.

### V-10
- **Guideline ID**: `DB-09`, `BE-05` (requirement R26.3)
- **File and Line**: `.kiro/specs/task-management-app/design.md:346`
- **What the AI Produced**: The design listed R26.3 (an index to support title search) as "Not covered" and proposed no index. Case-insensitive substring search with `LIKE '%term%'` cannot use a B-tree index.
- **The Fix**: Decision D-07 (approved V11) adds the GIN trigram index `ix_cards_title_lower_trgm` on `lower(title)`, created by the initial migration after `CREATE EXTENSION IF NOT EXISTS pg_trgm`. BE-05 requires `lower(title) LIKE` with `\`, `%` and `_` escaped so characters match literally.
- **Status**: Fixed in the spec and guidelines. **Open at deployment:** whether `pg_trgm` can be created on the Railway database is not confirmed and must be checked at the first deploy (`tech.md` TC-10).

### V-11
- **Guideline ID**: `TC-21`, `ST-12`
- **File and Line**: `specs/CHANGELOG.md` (entries V2 to V5)
- **What the AI Produced**: The V2 to V5 entries were written in a Changes/Reason/Impact form without the labels `**Prompt**`, `**Before**` and `**After**`.
- **The Fix**: None applied. Rewriting approved history was rejected; V6 to V11 carry all three labels.
- **Status**: Pending. `py backend\tools\check_changelog.py` reports 10 refinement rounds (5 needed) and lists V2, V3, V4 and V5 as missing labels, so the check exits 1. Fixing it needs an explicit decision to add the labels to those entries.

### V-12
- **Guideline ID**: `TC-22`
- **File and Line**: `git log` (commits `9a2a964`, `f01fdf5`, `aa7b59f`, `83b4cea`, `ef2bf40`, `b2f0ab8`)
- **What the AI Produced**: Several commit messages contain the pasted shell command (`git add ... git commit -m "..."`) instead of a phase-prefixed message. No `test:`, `docs:` or `chore(deploy):` commit exists yet, and `feat(frontend):` is not used.
- **The Fix**: None applied. Rewriting pushed history was not done.
- **Status**: Pending. New commits should use the prefixes of TC-22 (`spec:`, `guidelines:`, `feat(backend):`, `feat(frontend):`, `test:`, `docs:`, `chore(deploy):`). The `chore(deploy):` prefix can only be satisfied once a deployment exists.

### V-13
- **Guideline ID**: `FE-28` (guideline gap) and requirement `R9.16`
- **File and Line**: `frontend/hooks/useNotifications.ts:41` (the `setInterval` call, before the fix)
- **What the AI Produced**: The hook only started `setInterval` and never fetched on mount. FE-28 said "polls every `30_000` ms" and did not state a first fetch, so the code followed the guideline literally but did not meet R9.16 (badge while the unread count is greater than 0) at page load. Found on the live site: the badge appeared 33 s after navigation, although the API already held 1 unread Notification.
- **The Fix**: The effect calls `poll()` once when it starts, then every `NOTIFICATION_POLL_MS`. FE-28 now requires the first fetch and its VERIFY line was updated.
- **Status**: Fixed. `useNotifications.test.tsx` has 7 tests; 6 of them fail against the old hook and all 7 pass with the fix. Playwright `e2e/notifications.spec.ts` fails on the old hook (badge not found within 20 s) and passes on the fix (run against a local stack, not the production URL).

### V-14
- **Guideline ID**: `FE-28` and design `D-03`
- **File and Line**: `frontend/components/notifications/NotificationBell.tsx:50`, `frontend/components/card/CardSearch.tsx:39`, `frontend/components/card/MyTaskRow.tsx:20` (links) and `frontend/app/boards/[id]/page.tsx:11` (reads only `invite`), before the fix
- **What the AI Produced**: Three components link to `/boards/<board_id>?card=<card_id>`, as FE-28 and D-03 require, but nothing on Board Detail read the `card` parameter. A click on a notification, a search result or a My Tasks row opened the Board and no Card. FE-28 fixed the link format only and did not say what the target must do, so the generator built half of the feature. Found on the live site.
- **The Fix**: `hooks/useCardDetailModal.ts` owns the open state of a Card's modal, opens it when `card` equals the Card id (also after a soft navigation on the same Board), and removes only `card` on close. `CardItem` uses it. FE-28 and FE-05 now name the hook, and R9.18 states the behavior.
- **Status**: Fixed. `CardItem.test.tsx` fails 2 of 4 on the old code and passes 4 of 4 with the fix; `useCardDetailModal.test.tsx` passes 8 of 8. Playwright `e2e/deep-link.spec.ts` fails 3 of 3 on the old code (URL reaches `?card=`, no dialog) and passes 3 of 3 with the fix, run against a local stack.

### V-15
- **Guideline ID**: `DB-05` (guideline gap) and requirement `R8.14`
- **File and Line**: `backend/app/blueprints/comments/service.py:42` (the `CardCommentEntity(...)` insert, before the fix); `backend/app/models/card_comment.py:11` (the two `utc_now` column defaults)
- **What the AI Produced**: The model follows the DB-05 example: `created_at` and `updated_at` each have `default=utc_now`. SQLAlchemy calls the two defaults separately, so every new Comment had `updated_at` a few microseconds after `created_at`. `CommentItem` shows "edited" when `updated_at > created_at` (R8.14), so every new Comment was labeled edited. Found on the live site. The route test only asserted `updated_at >= created_at` after an edit and never checked a new Comment.
- **The Fix**: `create_comment_service` sets `created_at` and `updated_at` from one `utc_now()` reading. DB-05 now requires one reading where readers compare the two values. The edit route test now asserts `>`, and two tests assert equality for a new Comment.
- **Status**: Fixed for new Comments. `test_create_comment_service_sets_equal_created_and_updated_at` and `test_create_comment_route_returns_no_edit_indicator` fail on the old code (gaps of 4 and 5 microseconds) and pass with the fix; all 50 comments tests pass. Comments already stored keep their gap and still show "edited"; a data fix is not applied (see V15).

### V-16
- **Guideline ID**: requirement `R11.4` and `DB-05` (UTC rule, which covered storage only)
- **File and Line**: `backend/app/blueprints/analytics/service.py:128` (`func.date(ActivityEventEntity.created_at)` in the select and in `group_by`, before the fix)
- **What the AI Produced**: `activity_per_day` grouped events with `date(created_at)`. On a `timestamptz` column PostgreSQL takes that date in the session time zone, while the zero-filled day keys are UTC dates (R11.4 requires "per UTC day"). With a session time zone other than UTC, an event near midnight was counted under no key, and the day sums came out short. Found by `test_analytics_sums_and_exclusions`, which failed (`0 == 2`) on a development database running at `Asia/Bangkok`; production runs at UTC, so the defect was latent there.
- **The Fix**: group by `func.date(func.timezone('UTC', ActivityEventEntity.created_at))`. The change was found in the working tree, made by a parallel Kiro session; it was reviewed and verified in this round. DB-05 now requires UTC conversion before grouping by date.
- **Status**: Fixed. The new `test_activity_per_day_buckets_by_utc_date_whatever_the_session_time_zone` sets the session to UTC-12 and puts an event at 00:30 UTC; it fails on the old code (`0 == 1`) and passes with the fix, independent of the machine time zone. All 12 analytics tests pass.

---

## Before / after metrics

"Before" values are the figures recorded in the previous version of this report. "After" values were measured on 2026-11-28.

| Metric | Before | After |
| :--- | :--- | :--- |
| Violations recorded | 7 | 12 |
| Violations fixed | 2 | 10 |
| Violations pending | 5 | 2 (V-11, V-12) |
| Backend Flake8 issues | 2 | 0 |
| Backend pytest tests passing | 571 | 652 |
| Backend test coverage | 95.64% | 99.06% |
| Frontend ESLint problems | 0 | 0 |
| Frontend TypeScript errors | 0 | 0 |
| Frontend `.ts`/`.tsx` files over 200 lines | 0 | 0 |
| Frontend `page.tsx` files over 120 lines | 1 | 0 |
| Jest suites passing | 23 of 23 | 24 of 24 |
| Jest tests passing | 127 | 133 |
| Guideline headings missing Rule, Rationale or Example | not recorded | 0 of 60 |

Not shown here: a comparison of AI output quality before and after the guidelines existed. That comparison has not been recorded, so no number is claimed.
