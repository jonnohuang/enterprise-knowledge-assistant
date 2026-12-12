# Send and receive multipart/form-data parts in Jakarta Restful Web Services

## Source lines 10 to 10

You can send different types of file data in a single HTTP request by using the `multipart/form-data` content type. Jakarta RESTful Web Services (formerly JAX-RS) resources that run on Open Liberty can send and receive `multipart/form-data` parts to and from clients.

## Source lines 16 to 16

The `multipart/form-data` content type is often used for form data in web applications. This content type can send multiple attachments, which are called parts, as a multipart payload in a single HTTP request. For example, a form that you use to upload a resume PDF file, a photo, and text for your name and address might send this content as `multipart/form-data` parts. Jakarta Restful Web Services resources can implement the `multipart/form-data` content type to receive such form data from a client. They can also use this content type to send multipart payloads back to a client in response to an HTTP request.

## Source lines 20 to 20

You can send and receive `multipart/form-data` parts with Jakarta Restful Web Services resources by enabling the feature:restfulWS[display=Jakarta RESTful Web Services] feature and implementing the necessary code in your resource methods. However, you must also add a dependency to your Maven or Gradle project to make the required library available to your applications.
