/*
  Auth harden — allow API logins to mint/consume exchange codes + write sign-in audit.
  Principals: dashboard_perf_ro (MSSQL_USER) and dgs_field_api if present.
*/
USE [dgs_application_db];
GO

DECLARE @names TABLE (name sysname NOT NULL);
INSERT INTO @names (name)
SELECT p.name
FROM sys.database_principals AS p
WHERE p.name IN (N'dashboard_perf_ro', N'dgs_field_api');

IF NOT EXISTS (SELECT 1 FROM @names)
BEGIN
    RAISERROR(N'Neither dashboard_perf_ro nor dgs_field_api exists.', 16, 1);
    RETURN;
END

DECLARE @name sysname;
DECLARE @sql nvarchar(max);
DECLARE c CURSOR LOCAL FAST_FORWARD FOR SELECT name FROM @names;
OPEN c;
FETCH NEXT FROM c INTO @name;
WHILE @@FETCH_STATUS = 0
BEGIN
    SET @sql = N'
GRANT SELECT, INSERT, UPDATE, DELETE ON OBJECT::[employees].[auth_exchange_code] TO [' + REPLACE(@name, N']', N']]') + N'];
GRANT SELECT, INSERT ON OBJECT::[employees].[auth_sign_in] TO [' + REPLACE(@name, N']', N']]') + N'];';
    EXEC sp_executesql @sql;
    PRINT N'Granted auth_exchange_code + auth_sign_in to ' + @name;
    FETCH NEXT FROM c INTO @name;
END
CLOSE c;
DEALLOCATE c;
GO
