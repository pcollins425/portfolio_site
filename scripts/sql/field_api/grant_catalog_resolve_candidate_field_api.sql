-- Grants for Validation > Theme/Software queue table.
-- Run on dgs_application_db after create_projects_catalog_resolve_candidate.sql.
-- Idempotent.

USE [dgs_application_db];
GO

IF OBJECT_ID(N'projects.catalog_resolve_candidate', N'U') IS NULL
BEGIN
    RAISERROR(N'projects.catalog_resolve_candidate missing -- run create script first.', 16, 1);
    RETURN;
END;

DECLARE @targets TABLE (name SYSNAME NOT NULL);
INSERT INTO @targets (name)
SELECT name
FROM sys.database_principals
WHERE name IN (N'dgs_field_api', N'dashboard_perf_ro');

IF NOT EXISTS (SELECT 1 FROM @targets)
BEGIN
    RAISERROR(N'Neither dgs_field_api nor dashboard_perf_ro exists -- run setup first.', 16, 1);
    RETURN;
END;

DECLARE @principal SYSNAME;
DECLARE target_cursor CURSOR LOCAL FAST_FORWARD FOR SELECT name FROM @targets;
OPEN target_cursor;
FETCH NEXT FROM target_cursor INTO @principal;

WHILE @@FETCH_STATUS = 0
BEGIN
    DECLARE @sql NVARCHAR(MAX);
    DECLARE @q SYSNAME = REPLACE(@principal, N']', N']]');

    SET @sql = N'GRANT SELECT, INSERT, UPDATE ON OBJECT::[projects].[catalog_resolve_candidate] TO [' + @q + N'];';
    EXEC sp_executesql @sql;

    PRINT N'Granted catalog_resolve_candidate SELECT/INSERT/UPDATE to ' + @principal + N'.';

    FETCH NEXT FROM target_cursor INTO @principal;
END
CLOSE target_cursor;
DEALLOCATE target_cursor;
GO
