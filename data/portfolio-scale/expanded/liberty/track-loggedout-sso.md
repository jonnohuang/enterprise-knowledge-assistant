# Track logged-out SSO cookies

## Source lines 16 to 16

If a single sign-on (SSO) cookie for a logged-out user is persisted and presented to the server again, it is validated based on the expiration time and the LTPA encryption keys. However, you can configure the server to track logged-out SSO cookies so that if they are presented again, the user must authenticate again.

## Source lines 18 to 18

When a user is logged out by either programmatic or form logout, the cookie that is used for SSO is removed from the local authentication cache and the session is invalidated. However, if that cookie is persisted and presented to the server again, it is validated based on the expiration time and the LTPA encryption keys. To secure protected resources, you can configure the server to track logged-out LTPA cookies so that they require reauthentication. You can also configure a distributed logged-out cookie cache to ensure that LTPA and JWT cookies that are logged off in one server cannot be reused on another server after the logout.

## Source lines 22 to 22

To configure this option, both the feature:appSecurity[display=Application Security(Jakarta Security)] and feature:servlet[display=Jakarta Servlet] features must be enabled. The Application Security feature version 3.0 and later enables the Jakarta Servlet feature by default.
