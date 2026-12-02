/*
  Seed dgs_theme_software_queue for Paul + Barry (Validation Theme/Software).
  Re-login required after apply.
*/
USE [dgs_application_db];
GO

DECLARE @token NVARCHAR(80) = N'dgs_theme_software_queue: UPDATES_ONLY';
DECLARE @ref NVARCHAR(25);
DECLARE @blob NVARCHAR(MAX);

DECLARE refs CURSOR LOCAL FAST_FORWARD FOR
    SELECT er.reference_key
    FROM employees.employee_roles er
    WHERE er.active = 1
      AND (
            er.reference_key IN (N'EMP-000040', N'EMP-000068')
         OR LOWER(er.email) IN (
                N'paulc@dynamicgamingsolutions.com',
                N'barryd@dynamicgamingsolutions.com'
            )
          );

OPEN refs;
FETCH NEXT FROM refs INTO @ref;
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
                THEN er.override_permissions
            WHEN er.override_permissions IS NULL OR LTRIM(RTRIM(er.override_permissions)) = N''
                THEN r.permissions
            ELSE LTRIM(RTRIM(r.permissions)) + N', ' + er.override_permissions
        END,
        er.update_date = GETDATE(),
        er.update_by = N'dgs_theme_software_queue seed'
    FROM employees.employee_roles er
    LEFT JOIN employees.roles r ON r.reference_key = er.role_id
    WHERE er.reference_key = @ref;

    FETCH NEXT FROM refs INTO @ref;
END
CLOSE refs;
DEALLOCATE refs;
GO

SELECT reference_key, name, email,
       CASE WHEN combined_permissions LIKE N'%dgs_theme_software_queue:%' THEN 1 ELSE 0 END AS has_area
FROM employees.employee_roles
WHERE reference_key IN (N'EMP-000040', N'EMP-000068');
GO
