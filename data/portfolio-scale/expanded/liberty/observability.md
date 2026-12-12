# Observability

## Source lines 16 to 16

Observability, the ability to understand the internal state of a system by examining its outputs, is a key aspect of maintaining high-performing, resilient microservices. When applications are observable, operations teams can quickly identify the root causes of bugs, bottlenecks, and other inefficiencies.

## Source lines 18 to 18

Open Liberty provides a robust framework for developing observable applications through health checks, metrics, logging, and tracing.

## Source lines 22 to 22

A health check is a special REST API implementation that validates the status of a microservice and its dependencies. Health checks help prevent downtime, reduce errors, and ensure system reliability. They monitor the availability and performance of individual services, detecting issues before they impact users. Health checks are an important tool for managing cloud native applications because they can communicate the status of an application container to the host cloud platform. Health checks report whether an application is running, ready, or has successfully started up. The cloud platform monitor service can then use this information to stop or restart certain containers to keep the system running efficiently.
