-- MeetMind AI — PostgreSQL initialisation script
-- Runs once when the Docker container is first created.

-- Enable useful extensions
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS "pg_trgm";   -- trigram search
CREATE EXTENSION IF NOT EXISTS "btree_gin"; -- GIN indexes for composite types

-- Create a separate schema for application tables (cleaner than using public)
CREATE SCHEMA IF NOT EXISTS meetmind;

-- Set the search path so SQLAlchemy doesn't need to qualify every table name
SELECT current_database() AS db_name \gset
ALTER DATABASE :"db_name" SET search_path TO meetmind, public;
