-- Field API: read/write sales.deal_calc_version for Deal Calculator.
-- Run on dgs_application_db after create_sales_deal_calc_version.sql.
-- Idempotent.

USE [dgs_application_db];
GO

IF NOT EXISTS (SELECT 1 FROM sys.database_principals WHERE name = N'dgs_field_api')
BEGIN
    RAISERROR(N'dgs_field_api user missing — run setup_field_api_login.sql first.', 16, 1);
    RETURN;
END;
GO

GRANT SELECT, INSERT, UPDATE ON OBJECT::[sales].[deal_calc_version] TO [dgs_field_api];
GO

PRINT N'Granted SELECT/INSERT/UPDATE on sales.deal_calc_version to dgs_field_api.';
GO
