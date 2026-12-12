# Validating server connections

## Source lines 15 to 15

Validating your server connections with REST endpoints is a simple way to test that your application can access databases and other sources of data. In Open Liberty, the features in your server configuration enable REST endpoints that you can use to view the server configuration and validate server connections to resources, such as databases.

## Source lines 48 to 48

To view your server configuration, specify the proper `config` REST endpoint URL. The `config` REST endpoint URL for any server configuration element is specified with the base URL, the REST endpoint path, the server configuration element name, and its unique ID (UID). In the following example, the `_configElementName_` variable specifies the server configuration element and the `_uid_` variable specifies the UID.

## Source lines 59 to 59

When you use the `config` REST endpoint URL to view your server configuration, you can use the generated output to specify the `validation` REST endpoint URL. The output from the `config` REST endpoint URL provides the input URL for the `validation` endpoint. When the `dataSource` element is specified in the `config` REST endpoint URL, this `validation` REST endpoint URL validates connections to resources that are configured with the `dataSource` element.  The value of the `id` attribute in the `dataSource` element is the UID that is specified in the `config` REST endpoint URL.
