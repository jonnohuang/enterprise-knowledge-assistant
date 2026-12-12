# Define custom MicroProfile Telemetry metrics

## Source lines 15 to 15

When you enable MicroProfile Telemetry 2.0 or later, Open Liberty automatically collects and exports a default set of metrics. Additionally, you can use the OpenTelemetry API to define custom metrics in your application code, if needed.

## Source lines 47 to 47

In this example, `Meter` is used to define an instrument, in this case a Counter. Application code then can record measurement values along with other attributes. Measurement aggregations are computed separately for each unique combination of attributes.
