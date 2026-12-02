/*
  Seed Validation > Theme/Software queue permission (dgs_theme_software_queue).
  Paul: ALL_CHANGES. Barry: UPDATES_ONLY (resolve).
  Additive -- does not wipe other overrides. Re-login required.
*/
USE [dgs_application_db];
GO

DECLARE @ref NVARCHAR(25);
DECLARE @blob NVARCHAR(MAX);
DECLARE @token NVARCHAR(80);
DECLARE @tokens TABLE (token NVARCHAR(80), email NVARCHAR(256), emp NVARCHAR(25));

INSERT INTO @tokens (token, email, emp) VALUES
    (N'dgs_theme_software_queue: ALL_CHANGES', N'paulc@dynamicgamingsolutions.com', N'EMP-000040'),
    (N'dgs_theme_software_queue: UPDATES_ONLY', N'barryd@dynamicgamingsolutions.com', N'EMP-000068');

DECLARE tok CURSOR LOCAL FAST_FORWARD FOR
    SELECT t.token, er.reference_key
    FROM @tokens t
    INNER JOIN employees.employee_roles er
        ON er.active = 1
       AND (
            LOWER(er.email) = t.email
            OR er.reference_key = t.emp
          );

OPEN tok;
FETCH NEXT FROM tok INTO @token, @ref;
WHILE @@FETCH_STATUS = 0
BEGIN
    SELECT @blob = override_permissions
    FROM employees.employee_roles
    WHERE reference_key = @ref;

    IF @blob IS NULL OR CHARINDEX(N'dgs_theme_software_queue:', ISNULL(@blob, N'')) = 0
    BEGIN
        UPDATE employees.employee_roles
        SET
            override_permissions = CASE
                WHEN override_permissions IS NULL OR LTRIM(RTRIM(override_permissions)) = N''
                    THEN @token
                ELSE LTRIM(RTRIM(override_permissions)) + N', ' + @token
            END,
            update_date = GETDATE(),
            update_by = N'dgs_theme_software_queue seed'
        WHERE reference_key = @ref;
    END

    UPDATE er
    SET
        er.combined_permissions = CASE
            WHEN r.permissions IS NULL OR LTRIM(RTRIM(r.permissions)) = N''
                THEN LTRIM(RTRIM(ISNULL(er.override_permissions, N'')))
            WHEN er.override_permissions IS NULL OR LTRIM(RTRIM(er.override_permissions)) = N''
                THEN LTRIM(RTRIM(r.permissions))
            ELSE LTRIM(RTRIM(r.permissions)) + N', ' + LTRIM(RTRIM(er.override_permissions))
        END,
        er.update_date = GETDATE(),
        er.update_by = N'dgs_theme_software_queue seed (combined)'
    FROM employees.employee_roles er
    LEFT JOIN employees.roles r ON r.reference_key = er.role_id
    WHERE er.reference_key = @ref;

    FETCH NEXT FROM tok INTO @token, @ref;
END
CLOSE tok;
DEALLOCATE tok;
GO
