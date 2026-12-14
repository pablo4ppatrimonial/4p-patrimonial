-- SOMENTE DESENVOLVIMENTO LOCAL. Executado por `supabase db reset`.
-- Define a senha local do papel da API. Em produção, a senha vem do cofre de
-- segredos e é aplicada pela equipe de operação (ver docs/database.md).
alter role sdr_api with password 'sdr_api_local_dev';
