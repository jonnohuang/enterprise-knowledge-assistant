# RESTful Web Services integration with CDI

## Source lines 18 to 18

In Open Liberty, RESTful Web Services support is enabled by the feature:restfulWS[display=Jakarta RESTful Services feature]. This feature helps applications build and consume RESTful services. It also supports CDI-style beans as root resource classes, providers, and application subclasses. Providers and application subclasses must either be singleton classes or use the application scope.

## Source lines 40 to 40

The `@ApplicationScoped` annotation specifies that only one instance of this bean is used for the lifecycle of the application. Normally, RESTful Web Services resources are per-request, which means the RESTful Web Services engine creates a new instance of the class for each HTTP request. Per-request classes are beneficial in some cases but they are generally less efficient than per-application resources, in which the same instance is used for every HTTP request.

## Source lines 47 to 47

The scope of a bean defines the lifecycle of its instances. A bean lifecycle can be singleton, so that the same instance is used for every HTTP request, or per-request, so that a new instance is created for each HTTP request. Bean lifecycles can also be scoped to a particular session, or by conversation, which is defined by explicit developer-controlled boundaries for Jakarta Server Faces (JSF) applications.
