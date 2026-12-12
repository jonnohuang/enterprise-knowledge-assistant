# Security vulnerability (CVE) list

## Source lines 17 to 17

The following table lists the CVEs that affect Open Liberty, ordered by the release in which they were fixed. The table also includes the Liberty features that are affected by each CVE. You can determine whether your Liberty configuration might be affected by a CVE by reviewing the features that are installed and running on your server. Occasionally, Liberty features that are not specified in the `server.xml` file are enabled automatically by other features. To confirm whether a particular feature is enabled in a Liberty server, inspect the `CWWKF0012I` message in the `console.log`, `messages.log`, or `trace.log` files from the Liberty server. This message provides a comprehensive list of all the features that are installed and running on the Liberty server.

## Source lines 24 to 24

The `CWWKF0012I` message uses the word "installed", but it lists features that are both installed and running on the Liberty server.
