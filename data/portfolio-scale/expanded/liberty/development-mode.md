# Dev mode

## Source lines 17 to 17

When you run Open Liberty in dev mode, you can rapidly code, deploy, test, and debug applications directly from your integrated development environment (IDE) or text editor. You can enable dev mode to work with either Maven or Gradle build automation tools.

## Source lines 46 to 46

When you <<#auto,turn on automatic feature generation>>, Liberty features that your application requires are automatically generated in your server configuration. New features, whether added manually or generated, are installed and enabled automatically. Automatic feature generation is turned off by default.

## Source lines 48 to 52

Some changes, such as adding certain configuration directories or files, do not take effect until you restart dev mode.
To enable these changes, restart dev mode when prompted.
To restart, first exit dev mode by pressing `CTRL+C`, or by typing `q` and pressing `Enter`.
Then, run the `mvn liberty:dev` command or the `gradle libertyDev` command to restart.
After the server restarts, the changes are detected, recompiled, and picked up by the running server.
