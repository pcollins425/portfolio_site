/*
  Durable queue for unresolved theme/software from planned OPEN poller ingest.
  Reviewed in Dashboard > Validation > Theme/Software.
  Idempotent.
*/
USE [dgs_application_db];
GO

IF OBJECT_ID(N'projects.catalog_resolve_candidate', N'U') IS NULL
BEGIN
    CREATE TABLE projects.catalog_resolve_candidate (
        id                      BIGINT IDENTITY(1, 1) NOT NULL,
        fingerprint             NVARCHAR(160) NOT NULL,
        kind                    NVARCHAR(32)  NOT NULL,
        status                  NVARCHAR(32)  NOT NULL
            CONSTRAINT DF_catalog_resolve_candidate_status DEFAULT (N'pending'),
        vendor_id               NVARCHAR(25)  NULL,
        theme_hint              NVARCHAR(255) NULL,
        theme_hint_normalized   NVARCHAR(255) NULL,
        proposed_theme_name     NVARCHAR(255) NULL,
        near_miss_theme_id      NVARCHAR(25)  NULL,
        near_miss_score         FLOAT         NULL,
        near_miss_json          NVARCHAR(MAX) NULL,
        media_hint              NVARCHAR(128) NULL,
        os_hint                 NVARCHAR(128) NULL,
        theme_id                NVARCHAR(25)  NULL,
        chosen_theme_id         NVARCHAR(25)  NULL,
        chosen_software_id      NVARCHAR(25)  NULL,
        ims_id                  NVARCHAR(25)  NULL,
        project_catalog_id      NVARCHAR(25)  NULL,
        source_path             NVARCHAR(1024) NULL,
        serials_json            NVARCHAR(MAX) NULL,
        note                    NVARCHAR(MAX) NULL,
        created_at              DATETIME2     NOT NULL
            CONSTRAINT DF_catalog_resolve_candidate_created DEFAULT (SYSUTCDATETIME()),
        created_by              NVARCHAR(128) NULL,
        resolved_at             DATETIME2     NULL,
        resolved_by             NVARCHAR(128) NULL,
        update_date             DATETIME2     NULL,
        update_by               NVARCHAR(128) NULL,
        CONSTRAINT PK_catalog_resolve_candidate PRIMARY KEY CLUSTERED (id),
        CONSTRAINT UQ_catalog_resolve_candidate_fp UNIQUE (fingerprint),
        CONSTRAINT CK_catalog_resolve_candidate_kind CHECK (
            kind IN (N'near_miss', N'new_candidate', N'software_missing')
        ),
        CONSTRAINT CK_catalog_resolve_candidate_status CHECK (
            status IN (N'pending', N'confirmed_alias', N'created', N'rejected')
        )
    );

    CREATE INDEX IX_catalog_resolve_candidate_status
        ON projects.catalog_resolve_candidate (status, kind, id DESC);

    PRINT N'Created projects.catalog_resolve_candidate';
END
ELSE
    PRINT N'projects.catalog_resolve_candidate already exists';
GO
