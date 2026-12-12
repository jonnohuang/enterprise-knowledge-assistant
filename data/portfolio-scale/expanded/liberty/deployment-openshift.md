# Deployment on Red Hat OpenShift

## Source lines 18 to 19

Red Hat OpenShift is a Kubernetes-based container application platform that you can use to build, containerize, and deploy your applications so that they are highly available and scalable.
You can also use the Open Liberty Operator to simplify deploying and managing your applications in the cloud.

## Source lines 37 to 40

With the Open Liberty Operator, you can make applications highly available by configuring horizontal auto-scaling, which creates or deletes application instances based on resource availability and consumption.
The Operator also helps manage application deployments.
For example, after you upload a new container tag for a new version of an application, update the `applicationImage` field in the Operator deployment file with the new container tag.
Then, the Operator updates the application on a rolling basis.
