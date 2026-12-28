"""Incremental, reversible, idempotent SQLite migrations for LeetApptitude Ultimate Edition."""

import json
import sqlite3
import time

CURRENT_MIGRATION_VERSION = 4

DEFAULT_ACHIEVEMENTS = [
    ("first_step", "First Step", "Solved your first aptitude question correctly.", "milestone", "emerald", 1, "correct_total", 1),
    ("problem_solver", "Problem Solver", "Solved 100 unique questions correctly.", "milestone", "teal", 100, "unique_correct", 2),
    ("aptitude_master", "Aptitude Master", "Solved 1,000 unique questions correctly.", "milestone", "indigo", 1000, "unique_correct", 3),
    ("consistent_learner", "Consistent Learner", "Maintained a 7-day daily question streak.", "streak", "amber", 7, "streak_days", 4),
    ("unstoppable", "Unstoppable", "Maintained a 30-day daily question streak.", "streak", "orange", 30, "streak_days", 5),
    ("dedicated_scholar", "Dedicated Scholar", "Maintained a 100-day daily question streak.", "streak", "crimson", 100, "streak_days", 6),
    ("perfect_score", "Perfect Score", "Achieved 100% accuracy in an eligible assessment.", "assessment", "gold", 1, "perfect_assessment", 7),
    ("battle_champion", "Battle Champion", "Won your first Live 1v1 Aptitude Battle.", "battle", "violet", 1, "battle_wins", 8),
    ("battle_legend", "Battle Legend", "Won 50 valid Live 1v1 Aptitude Battles.", "battle", "royal", 50, "battle_wins", 9),
    ("weekly_champion", "Weekly Champion", "Ranked 1st place in a Sunday Weekly Challenge.", "weekly", "gold", 1, "weekly_first", 10),
    ("percentage_expert", "Percentage Expert", "Demonstrated mastery in Percentage (25+ unique solves, >=85% accuracy).", "topic", "cyan", 25, "topic_percentage", 11),
    ("comeback_hero", "Comeback Hero", "Successfully revised and solved 25 mistakes from Mistake Notebook.", "revision", "rose", 25, "mistakes_resolved", 12),
    ("speed_solver", "Speed Solver", "Solved 20+ questions with >=85% accuracy and <=25s average speed.", "speed", "sky", 20, "speed_accuracy", 13),
    ("all_rounder", "All Rounder", "Demonstrated strong mastery across 10 or more aptitude topics.", "mastery", "purple", 10, "strong_topics", 14),
]

