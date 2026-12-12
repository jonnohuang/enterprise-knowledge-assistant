# Manage Open Liberty with Admin Center

## Source lines 15 to 15

The Admin Center is a web-based graphical user interface (GUI) for Open Liberty servers. You can use the Admin Center to manage your server configuration, OpenID Connect permissions, and Java batch jobs.

## Source lines 59 to 59

Before you access the Admin Center GUI, make sure that your server is running. In a web browser, go to the Admin Center login page at the following URL.

## Source lines 63 to 64

For the `host_name` value, specify the IP address or domain name server (DNS) hostname of the computer that the Open Liberty server runs on. If the browser is running on the same computer as the server, you can specify `localhost` as the hostname.
For the `port_number` value, specify the `httpsPort` value from the `httpEndpoint` element in your `server.xml` file.
