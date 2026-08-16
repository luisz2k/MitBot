import os

import discord
from discord import app_commands
from discord.ext import commands
from dotenv import load_dotenv

from minecraft import MinecraftServer


load_dotenv()


def get_config() -> tuple[str, int, str | None]:
    token = os.getenv("DISCORD_TOKEN")
    guild_id = os.getenv("DISCORD_GUILD_ID")
    server_path = os.getenv("MINECRAFT_SERVER_PATH")
    server_dir = os.getenv("MINECRAFT_SERVER_DIR")

    if not token:
        raise RuntimeError("DISCORD_TOKEN is not set.")
    if not guild_id:
        raise RuntimeError("DISCORD_GUILD_ID is not set.")

    return token, int(guild_id), server_path or server_dir


class MinecraftCommands(app_commands.Group):
    def __init__(self, minecraft_server: MinecraftServer):
        self.minecraft_server = minecraft_server
        super().__init__(
            name="minecraft",
            description="Control the Minecraft server",
        )

    @app_commands.command(
        name="start",
        description="Start the Minecraft server",
    )
    async def start(self, interaction: discord.Interaction):
        await interaction.response.defer()

        try:
            started = self.minecraft_server.start()
            if started:
                message = "🟢 Minecraft server is starting."
            else:
                message = "🟢 Minecraft server is already running."

            await interaction.followup.send(message)
        except RuntimeError as exc:
            await interaction.followup.send(
                f"❌ Failed to start the server: {exc}",
                ephemeral=True,
            )

    @app_commands.command(
        name="stop",
        description="Stop the Minecraft server",
    )
    async def stop(self, interaction: discord.Interaction):
        await interaction.response.defer()

        try:
            stopped = self.minecraft_server.stop()
            if stopped:
                message = "🔴 Minecraft server is stopping."
            else:
                message = "🔴 Minecraft server is already stopped."

            await interaction.followup.send(message)
        except RuntimeError as exc:
            await interaction.followup.send(
                f"❌ Failed to stop the server: {exc}",
                ephemeral=True,
            )

    @app_commands.command(
        name="status",
        description="Check the Minecraft server status",
    )
    async def status(self, interaction: discord.Interaction):
        try:
            server_status = self.minecraft_server.status()
            await interaction.response.send_message(
                f"Minecraft server status: **{server_status}**"
            )
        except RuntimeError as exc:
            await interaction.response.send_message(
                f"❌ Couldn't get server status: {exc}",
                ephemeral=True,
            )


class MinecraftBot(commands.Bot):
    def __init__(self, guild_id: int, minecraft_server: MinecraftServer):
        intents = discord.Intents.default()
        self.guild_id = guild_id
        self.minecraft_server = minecraft_server

        super().__init__(
            command_prefix=commands.when_mentioned,
            intents=intents,
        )

    async def setup_hook(self):
        guild = discord.Object(id=self.guild_id)
        self.tree.add_command(
            MinecraftCommands(self.minecraft_server),
            guild=guild,
        )
        await self.tree.sync(guild=guild)
        print(f"Commands synced to guild {self.guild_id}")


def main():
    token, guild_id, server_path = get_config()
    minecraft_server = MinecraftServer(server_path=server_path)
    bot = MinecraftBot(guild_id, minecraft_server)

    @bot.event
    async def on_ready():
        print(f"Logged in as {bot.user}")

    bot.run(token)


if __name__ == "__main__":
    main()