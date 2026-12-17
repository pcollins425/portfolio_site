/*
  employees.auth_exchange_code — one-time login codes (JWT never in redirect URL).
  employees.auth_sign_in — durable sign-in audit (success + failure).

  Run on dgs_application_db. App uses dashboard MSSQL user (INSERT/UPDATE/SELECT/DELETE).
*/
SET ANSI_NULLS ON;
SET QUOTED_IDENTIFIER ON;
GO

USE [dgs_application_db];
GO

IF OBJECT_ID(N'employees.auth_exchange_code', N'U') IS NULL
BEGIN
    CREATE TABLE employees.auth_exchange_code (
        code_hash     char(64)       NOT NULL,
        employee_id   nvarchar(25)   NOT NULL,
        email         nvarchar(320)  NOT NULL,
        created_at    datetime2(3)   NOT NULL
            CONSTRAINT DF_employees_auth_exchange_code_created
            DEFAULT (SYSUTCDATETIME()),
        expires_at    datetime2(3)   NOT NULL,
        used_at       datetime2(3)   NULL,

        CONSTRAINT PK_employees_auth_exchange_code PRIMARY KEY CLUSTERED (code_hash)
    );

    CREATE NONCLUSTERED INDEX IX_employees_auth_exchange_code_expires
        ON employees.auth_exchange_code (expires_at)
        WHERE used_at IS NULL;

    PRINT N'Created employees.auth_exchange_code.';
END
ELSE
    PRINT N'employees.auth_exchange_code already exists; skipping CREATE.';
GO

IF OBJECT_ID(N'employees.auth_sign_in', N'U') IS NULL
BEGIN
    CREATE TABLE employees.auth_sign_in (
        event_id      uniqueidentifier NOT NULL
            CONSTRAINT DF_employees_auth_sign_in_event_id DEFAULT (NEWID()),
        index_key     int IDENTITY(1, 1) NOT NULL,
        occurred_at   datetime2(3)   NOT NULL
            CONSTRAINT DF_employees_auth_sign_in_occurred
            DEFAULT (SYSUTCDATETIME()),
        outcome       nvarchar(32)   NOT NULL,
        failure_reason nvarchar(64)  NULL,
        email         nvarchar(320)  NULL,
        employee_id   nvarchar(25)   NULL,
        ip            nvarchar(80)   NULL,
        user_agent    nvarchar(512)  NULL,

        CONSTRAINT PK_employees_auth_sign_in PRIMARY KEY CLUSTERED (index_key),
        CONSTRAINT UQ_employees_auth_sign_in_event_id UNIQUE (event_id),
        CONSTRAINT CK_employees_auth_sign_in_outcome CHECK (
            outcome IN (N'success', N'failure')
        )
    );

    CREATE NONCLUSTERED INDEX IX_employees_auth_sign_in_occurred
        ON employees.auth_sign_in (occurred_at DESC);

    CREATE NONCLUSTERED INDEX IX_employees_auth_sign_in_email
        ON employees.auth_sign_in (email, occurred_at DESC);

    PRINT N'Created employees.auth_sign_in.';
END
ELSE
    PRINT N'employees.auth_sign_in already exists; skipping CREATE.';
GO