DEFAULT_COMPANY_TRACKS = [
    {
        "slug": "tcs",
        "name": "TCS",
        "tagline": "TCS NQT & Digital Aptitude Preparation",
        "overview": "Structured quantitative aptitude preparation covering numerical ability, percentages, ratios, time & work, and data interpretation commonly tested in TCS campus drives.",
        "topics": [0, 1, 5, 10, 11, 12, 16, 17, 23, 24, 31, 32, 37, 38, 39],
        "difficulty_mix": {"easy": 35, "medium": 45, "hard": 20},
        "source_note": "TCS NextStep / NQT official portal",
        "source_url": "https://learning.tcsionhub.in/hub/national-qualifier-test/",
        "last_updated": "2026-12-01",
    },
    {
        "slug": "infosys",
        "name": "Infosys",
        "tagline": "Infosys Campus Recruitment Aptitude Track",
        "overview": "Focused quantitative reasoning, number systems, permutations, probability, and data interpretation aligned with Infosys placement assessments.",
        "topics": [0, 3, 5, 7, 10, 11, 12, 16, 17, 23, 24, 31, 32, 37, 40],
        "difficulty_mix": {"easy": 30, "medium": 50, "hard": 20},
        "source_note": "Infosys Careers Portal",
        "source_url": "https://www.infosys.com/careers/",
        "last_updated": "2026-12-01",
    },
    {
        "slug": "wipro",
        "name": "Wipro",
        "tagline": "Wipro NLTH Quantitative Aptitude Track",
        "overview": "Core arithmetic, simplification, averages, profit & loss, time & distance, and series practice for Wipro campus hiring.",
        "topics": [0, 1, 2, 3, 5, 10, 11, 12, 16, 17, 23, 24, 36, 37],
        "difficulty_mix": {"easy": 40, "medium": 45, "hard": 15},
        "source_note": "Wipro Careers Portal",
        "source_url": "https://careers.wipro.com/",
        "last_updated": "2026-12-01",
    },
    {
        "slug": "accenture",
        "name": "Accenture",
        "tagline": "Accenture Cognitive & Numerical Track",
        "overview": "Fast-paced numerical reasoning covering percentages, ratios, ages, mixtures, probability, and data interpretation.",
        "topics": [0, 5, 7, 10, 11, 12, 16, 17, 22, 31, 32, 37, 38, 39],
        "difficulty_mix": {"easy": 35, "medium": 45, "hard": 20},
        "source_note": "Accenture India Careers",
        "source_url": "https://www.accenture.com/in-en/careers",
        "last_updated": "2026-12-01",
    },
    {
        "slug": "cognizant",
        "name": "Cognizant",
        "tagline": "Cognizant GenC Quantitative Prep",
        "overview": "Essential placement math across number systems, HCF/LCM, percentages, time & work, trains, and simple/compound interest.",
        "topics": [0, 1, 5, 10, 11, 16, 17, 19, 23, 24, 31, 32, 37],
        "difficulty_mix": {"easy": 40, "medium": 45, "hard": 15},
        "source_note": "Cognizant Careers",
        "source_url": "https://careers.cognizant.com/",
        "last_updated": "2026-12-01",
    },
    {
        "slug": "capgemini",
        "name": "Capgemini",
        "tagline": "Capgemini Quantitative & Analytical Track",
        "overview": "Aptitude preparation emphasizing ratios, partnerships, pipes & cisterns, permutations, probability, and charts.",
        "topics": [0, 5, 10, 11, 12, 13, 15, 16, 17, 31, 32, 38, 39],
        "difficulty_mix": {"easy": 35, "medium": 45, "hard": 20},
        "source_note": "Capgemini India Careers",
        "source_url": "https://www.capgemini.com/in-en/careers/",
        "last_updated": "2026-12-01",
    },
    {
        "slug": "zoho",
        "name": "Zoho",
        "tagline": "Zoho Problem-Solving & Quantitative Track",
        "overview": "Logical arithmetic, number puzzles, clocks, calendars, permutations, probability, and multi-step word problems.",
        "topics": [0, 6, 7, 10, 11, 16, 17, 25, 28, 29, 31, 32, 36],
        "difficulty_mix": {"easy": 25, "medium": 45, "hard": 30},
        "source_note": "Zoho Careers",
        "source_url": "https://www.zoho.com/careers/",
        "last_updated": "2026-12-01",
    },
    {
        "slug": "amazon",
        "name": "Amazon",
        "tagline": "Amazon Analytical & Quantitative Reasoning",
        "overview": "High-accuracy quantitative reasoning covering probability, combinatorics, data interpretation, ratios, and rate problems.",
        "topics": [0, 5, 10, 11, 12, 16, 17, 22, 24, 31, 32, 37, 38, 39, 40],
        "difficulty_mix": {"easy": 20, "medium": 45, "hard": 35},
        "source_note": "Amazon Jobs",
        "source_url": "https://www.amazon.jobs/",
        "last_updated": "2026-12-01",
    },
    {
        "slug": "microsoft",
        "name": "Microsoft",
        "tagline": "Microsoft Quantitative & Analytical Prep",
        "overview": "Rigorous mathematical reasoning spanning number theory, probability, series, logarithms, and multi-variable data interpretation.",
        "topics": [0, 8, 9, 10, 16, 17, 24, 31, 32, 36, 37, 39, 40],
        "difficulty_mix": {"easy": 20, "medium": 45, "hard": 35},
        "source_note": "Microsoft Careers",
        "source_url": "https://careers.microsoft.com/",
        "last_updated": "2026-12-01",
    },
    {
        "slug": "deloitte",
        "name": "Deloitte",
        "tagline": "Deloitte Business & Quantitative Aptitude",
        "overview": "Data-heavy aptitude track focusing on percentages, profit & loss, interest, tabulation, bar/pie/line graphs, and ratios.",
        "topics": [5, 10, 11, 12, 13, 23, 24, 30, 32, 37, 38, 39, 40],
        "difficulty_mix": {"easy": 30, "medium": 50, "hard": 20},
        "source_note": "Deloitte Careers",
        "source_url": "https://www2.deloitte.com/ui/en/careers.html",
        "last_updated": "2026-12-01",
    },
    {
        "slug": "hcltech",
        "name": "HCLTech",
        "tagline": "HCLTech Campus Quantitative Track",
        "overview": "Foundational quantitative aptitude covering simplification, decimals, averages, time & distance, boats, and series.",
        "topics": [0, 1, 2, 3, 5, 10, 11, 17, 18, 19, 23, 36, 37],
        "difficulty_mix": {"easy": 45, "medium": 40, "hard": 15},
        "source_note": "HCLTech Careers",
        "source_url": "https://www.hcltech.com/careers",
        "last_updated": "2026-12-01",
    },
    {
        "slug": "tech-mahindra",
        "name": "Tech Mahindra",
        "tagline": "Tech Mahindra Placement Aptitude Track",
        "overview": "Balanced quantitative preparation across numbers, ages, percentages, ratios, mensuration, and data interpretation.",
        "topics": [0, 1, 5, 7, 10, 11, 12, 16, 17, 25, 26, 36, 37, 38],
        "difficulty_mix": {"easy": 40, "medium": 45, "hard": 15},
        "source_note": "Tech Mahindra Careers",
        "source_url": "https://careers.techmahindra.com/",
        "last_updated": "2026-12-01",
    },
]


