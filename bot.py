import asyncio
import os

import discord
from discord import app_commands
from discord.ext import commands
from dotenv import load_dotenv

from minecraft import MinecraftServer


load_dotenv()


def get_config() -> tuple[str, int, str | None, int, int, str | None, int]:
    token = os.getenv("DISCORD_TOKEN")
    guild_id = os.getenv("DISCORD_GUILD_ID")
    server_path = os.getenv("MINECRAFT_SERVER_PATH")
    server_dir = os.getenv("MINECRAFT_SERVER_DIR")
    allowed_role_id = os.getenv("DISCORD_ALLOWED_ROLE_ID", "0")
    chat_channel_id = os.getenv("DISCORD_MINECRAFT_CHAT_CHANNEL_ID", "0")
    rcon_password = os.getenv("MINECRAFT_RCON_PASSWORD")
    rcon_port = os.getenv("MINECRAFT_RCON_PORT", "25575")

    if not token:
        raise RuntimeError("DISCORD_TOKEN is not set.")
    if not guild_id:
        raise RuntimeError("DISCORD_GUILD_ID is not set.")

    return (
        token,
        int(guild_id),
        server_path or server_dir,
        int(allowed_role_id),
        int(chat_channel_id),
        rcon_password,
        int(rcon_port),
    )


def user_has_required_role(interaction: discord.Interaction, allowed_role_id: int) -> bool:
    if allowed_role_id == 0:
        return True
    if interaction.guild is None:
        return False

    member = interaction.user
    return member_has_required_role(member, interaction.guild, allowed_role_id)


def member_has_required_role(member: discord.Member, guild: discord.Guild, allowed_role_id: int) -> bool:
    if allowed_role_id == 0:
        return True
    if not isinstance(member, discord.Member):
        return False

    if member.guild_permissions.administrator or member.id == guild.owner_id:
        return True

    allowed_role = guild.get_role(allowed_role_id)
    if allowed_role is None:
        return False

    return allowed_role in member.roles


class MinecraftCommands(app_commands.Group):
    def __init__(self, minecraft_server: MinecraftServer, allowed_role_id: int):
        self.minecraft_server = minecraft_server
        self.allowed_role_id = allowed_role_id
        super().__init__(
            name="minecraft",
            description="Control the Minecraft server",
        )

    def _check_role(self, interaction: discord.Interaction) -> bool:
        return user_has_required_role(interaction, self.allowed_role_id)

    @app_commands.command(
        name="start",
        description="Start the Minecraft server",
    )
    async def start(self, interaction: discord.Interaction):
        if not self._check_role(interaction):
            await interaction.response.send_message(
                "You do not have permission to use this command.",
                ephemeral=True,
            )
            return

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
        if not self._check_role(interaction):
            await interaction.response.send_message(
                "You do not have permission to use this command.",
                ephemeral=True,
            )
            return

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
        if not self._check_role(interaction):
            await interaction.response.send_message(
                "You do not have permission to use this command.",
                ephemeral=True,
            )
            return

        try:
            server_status = self.minecraft_server.status()
            public_ip = await asyncio.to_thread(self.minecraft_server.get_public_ip)
            player_message = "Players online: 0"
            if server_status == "running":
                online, names = self.minecraft_server.online_players()
                player_message = f"Players online: {online}"
                if names:
                    player_message += f" ({', '.join(names)})"

            address_line = f"Server address: {public_ip}:{self.minecraft_server.port}\n" if public_ip else ""
            await interaction.response.send_message(
                f"Minecraft server status: **{server_status}**\n{address_line}{player_message}"
            )
        except RuntimeError as exc:
            await interaction.response.send_message(
                f"❌ Couldn't get server status: {exc}",
                ephemeral=True,
            )

    @app_commands.command(
        name="ip",
        description="Get the Minecraft server's public IP address",
    )
    async def ip(self, interaction: discord.Interaction):
        if not self._check_role(interaction):
            await interaction.response.send_message(
                "You do not have permission to use this command.",
                ephemeral=True,
            )
            return

        await interaction.response.defer()
        public_ip = await asyncio.to_thread(self.minecraft_server.get_public_ip, True)
        if public_ip:
            await interaction.followup.send(f"Server address: {public_ip}:{self.minecraft_server.port}")
        else:
            await interaction.followup.send("❌ Couldn't determine the public IP address.", ephemeral=True)


class MinecraftBot(commands.Bot):
    def __init__(self, guild_id: int, minecraft_server: MinecraftServer, allowed_role_id: int, chat_channel_id: int):
        intents = discord.Intents.default()
        intents.message_content = True
        self.guild_id = guild_id
        self.minecraft_server = minecraft_server
        self.allowed_role_id = allowed_role_id
        self.chat_channel_id = chat_channel_id

        super().__init__(
            command_prefix=commands.when_mentioned,
            intents=intents,
        )

    async def setup_hook(self):
        guild = discord.Object(id=self.guild_id)
        self.tree.add_command(
            MinecraftCommands(self.minecraft_server, self.allowed_role_id),
            guild=guild,
        )
        await self.tree.sync(guild=guild)
        print(f"Commands synced to guild {self.guild_id}")

    async def on_message(self, message: discord.Message):
        if message.author.bot or self.chat_channel_id == 0:
            return
        if message.channel.id != self.chat_channel_id:
            return
        if not isinstance(message.author, discord.Member) or message.guild is None:
            return
        if not member_has_required_role(message.author, message.guild, self.allowed_role_id):
            return

        try:
            await asyncio.to_thread(
                self.minecraft_server.send_chat,
                f"{message.author.display_name}: {message.content}",
            )
        except RuntimeError as exc:
            await message.channel.send(f"Could not send message to Minecraft: {exc}")


def main():
    token, guild_id, server_path, allowed_role_id, chat_channel_id, rcon_password, rcon_port = get_config()
    minecraft_server = MinecraftServer(
        server_path=server_path,
        rcon_password=rcon_password,
        rcon_port=rcon_port,
    )
    bot = MinecraftBot(guild_id, minecraft_server, allowed_role_id, chat_channel_id)

    @bot.event
    async def on_ready():
        print(f"Logged in as {bot.user}")

    bot.run(token)


if __name__ == "__main__":
    main()