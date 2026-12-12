# Slow and hung request detection

## Source lines 9 to 10

When an application takes longer than expected to complete a request, the request might be logged as slow or hung.
The Request Timing feature automatically detects slow and hung requests and provides detailed information to help you find the root cause of the delay.

## Source lines 12 to 15

Enable the Request Timing feature to identify incoming requests that run longer than a slow request threshold.
The Request Timing feature documents slow and hung requests as they occur, so you don't need to re-create the problem to collect more data.
In addition to the global settings for slow and hung request thresholds, you can set thresholds for specific servlets or JDBC requests.
For more information and configuration examples, see the feature:requestTiming[display=Request Timing] feature.

## Source lines 23 to 25

When a request runs longer than the slow request threshold, the Request Timing feature generates a warning message in the messages log file.
The message includes details about the request and the events that made up the request.
The default threshold value is 10 seconds.