def run_migrations(db: sqlite3.Connection) -> None:
    """Apply all incremental, idempotent schema migrations and seed data."""
    db.execute("PRAGMA foreign_keys = ON")
    db.execute("""
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version INTEGER PRIMARY KEY,
            description TEXT NOT NULL,
            applied_at INTEGER NOT NULL
        )
    """)

    # Safe column additions on existing tables
    user_cols = {r[1] for r in db.execute("PRAGMA table_info(users)")}
    if user_cols:
        if "status" not in user_cols:
            db.execute("ALTER TABLE users ADD COLUMN status TEXT NOT NULL DEFAULT 'active'")
        if "suspended_at" not in user_cols:
            db.execute("ALTER TABLE users ADD COLUMN suspended_at INTEGER")

    fb_cols = {r[1] for r in db.execute("PRAGMA table_info(feedback)")}
    if fb_cols:
        if "category" not in fb_cols:
            db.execute("ALTER TABLE feedback ADD COLUMN category TEXT NOT NULL DEFAULT 'General Suggestion'")
        if "status" not in fb_cols:
            db.execute("ALTER TABLE feedback ADD COLUMN status TEXT NOT NULL DEFAULT 'open'")
        if "updated_at" not in fb_cols:
            db.execute("ALTER TABLE feedback ADD COLUMN updated_at INTEGER NOT NULL DEFAULT 0")

    notif_cols = {r[1] for r in db.execute("PRAGMA table_info(notifications)")}
    if notif_cols:
        if "link" not in notif_cols:
            db.execute("ALTER TABLE notifications ADD COLUMN link TEXT NOT NULL DEFAULT ''")
        if "body" not in notif_cols:
            db.execute("ALTER TABLE notifications ADD COLUMN body TEXT NOT NULL DEFAULT ''")

    db.executescript("""
        CREATE TABLE IF NOT EXISTS user_profiles (
            uid INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
            username TEXT UNIQUE,
            college_name TEXT NOT NULL DEFAULT '',
            department TEXT NOT NULL DEFAULT '',
            graduation_year INTEGER,
            bio TEXT NOT NULL DEFAULT '',
            public_profile INTEGER NOT NULL DEFAULT 1,
            anonymous_leaderboard INTEGER NOT NULL DEFAULT 0,
            anonymous_alias TEXT NOT NULL DEFAULT '',
            featured_badges TEXT NOT NULL DEFAULT '[]',
            updated_at INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS user_preferences (
            uid INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
            theme TEXT NOT NULL DEFAULT 'system',
            reduced_motion INTEGER NOT NULL DEFAULT 0,
            preferred_difficulty TEXT NOT NULL DEFAULT 'adaptive',
            updated_at INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS question_attempts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            uid INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            question_id TEXT NOT NULL,
            topic_id INTEGER NOT NULL,
            difficulty TEXT NOT NULL DEFAULT 'medium',
            source TEXT NOT NULL DEFAULT 'learn',
            selected_answer TEXT NOT NULL DEFAULT '',
            is_correct INTEGER NOT NULL DEFAULT 0,
            time_spent_ms INTEGER NOT NULL DEFAULT 0,
            attempt_date TEXT NOT NULL,
            created_at INTEGER NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_qa_uid_date ON question_attempts(uid, attempt_date);
        CREATE INDEX IF NOT EXISTS idx_qa_uid_topic ON question_attempts(uid, topic_id);
        CREATE INDEX IF NOT EXISTS idx_qa_uid_q ON question_attempts(uid, question_id);
        CREATE INDEX IF NOT EXISTS idx_qa_created ON question_attempts(created_at);

        CREATE TABLE IF NOT EXISTS daily_activity (
            uid INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            activity_date TEXT NOT NULL,
            attempted_count INTEGER NOT NULL DEFAULT 0,
            correct_count INTEGER NOT NULL DEFAULT 0,
            learning_time_ms INTEGER NOT NULL DEFAULT 0,
            topics_json TEXT NOT NULL DEFAULT '{}',
            updated_at INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (uid, activity_date)
        );
        CREATE INDEX IF NOT EXISTS idx_da_date ON daily_activity(activity_date);

        CREATE TABLE IF NOT EXISTS topic_progress (
            uid INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            topic_id INTEGER NOT NULL,
            attempted_count INTEGER NOT NULL DEFAULT 0,
            correct_count INTEGER NOT NULL DEFAULT 0,
            unique_solved_count INTEGER NOT NULL DEFAULT 0,
            total_time_ms INTEGER NOT NULL DEFAULT 0,
            last_practiced_at INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (uid, topic_id)
        );

        CREATE TABLE IF NOT EXISTS streak_history (
            uid INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            streak_date TEXT NOT NULL,
            source TEXT NOT NULL DEFAULT 'daily_fire',
            created_at INTEGER NOT NULL,
            PRIMARY KEY (uid, streak_date, source)
        );

        CREATE TABLE IF NOT EXISTS bookmark_collections (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            uid INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            name TEXT NOT NULL,
            is_default INTEGER NOT NULL DEFAULT 0,
            created_at INTEGER NOT NULL,
            updated_at INTEGER NOT NULL,
            UNIQUE (uid, name)
        );

        CREATE TABLE IF NOT EXISTS bookmarks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            uid INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            question_id TEXT NOT NULL,
            topic_id INTEGER NOT NULL,
            collection_id INTEGER REFERENCES bookmark_collections(id) ON DELETE SET NULL,
            note TEXT NOT NULL DEFAULT '',
            created_at INTEGER NOT NULL,
            updated_at INTEGER NOT NULL,
            UNIQUE (uid, question_id)
        );
        CREATE INDEX IF NOT EXISTS idx_bm_uid_col ON bookmarks(uid, collection_id);

        CREATE TABLE IF NOT EXISTS personal_notes (
            uid INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            question_id TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            updated_at INTEGER NOT NULL,
            PRIMARY KEY (uid, question_id)
        );

        CREATE TABLE IF NOT EXISTS mistake_notebook (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            uid INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            question_id TEXT NOT NULL,
            topic_id INTEGER NOT NULL,
            difficulty TEXT NOT NULL DEFAULT 'medium',
            source TEXT NOT NULL DEFAULT 'learn',
            last_selected_answer TEXT NOT NULL DEFAULT '',
            incorrect_count INTEGER NOT NULL DEFAULT 1,
            reviewed INTEGER NOT NULL DEFAULT 0,
            resolved_independently INTEGER NOT NULL DEFAULT 0,
            personal_note TEXT NOT NULL DEFAULT '',
            revision_stage INTEGER NOT NULL DEFAULT 0,
            next_revision_at INTEGER NOT NULL DEFAULT 0,
            last_attempted_at INTEGER NOT NULL,
            created_at INTEGER NOT NULL,
            UNIQUE (uid, question_id)
        );
        CREATE INDEX IF NOT EXISTS idx_mn_uid_rev ON mistake_notebook(uid, reviewed, next_revision_at);

        CREATE TABLE IF NOT EXISTS revision_schedule (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            uid INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            question_id TEXT NOT NULL,
            interval_days INTEGER NOT NULL,
            due_at INTEGER NOT NULL,
            completed_at INTEGER,
            outcome TEXT NOT NULL DEFAULT 'pending',
            created_at INTEGER NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_rs_uid_due ON revision_schedule(uid, outcome, due_at);

        CREATE TABLE IF NOT EXISTS battle_rooms (
            id TEXT PRIMARY KEY,
            room_code TEXT UNIQUE NOT NULL,
            host_uid INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            visibility TEXT NOT NULL DEFAULT 'private',
            topics_json TEXT NOT NULL DEFAULT '[]',
            question_count INTEGER NOT NULL DEFAULT 10,
            difficulty TEXT NOT NULL DEFAULT 'medium',
            time_per_question INTEGER NOT NULL DEFAULT 45,
            status TEXT NOT NULL DEFAULT 'waiting',
            current_index INTEGER NOT NULL DEFAULT 0,
            question_started_at REAL NOT NULL DEFAULT 0,
            created_at INTEGER NOT NULL,
            started_at INTEGER,
            finished_at INTEGER,
            expires_at INTEGER NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_br_code ON battle_rooms(room_code);
        CREATE INDEX IF NOT EXISTS idx_br_status ON battle_rooms(status, visibility);

        CREATE TABLE IF NOT EXISTS battle_players (
            room_id TEXT NOT NULL REFERENCES battle_rooms(id) ON DELETE CASCADE,
            uid INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            role TEXT NOT NULL DEFAULT 'guest',
            ready INTEGER NOT NULL DEFAULT 0,
            connected INTEGER NOT NULL DEFAULT 0,
            score INTEGER NOT NULL DEFAULT 0,
            correct_count INTEGER NOT NULL DEFAULT 0,
            total_time_ms INTEGER NOT NULL DEFAULT 0,
            joined_at INTEGER NOT NULL,
            last_seen_at INTEGER NOT NULL,
            PRIMARY KEY (room_id, uid)
        );

        CREATE TABLE IF NOT EXISTS battle_questions (
            room_id TEXT NOT NULL REFERENCES battle_rooms(id) ON DELETE CASCADE,
            q_index INTEGER NOT NULL,
            question_id TEXT NOT NULL,
            PRIMARY KEY (room_id, q_index)
        );

        CREATE TABLE IF NOT EXISTS battle_answers (
            room_id TEXT NOT NULL REFERENCES battle_rooms(id) ON DELETE CASCADE,
            uid INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            q_index INTEGER NOT NULL,
            question_id TEXT NOT NULL,
            selected_answer TEXT NOT NULL DEFAULT '',
            is_correct INTEGER NOT NULL DEFAULT 0,
            points INTEGER NOT NULL DEFAULT 0,
            time_ms INTEGER NOT NULL DEFAULT 0,
            submitted_at REAL NOT NULL,
            PRIMARY KEY (room_id, uid, q_index)
        );

        CREATE TABLE IF NOT EXISTS battle_results (
            room_id TEXT PRIMARY KEY REFERENCES battle_rooms(id) ON DELETE CASCADE,
            winner_uid INTEGER REFERENCES users(id) ON DELETE SET NULL,
            is_draw INTEGER NOT NULL DEFAULT 0,
            summary_json TEXT NOT NULL DEFAULT '{}',
            created_at INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS leaderboard_snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            period TEXT NOT NULL,
            period_key TEXT NOT NULL,
            uid INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            rank INTEGER NOT NULL,
            score INTEGER NOT NULL,
            accuracy REAL NOT NULL DEFAULT 0,
            created_at INTEGER NOT NULL,
            UNIQUE (period, period_key, uid)
        );

        CREATE TABLE IF NOT EXISTS achievements (
            code TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            description TEXT NOT NULL,
            category TEXT NOT NULL,
            color TEXT NOT NULL DEFAULT 'teal',
            threshold INTEGER NOT NULL DEFAULT 1,
            metric TEXT NOT NULL,
            sort_order INTEGER NOT NULL DEFAULT 0,
            active INTEGER NOT NULL DEFAULT 1
        );

        CREATE TABLE IF NOT EXISTS user_achievements (
            uid INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            achievement_code TEXT NOT NULL REFERENCES achievements(code) ON DELETE CASCADE,
            earned_at INTEGER NOT NULL,
            meta_json TEXT NOT NULL DEFAULT '{}',
            PRIMARY KEY (uid, achievement_code)
        );

        CREATE TABLE IF NOT EXISTS certificates (
            id TEXT PRIMARY KEY,
            uid INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            cert_type TEXT NOT NULL,
            reference_key TEXT NOT NULL DEFAULT '',
            title TEXT NOT NULL,
            details TEXT NOT NULL DEFAULT '',
            issued_at INTEGER NOT NULL,
            revoked_at INTEGER,
            revoked_reason TEXT NOT NULL DEFAULT '',
            UNIQUE (uid, cert_type, reference_key)
        );
        CREATE INDEX IF NOT EXISTS idx_cert_uid ON certificates(uid);

        CREATE TABLE IF NOT EXISTS company_tracks (
            slug TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            tagline TEXT NOT NULL DEFAULT '',
            overview TEXT NOT NULL DEFAULT '',
            topics_json TEXT NOT NULL DEFAULT '[]',
            difficulty_mix_json TEXT NOT NULL DEFAULT '{}',
            source_note TEXT NOT NULL DEFAULT '',
            source_url TEXT NOT NULL DEFAULT '',
            last_updated TEXT NOT NULL DEFAULT '',
            active INTEGER NOT NULL DEFAULT 1,
            updated_at INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS company_assessments (
            id TEXT PRIMARY KEY,
            uid INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            company_slug TEXT NOT NULL REFERENCES company_tracks(slug) ON DELETE CASCADE,
            question_ids_json TEXT NOT NULL DEFAULT '[]',
            answers_json TEXT NOT NULL DEFAULT '{}',
            score INTEGER NOT NULL DEFAULT 0,
            total INTEGER NOT NULL DEFAULT 0,
            accuracy REAL NOT NULL DEFAULT 0,
            time_spent_ms INTEGER NOT NULL DEFAULT 0,
            started_at INTEGER NOT NULL,
            finished_at INTEGER
        );
        CREATE INDEX IF NOT EXISTS idx_ca_uid_slug ON company_assessments(uid, company_slug);

        CREATE TABLE IF NOT EXISTS notification_preferences (
            uid INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
            weekly_reminders INTEGER NOT NULL DEFAULT 1,
            battle_updates INTEGER NOT NULL DEFAULT 1,
            achievements_enabled INTEGER NOT NULL DEFAULT 1,
            feedback_replies INTEGER NOT NULL DEFAULT 1,
            revision_reminders INTEGER NOT NULL DEFAULT 1,
            announcements_enabled INTEGER NOT NULL DEFAULT 1,
            email_notifications INTEGER NOT NULL DEFAULT 0,
            updated_at INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS question_reports (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            uid INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            question_id TEXT NOT NULL,
            topic_id INTEGER NOT NULL,
            question_revision INTEGER NOT NULL DEFAULT 1,
            category TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'open',
            admin_note TEXT NOT NULL DEFAULT '',
            resolved_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
            created_at INTEGER NOT NULL,
            resolved_at INTEGER
        );
        CREATE INDEX IF NOT EXISTS idx_qr_status ON question_reports(status, created_at);

        CREATE TABLE IF NOT EXISTS question_revisions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            question_id TEXT NOT NULL,
            topic_id INTEGER NOT NULL,
            revision_no INTEGER NOT NULL DEFAULT 1,
            payload_json TEXT NOT NULL,
            edited_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
            reason TEXT NOT NULL DEFAULT '',
            created_at INTEGER NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_qrev_qid ON question_revisions(question_id, revision_no);

        CREATE TABLE IF NOT EXISTS question_overrides (
            question_id TEXT PRIMARY KEY,
            topic_id INTEGER NOT NULL,
            text TEXT NOT NULL,
            options_json TEXT NOT NULL,
            correct_answer TEXT NOT NULL,
            solution TEXT NOT NULL DEFAULT '',
            formula TEXT NOT NULL DEFAULT '',
            difficulty REAL NOT NULL DEFAULT 0.5,
            revision_no INTEGER NOT NULL DEFAULT 1,
            is_custom INTEGER NOT NULL DEFAULT 0,
            active INTEGER NOT NULL DEFAULT 1,
            updated_at INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS topic_settings (
            topic_id INTEGER PRIMARY KEY,
            enabled INTEGER NOT NULL DEFAULT 1,
            custom_formula_notes TEXT NOT NULL DEFAULT '',
            updated_at INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS recommendation_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            uid INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            recommended_topic_id INTEGER NOT NULL,
            reason TEXT NOT NULL,
            difficulty TEXT NOT NULL DEFAULT 'medium',
            created_at INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS security_audit_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            actor_uid INTEGER,
            action TEXT NOT NULL,
            target_type TEXT NOT NULL DEFAULT '',
            target_id TEXT NOT NULL DEFAULT '',
            details TEXT NOT NULL DEFAULT '',
            ip_address TEXT NOT NULL DEFAULT '',
            created_at INTEGER NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_sal_created ON security_audit_logs(created_at);

        CREATE TABLE IF NOT EXISTS backup_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            filename TEXT NOT NULL,
            size_bytes INTEGER NOT NULL DEFAULT 0,
            sha256 TEXT NOT NULL DEFAULT '',
            integrity_ok INTEGER NOT NULL DEFAULT 0,
            trigger_type TEXT NOT NULL DEFAULT 'manual',
            created_by INTEGER,
            created_at INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS announcements (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            body TEXT NOT NULL,
            priority TEXT NOT NULL DEFAULT 'normal',
            active INTEGER NOT NULL DEFAULT 1,
            created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
            created_at INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS ai_cache (
            cache_key TEXT PRIMARY KEY,
            provider TEXT NOT NULL,
            response_text TEXT NOT NULL,
            created_at INTEGER NOT NULL
        );
    """)

    now = int(time.time())
    for code, title, desc, cat, color, thresh, metric, order in DEFAULT_ACHIEVEMENTS:
        db.execute(
            """INSERT OR IGNORE INTO achievements(code, title, description, category, color, threshold, metric, sort_order)
               VALUES(?, ?, ?, ?, ?, ?, ?, ?)""",
            (code, title, desc, cat, color, thresh, metric, order),
        )

    for tr in DEFAULT_COMPANY_TRACKS:
        db.execute(
            """INSERT OR IGNORE INTO company_tracks(
                   slug, name, tagline, overview, topics_json, difficulty_mix_json,
                   source_note, source_url, last_updated, active, updated_at
               ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)""",
            (
                tr["slug"],
                tr["name"],
                tr["tagline"],
                tr["overview"],
                json.dumps(tr["topics"]),
                json.dumps(tr["difficulty_mix"]),
                tr["source_note"],
                tr["source_url"],
                tr["last_updated"],
                now,
            ),
        )

    db.execute(
        "INSERT OR IGNORE INTO schema_migrations(version, description, applied_at) VALUES(?, ?, ?)",
        (1, "LeetApptitude Ultimate Edition initial schema", now),
    )

    # Migration v2: Hybrid AI Tutor permanent storage, review revisions, persistent jobs, usage & errors
    db.executescript("""
        CREATE TABLE IF NOT EXISTS ai_explanations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            cache_key TEXT UNIQUE NOT NULL,
            question_id TEXT NOT NULL,
            topic_id INTEGER NOT NULL,
            explanation_type TEXT NOT NULL,
            language TEXT NOT NULL DEFAULT 'english',
            question_version INTEGER NOT NULL DEFAULT 1,
            question_content_hash TEXT NOT NULL DEFAULT '',
            source_solution_hash TEXT NOT NULL DEFAULT '',
            prompt_version TEXT NOT NULL DEFAULT 'v2.0',
            answer_context TEXT NOT NULL DEFAULT '',
            explanation_content TEXT NOT NULL,
            structured_response TEXT NOT NULL DEFAULT '{}',
            final_answer TEXT NOT NULL DEFAULT '',
            provider TEXT NOT NULL,
            model_name TEXT NOT NULL DEFAULT '',
            validation_status TEXT NOT NULL DEFAULT 'NEEDS_REVIEW',
            mathematical_verification_status TEXT NOT NULL DEFAULT 'UNVERIFIED',
            admin_review_status TEXT NOT NULL DEFAULT 'pending',
            created_at INTEGER NOT NULL,
            updated_at INTEGER NOT NULL,
            verified_at INTEGER,
            usage_count INTEGER NOT NULL DEFAULT 0,
            last_accessed_at INTEGER NOT NULL DEFAULT 0,
            error_message TEXT NOT NULL DEFAULT '',
            is_outdated INTEGER NOT NULL DEFAULT 0,
            is_private INTEGER NOT NULL DEFAULT 0
        );
        CREATE INDEX IF NOT EXISTS idx_ai_exp_q ON ai_explanations(question_id, explanation_type, language);
        CREATE INDEX IF NOT EXISTS idx_ai_exp_topic ON ai_explanations(topic_id);
        CREATE INDEX IF NOT EXISTS idx_ai_exp_review ON ai_explanations(admin_review_status, validation_status, is_outdated);
        CREATE INDEX IF NOT EXISTS idx_ai_exp_provider ON ai_explanations(provider);

        CREATE TABLE IF NOT EXISTS ai_explanation_revisions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            explanation_id INTEGER NOT NULL REFERENCES ai_explanations(id) ON DELETE CASCADE,
            revision_no INTEGER NOT NULL,
            explanation_content TEXT NOT NULL,
            final_answer TEXT NOT NULL DEFAULT '',
            validation_status TEXT NOT NULL DEFAULT '',
            admin_review_status TEXT NOT NULL DEFAULT '',
            edited_by INTEGER,
            note TEXT NOT NULL DEFAULT '',
            created_at INTEGER NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_ai_rev_exp ON ai_explanation_revisions(explanation_id, revision_no);

        CREATE TABLE IF NOT EXISTS ai_generation_jobs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            question_id TEXT NOT NULL,
            explanation_type TEXT NOT NULL,
            language TEXT NOT NULL DEFAULT 'english',
            provider TEXT NOT NULL DEFAULT 'ollama',
            status TEXT NOT NULL DEFAULT 'Pending',
            priority INTEGER NOT NULL DEFAULT 5,
            attempts INTEGER NOT NULL DEFAULT 0,
            created_at INTEGER NOT NULL,
            started_at INTEGER,
            completed_at INTEGER,
            error_message TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX IF NOT EXISTS idx_ai_jobs_status ON ai_generation_jobs(status, priority, id);

        CREATE TABLE IF NOT EXISTS ai_usage_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            uid INTEGER,
            question_id TEXT NOT NULL,
            topic_id INTEGER NOT NULL,
            explanation_type TEXT NOT NULL,
            language TEXT NOT NULL DEFAULT 'english',
            provider TEXT NOT NULL,
            model_name TEXT NOT NULL DEFAULT '',
            cache_hit INTEGER NOT NULL DEFAULT 0,
            cache_level TEXT NOT NULL DEFAULT 'none',
            is_new_generation INTEGER NOT NULL DEFAULT 0,
            latency_ms INTEGER NOT NULL DEFAULT 0,
            validation_status TEXT NOT NULL DEFAULT '',
            success INTEGER NOT NULL DEFAULT 1,
            error_code TEXT NOT NULL DEFAULT '',
            usage_date TEXT NOT NULL,
            hour_bucket TEXT NOT NULL,
            created_at INTEGER NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_ai_usage_user_date ON ai_usage_logs(uid, usage_date, is_new_generation);
        CREATE INDEX IF NOT EXISTS idx_ai_usage_user_hour ON ai_usage_logs(uid, hour_bucket, is_new_generation);
        CREATE INDEX IF NOT EXISTS idx_ai_usage_date ON ai_usage_logs(usage_date);

        CREATE TABLE IF NOT EXISTS ai_daily_provider_usage (
            usage_date TEXT NOT NULL,
            provider TEXT NOT NULL,
            request_count INTEGER NOT NULL DEFAULT 0,
            updated_at INTEGER NOT NULL,
            PRIMARY KEY (usage_date, provider)
        );

        CREATE TABLE IF NOT EXISTS ai_feedback (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            uid INTEGER NOT NULL,
            explanation_id INTEGER,
            question_id TEXT NOT NULL,
            explanation_type TEXT NOT NULL,
            language TEXT NOT NULL DEFAULT 'english',
            helpful INTEGER NOT NULL,
            comment TEXT NOT NULL DEFAULT '',
            created_at INTEGER NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_ai_fb_exp ON ai_feedback(explanation_id);

        CREATE TABLE IF NOT EXISTS ai_reports (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            uid INTEGER NOT NULL,
            explanation_id INTEGER,
            question_id TEXT NOT NULL,
            explanation_type TEXT NOT NULL,
            language TEXT NOT NULL DEFAULT 'english',
            reason TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'open',
            created_at INTEGER NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_ai_rep_status ON ai_reports(status, created_at);

        CREATE TABLE IF NOT EXISTS ai_settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL,
            updated_by INTEGER,
            updated_at INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS ai_error_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            provider TEXT NOT NULL,
            error_code TEXT NOT NULL,
            message TEXT NOT NULL,
            question_id TEXT NOT NULL DEFAULT '',
            explanation_type TEXT NOT NULL DEFAULT '',
            language TEXT NOT NULL DEFAULT '',
            created_at INTEGER NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_ai_err_created ON ai_error_logs(created_at);
    """)

    db.execute(
        "INSERT OR IGNORE INTO schema_migrations(version, description, applied_at) VALUES(?, ?, ?)",
        (2, "Hybrid AI Tutor permanent storage, review, jobs, and analytics", now),
    )

    # Migration v3: Canonical backend-only question bank + per-user active Mock Test locks (additive only).
    db.executescript("""
        CREATE TABLE IF NOT EXISTS topics (
            id INTEGER PRIMARY KEY,
            slug TEXT UNIQUE NOT NULL,
            name TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            formulas_json TEXT NOT NULL DEFAULT '[]',
            video_title TEXT NOT NULL DEFAULT '',
            video_youtube_id TEXT NOT NULL DEFAULT '',
            prerequisites_json TEXT NOT NULL DEFAULT '[]',
            enabled INTEGER NOT NULL DEFAULT 1,
            updated_at INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS questions (
            id TEXT PRIMARY KEY,
            topic_id INTEGER NOT NULL REFERENCES topics(id),
            set_index INTEGER NOT NULL DEFAULT 0,
            q_num INTEGER NOT NULL DEFAULT 0,
            set_title TEXT NOT NULL DEFAULT 'Exercise',
            text TEXT NOT NULL DEFAULT '',
            has_text INTEGER NOT NULL DEFAULT 1,
            options_json TEXT NOT NULL DEFAULT '{}',
            correct_answer TEXT,
            solution_text TEXT NOT NULL DEFAULT '',
            book_solution_json TEXT NOT NULL DEFAULT '[]',
            book_page TEXT,
            formula TEXT NOT NULL DEFAULT '',
            difficulty_score REAL NOT NULL DEFAULT 0.5,
            difficulty_tier TEXT NOT NULL DEFAULT 'medium',
            chart_key TEXT,
            chart_svg TEXT,
            is_practice INTEGER NOT NULL DEFAULT 0,
            hold INTEGER NOT NULL DEFAULT 0,
            source_conflict INTEGER NOT NULL DEFAULT 0,
            eligible INTEGER NOT NULL DEFAULT 0,
            is_custom INTEGER NOT NULL DEFAULT 0,
            active INTEGER NOT NULL DEFAULT 1,
            revision_no INTEGER NOT NULL DEFAULT 1,
            content_sha256 TEXT NOT NULL DEFAULT '',
            updated_at INTEGER NOT NULL DEFAULT 0
        );
        CREATE INDEX IF NOT EXISTS idx_questions_topic_tier ON questions(topic_id, difficulty_tier, eligible, active);
        CREATE INDEX IF NOT EXISTS idx_questions_topic_set ON questions(topic_id, set_index, q_num);
        CREATE INDEX IF NOT EXISTS idx_questions_eligible ON questions(eligible, active, topic_id);

        CREATE TABLE IF NOT EXISTS active_mock_locks (
            lock_id TEXT PRIMARY KEY,
            uid INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            topics_json TEXT NOT NULL DEFAULT '[]',
            level TEXT NOT NULL DEFAULT 'easy',
            question_ids_json TEXT NOT NULL DEFAULT '[]',
            status TEXT NOT NULL DEFAULT 'active',
            created_at INTEGER NOT NULL,
            expires_at INTEGER NOT NULL,
            released_at INTEGER
        );
        CREATE INDEX IF NOT EXISTS idx_aml_uid_status_exp ON active_mock_locks(uid, status, expires_at);
    """)

    db.execute(
        "INSERT OR IGNORE INTO schema_migrations(version, description, applied_at) VALUES(?, ?, ?)",
        (3, "Canonical backend question bank tables and active mock test locks", now),
    )

    # Migration v4: Server-authoritative Mock Test sessions (Phase 3, additive only).
    db.executescript("""
        CREATE TABLE IF NOT EXISTS mock_sessions (
            id TEXT PRIMARY KEY,
            uid INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            topics_json TEXT NOT NULL DEFAULT '[]',
            level TEXT NOT NULL DEFAULT 'easy',
            question_ids_json TEXT NOT NULL DEFAULT '[]',
            answers_json TEXT NOT NULL DEFAULT '{}',
            answer_times_json TEXT NOT NULL DEFAULT '{}',
            status TEXT NOT NULL DEFAULT 'active',
            score INTEGER,
            correct_count INTEGER NOT NULL DEFAULT 0,
            wrong_count INTEGER NOT NULL DEFAULT 0,
            unanswered_count INTEGER NOT NULL DEFAULT 0,
            total INTEGER NOT NULL DEFAULT 0,
            accuracy REAL NOT NULL DEFAULT 0.0,
            signature TEXT NOT NULL DEFAULT '',
            duration_seconds INTEGER,
            started_at INTEGER NOT NULL,
            expires_at INTEGER,
            submitted_at INTEGER,
            time_consumed_seconds INTEGER NOT NULL DEFAULT 0,
            receipt_json TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_ms_uid_status ON mock_sessions(uid, status, started_at DESC);
        CREATE INDEX IF NOT EXISTS idx_ms_uid_sig ON mock_sessions(uid, signature);
    """)

    db.execute(
        "INSERT OR IGNORE INTO schema_migrations(version, description, applied_at) VALUES(?, ?, ?)",
        (CURRENT_MIGRATION_VERSION, "Server-authoritative mock test sessions", now),
    )
    db.commit()
