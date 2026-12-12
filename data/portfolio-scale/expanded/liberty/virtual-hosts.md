# Isolate incoming application requests with virtual hosts

## Source lines 15 to 15

A virtual host is a configuration entity that enables a single server to host multiple domain name and port configurations. You can configure virtual hosts on your Open Liberty server to isolate incoming application requests from each other and from administrative traffic, such as metrics and JMX communications.

## Source lines 17 to 18

For example, your company might maintain two applications on the same server, one for customers and another for employees. By using virtual hosts, you can specify different hostname and port number configurations for each application. You can also specify aliases for each host so that the customer application is accessed from  the `customer.example.com` URL and the employee application is accessed from the `employee.example.com` URL. Although the two applications run on the same server and share many of the same configuration resources, incoming requests for each application are isolated from the other.
Inbound requests that are associated with one virtual host cannot access applications that are associated with any other virtual host, even if those other virtual hosts share a physical machine.

## Source lines 20 to 20

You can also configure a dedicated virtual host for your application to keep incoming application requests isolated from administrative traffic, such as metrics and JMX communications, which are handled by <<#default,the default virtual host>>.
