# Runnable JAR files

## Source lines 17 to 19

When a JAR file runs, it gets extracted to a temporary location and the server runs in the foreground.
By default, files are extracted to `wlpExtract/<jar file name>_nnnnnnnnnnnnnnnnnnn` in the user home directory.
You can control the output location by using the `WLP_JAR_EXTRACT_ROOT` or `WLP_JAR_EXTRACT_DIR` environment variables.

## Source lines 28 to 29

You can specify multiple variables with this format.
Variables that are specified on the command line override all other sources of variables and can't be changed after the server starts.

## Source lines 49 to 50

By default, server output is written to the extraction directory, which is deleted when the server stops.
If you want to save the output, specify a durable output location by using the `WLP_OUTPUT_DIR` environment variable before you start the server.
