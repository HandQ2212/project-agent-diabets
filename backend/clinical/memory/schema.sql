-- Patient Memory (Bước 9). Chạy idempotent khi khởi tạo PgPatientStore. CHỈ dữ liệu demo/giả lập (HANDOFF §3).
CREATE TABLE IF NOT EXISTS patients (
    id uuid PRIMARY KEY,
    display_name text NOT NULL,
    demo boolean NOT NULL DEFAULT true,
    diabetes_status text NOT NULL DEFAULT 'unknown',
    status_source text,
    birth_year int,
    sex text,
    pregnant boolean,
    created_at timestamptz NOT NULL DEFAULT now()
);
-- Đồng ý theo mục đích; bản ghi mới nhất cho mỗi mục đích là hiệu lực (giữ lịch sử để audit).
CREATE TABLE IF NOT EXISTS consents (
    id bigserial PRIMARY KEY,
    patient_id uuid NOT NULL REFERENCES patients(id) ON DELETE CASCADE,
    purpose text NOT NULL,                       -- store_health_data | use_in_chat
    granted boolean NOT NULL,
    at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS observations (
    id bigserial PRIMARY KEY,
    patient_id uuid NOT NULL REFERENCES patients(id) ON DELETE CASCADE,
    type text NOT NULL,                          -- blood_glucose | hba1c | weight | ...
    value double precision NOT NULL,
    unit text NOT NULL,
    timing text NOT NULL DEFAULT 'unknown',
    source text NOT NULL,                        -- manual | meter | lab | cgm | user_message | demo
    measured_at timestamptz NOT NULL,
    verification_level text NOT NULL,            -- self_reported | device | lab_verified
    consent_id bigint REFERENCES consents(id),
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS observations_patient_time ON observations (patient_id, type, measured_at);
CREATE TABLE IF NOT EXISTS medications (
    id bigserial PRIMARY KEY,
    patient_id uuid NOT NULL REFERENCES patients(id) ON DELETE CASCADE,
    name text NOT NULL,
    note text NOT NULL DEFAULT '',               -- người dùng tự ghi (vd. liều bác sĩ kê) — hệ thống không gợi ý liều
    started_on date,
    stopped_on date,
    source text NOT NULL DEFAULT 'self_reported'
);
-- Giả thuyết của AI tách khỏi dữ kiện (state.py): không bao giờ tự thành dữ kiện đã xác nhận.
CREATE TABLE IF NOT EXISTS hypotheses (
    id bigserial PRIMARY KEY,
    patient_id uuid NOT NULL REFERENCES patients(id) ON DELETE CASCADE,
    statement text NOT NULL,
    proposed_by text NOT NULL,
    status text NOT NULL DEFAULT 'open',         -- open | confirmed_by_clinician | rejected
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS predictions (
    id bigserial PRIMARY KEY,
    patient_id uuid NOT NULL REFERENCES patients(id) ON DELETE CASCADE,
    model text NOT NULL,
    version text NOT NULL,
    inputs_hash text,
    inputs jsonb NOT NULL,
    output jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS audit_log (
    id bigserial PRIMARY KEY,
    patient_id uuid,                             -- không FK: nhật ký giữ lại sau khi xóa hồ sơ
    actor text NOT NULL,                         -- user | assistant | system
    action text NOT NULL,
    detail jsonb NOT NULL DEFAULT '{}'::jsonb,
    at timestamptz NOT NULL DEFAULT now()
);
