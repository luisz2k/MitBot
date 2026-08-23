import importlib.util
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch


def load_bot_module():
    module_path = Path(__file__).resolve().parents[1] / "bot.py"
    spec = importlib.util.spec_from_file_location("mittybot_bot", module_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_bot_import_does_not_start_server():
    with patch("discord.ext.commands.Bot.run") as mock_run:
        load_bot_module()

    mock_run.assert_not_called()


def test_stop_terminates_process_tree(tmp_path):
    server_dir = tmp_path / "server"
    server_dir.mkdir()
    server_jar = server_dir / "server.jar"
    server_jar.write_text("fake-server")
    pid_file = server_dir / "minecraft-server.pid"
    pid_file.write_text("1234")

    fake_root = MagicMock()
    fake_root.is_running.return_value = True
    fake_root.name.return_value = "java.exe"
    fake_child = MagicMock()
    fake_root.children.return_value = [fake_child]

    with patch("minecraft.psutil.Process", return_value=fake_root):
        server = __import__("minecraft").MinecraftServer(
            server_path=str(server_jar),
            working_directory=str(server_dir),
            pid_file=str(pid_file),
        )
        with patch("minecraft.subprocess.run") as mock_run:
            result = server.stop()

    assert result is True
    fake_root.terminate.assert_called_once()
    fake_child.terminate.assert_called_once()
    mock_run.assert_not_called()


def test_start_uses_configured_memory_limit(tmp_path):
    server_dir = tmp_path / "server"
    server_dir.mkdir()
    server_jar = server_dir / "server.jar"
    server_jar.write_text("fake-server")

    with patch("minecraft.os.getenv", side_effect=lambda key, default=None: {"MINECRAFT_MEMORY": "2G"}.get(key, default)):
        server = __import__("minecraft").MinecraftServer(
            server_path=str(server_jar),
            working_directory=str(server_dir),
            pid_file=str(server_dir / "minecraft-server.pid"),
        )
        with patch("minecraft.subprocess.Popen") as mock_popen:
            mock_popen.return_value.pid = 555
            result = server.start()

    assert result is True
    args = mock_popen.call_args[0][0]
    assert "-Xms2G" in args
    assert "-Xmx2G" in args


def test_online_players_reads_java_status(tmp_path):
    server_dir = tmp_path / "server"
    server_dir.mkdir()
    server_jar = server_dir / "server.jar"
    server_jar.write_text("fake-server")
    pid_file = server_dir / "minecraft-server.pid"
    pid_file.write_text("1234")

    fake_process = MagicMock()
    fake_process.is_running.return_value = True
    fake_process.name.return_value = "java.exe"
    fake_status = MagicMock()
    fake_status.players.online = 2
    fake_status.players.sample = [
        SimpleNamespace(name="Alice"),
        SimpleNamespace(name="Bob"),
    ]

    with patch("minecraft.psutil.Process", return_value=fake_process), patch(
        "minecraft.JavaServer.lookup"
    ) as lookup:
        lookup.return_value.status.return_value = fake_status
        server = __import__("minecraft").MinecraftServer(
            server_path=str(server_jar),
            working_directory=str(server_dir),
            pid_file=str(pid_file),
            host="mc.example.com",
            port=25570,
        )

        online, names = server.online_players()

    assert online == 2
    assert names == ["Alice", "Bob"]
    lookup.assert_called_once_with("mc.example.com:25570")


def test_send_chat_uses_rcon(tmp_path):
    server_dir = tmp_path / "server"
    server_dir.mkdir()
    server_jar = server_dir / "server.jar"
    server_jar.write_text("fake-server")

    with patch("minecraft.MCRcon") as rcon_class:
        server = __import__("minecraft").MinecraftServer(
            server_path=str(server_jar),
            working_directory=str(server_dir),
            rcon_password="secret",
            rcon_port=25575,
        )

        server.send_chat("Alice: hello")

    rcon_class.assert_called_once_with("127.0.0.1", "secret", port=25575)
    rcon_class.return_value.__enter__.return_value.command.assert_called_once_with(
        "tellraw @a {\"text\":\"<Discord> Alice: hello\"}"
    )
