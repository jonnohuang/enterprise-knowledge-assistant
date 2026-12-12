# Single sign-on (SSO)

## Source lines 13 to 13

Single sign-on (SSO) enables users to sign in to applications by using one account instead of creating an account specifically for each application. By configuring SSO for your applications, you can simplify the registrations and logins for your users.

## Source lines 15 to 15

When SSO is enabled, the user's authentication data is transferred among applications with secure tokens. For example, when a user signs in to an SSO enabled service, the service creates a token that identifies the verified user. This token is then passed to any application that the user accesses after the application verifies the user's identity with the service, which results in a successful login.

## Source lines 19 to 19

Open Liberty supports several commonly used methods of implementing SSO in applications. The method that you use depends on the needs of your organization.
