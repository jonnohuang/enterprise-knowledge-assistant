# Log management

## Source lines 15 to 15

Logs are a record of events that occur during the operation of your servers. You can use logs to diagnose problems and understand the behavior of applications.

## Source lines 34 to 34

You can aggregate logs from all servers with log analysis tools so that the logs can be easily searched and analyzed. When logs are aggregated, you can use log analysis tools to determine which events occur in proximity to each other, which servers encounter the same problems, and when problems first occur.

## Source lines 38 to 38

Although you can configure log aggregation and analysis tools to understand different log file formats, a simpler method is to emit all logs from Open Liberty servers in JSON format. As JSON is a self-describing format, log analysis tools are typically able to consume JSON logs without the need for format-specific parsing instructions. Open Liberty can format its message log and console output in JSON format.
