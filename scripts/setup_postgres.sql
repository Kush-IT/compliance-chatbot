-- Create the app's database user and database. Run as the postgres admin:
--   & "C:\Program Files\PostgreSQL\16\bin\psql.exe" -U postgres -f scripts\setup_postgres.sql
-- psql asks you to type the new password; it is never stored in this file.
CREATE ROLE compliance_app LOGIN;
CREATE DATABASE compliance OWNER compliance_app;
\password compliance_app
