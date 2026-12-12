# Authentication filters

## Source lines 16 to 16

An authentication filter specifies how a request for application resources is authenticated. You can set authentication filters to secure different types of HTTP servlet requests with different authentication mechanisms, such as SPNEGO or JSON Web Tokens.

## Source lines 18 to 18

Authentication mechanisms in Open Liberty are managed by the server configuration. In an application where different kinds of protected resources require different authentication mechanisms, authentication filters can control how authentication is managed for each resource. You can configure authentication filters in your `server.xml` file to look for different characteristics of a request, such as URL pattern, IP address, domain name, browser type, and more.

## Source lines 20 to 20

For example, in a banking application, resources for customers might be accessible through social media login while resources for administrators are secured by SPNEGO. In that case, you can configure an authentication filter to secure requests that contain the `/mywebapp` URL pattern with social media login. You can set another authentication filter to secure requests that contain the `/EmployeeRoleServlet` URL pattern with SPNEGO.
