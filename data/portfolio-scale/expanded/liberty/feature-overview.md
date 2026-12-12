# Feature overview

## Source lines 18 to 19

Features are the discrete units of functionality by which you control the pieces of the runtime environment that are loaded into a particular server.
By adding or removing features from your server configuration, you can control what functions the server can perform.

## Source lines 51 to 51

Occasionally, Liberty features that are not listed in the `server.xml` file are enabled automatically by other features. To confirm whether a particular feature is enabled in a Liberty server, inspect the `CWWKF0012I` message in the `console.log`, `messages.log`, or `trace.log` from the Liberty server. This message provides a comprehensive list of all the features that are installed and running on the Liberty server.

## Source lines 60 to 60

A singleton feature is a feature for which you can configure only one version per server. Most Open Liberty features are singleton features. If your server configuration includes multiple versions of the same singleton feature, either in the `server.xml` file or through feature dependencies, an error occurs and neither version of that feature loads.
