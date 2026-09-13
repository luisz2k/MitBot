import json
import os
import signal
import subprocess
import urllib.request
from pathlib import Path

from mcrcon import MCRcon
import psutil
from mcstatus import JavaServer

PUBLIC_IP_SERVICES = (
    "https://api.ipify.org",
    "https://checkip.amazonaws.com",
    "https://ipv4.icanhazip.com",
)


class MinecraftServer:
    def __init__(
        self,
        server_path: str | None = None,
        working_directory: str | None = None,
        pid_file: str | None = None,
        memory: str | None = None,
        host: str | None = None,
        port: int | None = None,
        rcon_password: str | None = None,
        rcon_port: int | None = None,
    ):
        self.server_path = server_path or os.getenv("MINECRAFT_SERVER_PATH")
        self.working_directory = working_directory or os.getenv("MINECRAFT_SERVER_DIR")
        self.pid_file = Path(pid_file or os.getenv("MINECRAFT_PID_FILE", self._default_pid_file()))
        self.memory = memory or os.getenv("MINECRAFT_MEMORY", "4G")
        self.host = host or os.getenv("MINECRAFT_HOST", "127.0.0.1")
        self.port = port or int(os.getenv("MINECRAFT_PORT", "25565"))
        self.rcon_password = rcon_password or os.getenv("MINECRAFT_RCON_PASSWORD")
        self.rcon_port = rcon_port or int(os.getenv("MINECRAFT_RCON_PORT", "25575"))
        self._public_ip: str | None = None

        if not self.server_path:
            if self.working_directory:
                self.server_path = str(Path(self.working_directory) / "server.jar")
            else:
                raise RuntimeError(
                    "Set MINECRAFT_SERVER_PATH or MINECRAFT_SERVER_DIR before starting the bot."
                )

        self.server_path = str(Path(self.server_path).expanduser())
        if self.working_directory:
            self.working_directory = str(Path(self.working_directory).expanduser())
        else:
            self.working_directory = str(Path(self.server_path).parent)

        self._ensure_server_exists()

    def _default_pid_file(self) -> str:
        base_dir = self.working_directory or os.getcwd()
        return str(Path(base_dir) / "minecraft-server.pid")

    def get_public_ip(self, force_refresh: bool = False) -> str | None:
        if not force_refresh and self._public_ip:
            return self._public_ip

        for url in PUBLIC_IP_SERVICES:
            try:
                with urllib.request.urlopen(url, timeout=5) as response:
                    ip = response.read().decode("utf-8").strip()
                    if ip:
                        self._public_ip = ip
                        return self._public_ip
            except Exception:
                continue

        return self._public_ip

    def _ensure_server_exists(self):
        if not Path(self.server_path).is_file():
            raise RuntimeError(
                f"Minecraft server jar not found at '{self.server_path}'."
            )

    def _is_running(self) -> bool:
        pid = self._read_pid()
        if pid is None:
            return False

        try:
            process = psutil.Process(pid)
            return process.is_running() and "java" in process.name().lower()
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            self._clear_pid()
            return False

    def _read_pid(self) -> int | None:
        if not self.pid_file.exists():
            return None

        try:
            return int(self.pid_file.read_text(encoding="utf-8").strip())
        except ValueError:
            self._clear_pid()
            return None

    def _write_pid(self, pid: int):
        self.pid_file.parent.mkdir(parents=True, exist_ok=True)
        self.pid_file.write_text(str(pid), encoding="utf-8")

    def _clear_pid(self):
        if self.pid_file.exists():
            try:
                self.pid_file.unlink()
            except OSError:
                pass

    def status(self) -> str:
        return "running" if self._is_running() else "stopped"

    def online_players(self) -> tuple[int, list[str]]:
        if not self._is_running():
            return 0, []

        try:
            server = JavaServer.lookup(f"{self.host}:{self.port}")
            status = server.status()
        except Exception as exc:
            raise RuntimeError(
                f"Could not query Minecraft player status: {exc}"
            ) from exc

        names = [player.name for player in (status.players.sample or [])]
        return status.players.online, names

    def send_chat(self, message: str):
        if not self.rcon_password:
            raise RuntimeError("MINECRAFT_RCON_PASSWORD is not set.")

        tellraw_message = json.dumps(
            {"text": f"<Discord> {message}"},
            ensure_ascii=True,
            separators=(",", ":"),
        )
        try:
            with MCRcon(self.host, self.rcon_password, port=self.rcon_port) as rcon:
                rcon.command(f"tellraw @a {tellraw_message}")
        except ConnectionRefusedError as exc:
            raise RuntimeError(
                f"Minecraft RCON is not accepting connections at "
                f"{self.host}:{self.rcon_port}. Confirm enable-rcon=true and "
                "fully restart Minecraft after changing server.properties."
            ) from exc
        except Exception as exc:
            raise RuntimeError(
                f"Could not send chat to Minecraft: {exc}"
            ) from exc

    def start(self) -> bool:
        if self._is_running():
            return False

        memory_value = self.memory.strip().upper()
        if not memory_value.endswith("G") and not memory_value.endswith("M"):
            memory_value = f"{memory_value}G"

        xmx = f"-Xmx{memory_value}"
        xms = f"-Xms{memory_value}"
        command = ["java", xms, xmx, "-jar", self.server_path, "nogui"]
        process = subprocess.Popen(
            command,
            cwd=self.working_directory,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
        )
        self._write_pid(process.pid)
        return True

    def stop(self) -> bool:
        if not self._is_running():
            return False

        pid = self._read_pid()
        if pid is None:
            return False

        try:
            process = psutil.Process(pid)
            for child in process.children(recursive=True):
                try:
                    child.terminate()
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass

            process.terminate()

            _, alive = psutil.wait_procs(
                [process, *process.children(recursive=True)],
                timeout=10,
                callback=lambda p: None,
            )
            for lingering in alive:
                try:
                    lingering.kill()
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass
        except (psutil.NoSuchProcess, psutil.AccessDenied, OSError):
            pass
        finally:
            self._clear_pid()

        return True

    def restart(self):
        self.stop()
        self.start()
        return self.status()