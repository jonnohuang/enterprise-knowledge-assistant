# Server configuration security hardening

## Source lines 16 to 17

Operating system intrusions occur when unauthorized users log in to the operating system and gain access to sensitive resources.
Employ best practices with Open Liberty to harden your server configuration and container images against potential operating system attacks.

## Source lines 49 to 50

If you extend an Open Liberty image for use in production, opt for the leanest possible configuration by adding only tools and packages that are essential to your application.
Using a minimal image reduces the number of operating system vulnerabilities that you bundle with your application.

## Source lines 78 to 80

Generally, the last digit in the file permissions ends in `0` so that others don't have access to protected information.
By default, Open Liberty container images run with `USER 1001`, a non-root user, as part of group `0`.
This setting ensures that these images don't run as root by default.
