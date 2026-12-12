# Audit logs

## Source lines 15 to 15

Audit logs record events that help you analyze the server runtime environment and applications. You can use audit logs to confirm the effectiveness of the existing environment configuration and identify areas where improvement to the configuration might be needed.

## Source lines 17 to 17

A runtime environment provides a state that contains the resources that are needed to support the processes that help to run an application. The data that applications generate in the server runtime environment is transmitted by the <<Audit file handler, audit file handler>> and stored in audit logs. Audit logs provide a record of what action was conducted on the environment, when the action was conducted, why the action was conducted, and who is responsible for the action. All relevant data that is associated with the action is included in the <<Audit events, audit event>>. You can report and track the audit events to ensure the integrity of your configured environment. The <<Audit outcomes,audit outcome>> helps to determine the status of the audit event after the associated actions are completed.

## Source lines 61 to 61

An audit file handler emits audit data to an on-premises `audit.log` file. By default, the audit file handler writes audit records to an audit log file until the file reaches 20 MB. The audit log file is then archived and a new audit log file is started. The maximum number of archived audit log files, by default, is 100 after which the oldest archived log file is overwritten. To configure the audit file handler, you can configure the `auditFileHandler` element in the `server.xml` file. For more information, see the feature:audit[display=Audit] feature. The audit file handler can be customized by specifying any of the config attributes, along with the `auditFileHandler` element. For more information, see config:auditFileHandler[Default Audit File Handler].
