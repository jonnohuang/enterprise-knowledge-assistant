# Application bindings

## Source lines 16 to 16

You can use application bindings and extensions to define application resources and control various application behaviors. Application bindings can apply to enterprise applications, web applications, or EJB applications.

## Source lines 18 to 18

All enterprise bean (EJB) references and resource references that are defined in the application must be bound to the actual enterprise beans or resources that are defined in the application server. Traditionally, these bindings and extensions are specified in XML files inside the application archive. For example, web application bindings can be defined in the `ibm-web-bnd.xml` file. In Open Liberty, you can also specify bindings and extensions as part of the application configuration in the `server.xml` file.

## Source lines 20 to 20

Open Liberty does not use some elements that are specified in the bindings and extensions files. For example, in the web application extensions, the value of the `reload interval` attribute is ignored because in Open Liberty reload behavior is controlled by the `applicationMonitor` configuration. However, no errors result from specifying these elements in the `server.xml` configuration.
