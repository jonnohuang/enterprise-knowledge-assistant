# Running an Open Liberty server as a Windows service

## Source lines 16 to 16

You can register an Open Liberty server as a service when you run on Windows. Registering the server as a service enables the Open Liberty server to start automatically when Windows starts.

## Source lines 54 to 54

When you install a fix pack, it is common to install it in a parallel installation directory. If you follow this practice, unregister the Open Liberty server that uses the old fix pack, install the new fix pack, and register the server as a Windows service again.
