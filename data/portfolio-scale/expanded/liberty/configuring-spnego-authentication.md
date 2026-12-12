# Configuring SPNEGO authentication

## Source lines 15 to 16

You can enable single sign-on (SSO) for HTTP requests by using Simple and Protected GSS-API Negotiation Mechanism (SPNEGO) web authentication.
With SPNEGO SSO, HTTP users log in only once to a Microsoft domain controller at their desktop.

## Source lines 18 to 20

SPNEGO enables users to log in to applications with their Microsoft Windows account login instead of using a separate account to log in to their Windows operating system.
You can also configure SPNEGO to work on Linux operating systems.
This task demonstrates how to configure an Open Liberty server to support SSO for HTTP requests with SPNEGO.

## Source lines 24 to 24

To enable SPNEGO, the clocks for the client, Active Directory server, and Open Liberty server must be synchronized within 5 minutes of each other.
