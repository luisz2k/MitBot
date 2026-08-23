# MittyBot

Messages in the channel configured by `DISCORD_MINECRAFT_CHAT_CHANNEL_ID` are
forwarded to Minecraft for members with the configured Discord role.

Enable RCON in the Minecraft server's `server.properties`:

```properties
enable-rcon=true
rcon.port=25575
rcon.password=change-this-password
```

Set the same password in `.env` as `MINECRAFT_RCON_PASSWORD`, set the channel
ID, and enable the **Message Content Intent** for the bot in the Discord
Developer Portal. Restart the bot after changing either configuration.
