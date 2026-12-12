# IBM MQ container readiness and Prometheus metrics

## Startup and readiness

The IBM MQ container startup process signals that configuration has completed by writing a marker under `/run/runmqserver`. At that point `chkmqready` can proceed with the queue manager readiness check.

## Queue manager metrics

When enabled, Prometheus metrics for the queue manager are exposed at `/metrics` on port 9157. The container's metrics collector uses MQ topics to discover metric definitions and exposes collected values as Prometheus gauges.
