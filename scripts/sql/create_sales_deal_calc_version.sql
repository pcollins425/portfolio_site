/*
  sales.deal_calc_version — native DGS Deal Calculator version store.

  Slice 1: save drafts, submit for management approval, approve/reject.
  Management = employees.employee_roles role NOT IN (Sales, Sales Support, Technician).

  Reference keys: DCV-###### (app-assigned from sequence).
  Run on dgs_application_db, then grant_sales_deal_calc_field_api.sql.
*/
SET ANSI_NULLS ON;
SET QUOTED_IDENTIFIER ON;
GO

USE [dgs_application_db];
GO

IF OBJECT_ID(N'sales.deal_calc_version', N'U') IS NULL
BEGIN
    IF OBJECT_ID(N'sales.seq_deal_calc_version_index_key', N'SO') IS NULL
        CREATE SEQUENCE sales.seq_deal_calc_version_index_key AS int START WITH 1 INCREMENT BY 1 CACHE 20;

    CREATE TABLE sales.deal_calc_version (
        reference_key nvarchar(32) NOT NULL,
        index_key int NOT NULL
            CONSTRAINT DF_sales_deal_calc_version_index_key
            DEFAULT (NEXT VALUE FOR sales.seq_deal_calc_version_index_key),
        insert_date datetime2(7) NOT NULL
            CONSTRAINT DF_sales_deal_calc_version_insert_date DEFAULT (SYSUTCDATETIME()),
        update_date datetime2(7) NOT NULL
            CONSTRAINT DF_sales_deal_calc_version_update_date DEFAULT (SYSUTCDATETIME()),
        update_by nvarchar(100) NULL,
        created_by_employee_id nvarchar(25) NOT NULL,
        created_by_name nvarchar(200) NULL,
        title nvarchar(200) NULL,
        casino_name nvarchar(200) NULL,
        status nvarchar(32) NOT NULL
            CONSTRAINT DF_sales_deal_calc_version_status DEFAULT (N'draft'),
        payback_months float NULL,
        light nvarchar(16) NULL,
        deal_json nvarchar(max) NOT NULL,
        result_json nvarchar(max) NULL,
        rates_as_of datetime2(7) NULL,
        approved_by_employee_id nvarchar(25) NULL,
        approved_by_name nvarchar(200) NULL,
        approved_at datetime2(7) NULL,
        approval_note nvarchar(500) NULL,

        CONSTRAINT PK_sales_deal_calc_version PRIMARY KEY CLUSTERED (reference_key),
        CONSTRAINT CK_sales_deal_calc_version_status CHECK (
            status IN (N'draft', N'pending_approval', N'approved', N'rejected')
        ),
        CONSTRAINT CK_sales_deal_calc_version_light CHECK (
            light IS NULL OR light IN (N'green', N'yellow', N'red')
        )
    );

    CREATE NONCLUSTERED INDEX IX_sales_deal_calc_version_status_update
        ON sales.deal_calc_version (status, update_date DESC);

    CREATE NONCLUSTERED INDEX IX_sales_deal_calc_version_created_by
        ON sales.deal_calc_version (created_by_employee_id, update_date DESC);

    PRINT N'Created sales.deal_calc_version.';
END
ELSE
    PRINT N'sales.deal_calc_version already exists; skipping CREATE.';
GO
