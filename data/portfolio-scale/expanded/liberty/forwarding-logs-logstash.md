# Forwarding logs to Logstash with Logstash Collector

## Source lines 15 to 16

You can collect logs from your Open Liberty server and display them in a dashboard for analysis and troubleshooting purposes.
The Logstash Collector feature collects logs from Open Liberty and sends them to a remote Logstash server, where they can be managed and visualized by products such as Elasticsearch and Kibana.

## Source lines 22 to 22

If your Open Liberty server is deployed in a managed environment, such as a Kubernetes cluster, your logs are typically aggregated by agents in that environment. In this case, you do not need to use the Logstash Collector feature.

## Source lines 26 to 26

If you can't install Filebeat on the same host as your Open Liberty server, you can use the Open Liberty feature:logstashCollector[display=Logstash collector] feature to forward your logs to Logstash. This feature collects log data at run time and sends it to a Logstash server.
