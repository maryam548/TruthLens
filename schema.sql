-- Run this in Supabase -> SQL Editor
create extension if not exists "pgcrypto";

create table if not exists users (
  id            uuid primary key default gen_random_uuid(),
  email         text unique not null,
  name          text not null,
  password_hash text not null,
  role          text not null default 'user' check (role in ('user','admin')),
  created_at    timestamptz not null default now()
);

create table if not exists submissions (
  id         uuid primary key default gen_random_uuid(),
  user_id    uuid not null references users(id) on delete cascade,
  headline   text not null default '',
  body       text not null,
  created_at timestamptz not null default now()
);

create table if not exists predictions (
  id               uuid primary key default gen_random_uuid(),
  submission_id    uuid unique not null references submissions(id) on delete cascade,
  verdict          text not null,
  fake_prob        numeric(5,1) not null,
  real_prob        numeric(5,1) not null,
  clickbait_prob   numeric(5,1) not null,
  clickbait_is     boolean not null default false,
  clickbait_method text,
  clickbait_signals jsonb not null default '[]',
  explanation      jsonb not null default '{}',
  style            jsonb not null default '{}',
  fact_checks      jsonb not null default '[]',
  fact_check_error text,
  related_news     jsonb not null default '[]',
  news_error       text,
  model_version    text,
  created_at       timestamptz not null default now()
);

create index if not exists idx_sub_user    on submissions(user_id, created_at desc);
create index if not exists idx_pred_created on predictions(created_at desc);

-- The Flask server uses the service_role key. Enabling RLS with no policies blocks the public anon key entirely.
alter table users       enable row level security;
alter table submissions enable row level security;
alter table predictions enable row level security;
