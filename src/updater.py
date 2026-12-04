import hashlib
import hmac
import logging
import os
import re
import subprocess
import tempfile
import requests

from src.version import APP_NAME, APP_VERSION, GITHUB_REPO

logger = logging.getLogger(__name__)

SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")


class UpdateError(Exception):
    """Error genérico durante la comprobación o descarga de una actualización."""


class ChecksumError(UpdateError):
    """Error lanzado cuando el checksum SHA-256 del instalador no coincide."""


def parse_version(version_str):
    """Convierte una cadena de versión ('v1.2.0', '1.2.1') en una tupla comparable de enteros."""
    if not version_str:
        return (0,)
    clean = str(version_str).strip().lstrip("vV")
    # Tomar solo la parte numérica principal antes de cualquier sufijo (-beta, +build)
    main_part = re.split(r"[-+]", clean, maxsplit=1)[0]
    nums = []
    for part in main_part.split("."):
        m = re.match(r"^(\d+)", part.strip())
        nums.append(int(m.group(1)) if m else 0)
    return tuple(nums) if nums else (0,)


def is_newer_version(latest_str, current_str):
    """Devuelve True si latest_str es estrictamente mayor que current_str."""
    a = parse_version(latest_str)
    b = parse_version(current_str)
    max_len = max(len(a), len(b))
    a_padded = a + (0,) * (max_len - len(a))
    b_padded = b + (0,) * (max_len - len(b))
    return a_padded > b_padded


def parse_sha256sums(content, target_filename):
    """
    Extrae el hash SHA-256 esperado para target_filename desde el contenido de SHA256SUMS.txt.
    Acepta formatos estándar:
      <64-hex>  MonitorDeArbitraje-Setup-1.2.0.exe
      <64-hex> *MonitorDeArbitraje-Setup-1.2.0.exe
    """
    if not content:
        return None

    target_lower = os.path.basename(target_filename).lower()
    single_hashes = []

    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split(None, 1)
        if not parts:
            continue
        candidate_hash = parts[0].strip()
        if not SHA256_RE.match(candidate_hash):
            continue

        if len(parts) == 1:
            single_hashes.append(candidate_hash.lower())
            continue

        filename = parts[1].strip().lstrip("*").strip()
        if os.path.basename(filename).lower() == target_lower:
            return candidate_hash.lower()

    # Fallback si el archivo contiene únicamente un hash sin nombre de archivo
    if len(single_hashes) == 1:
        return single_hashes[0]

    return None


def compute_file_sha256(file_path, chunk_size=65536):
    """Calcula el hash SHA-256 en minúsculas de un archivo local."""
    h = hashlib.sha256()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(chunk_size), b""):
            h.update(chunk)
    return h.hexdigest().lower()


class AppUpdater:
    def __init__(self, repo=GITHUB_REPO, current_version=APP_VERSION):
        self.repo = repo
        self.current_version = current_version
        self.session = requests.Session()
        self.session.headers.update({
            "Accept": "application/vnd.github+json",
            "User-Agent": f"{APP_NAME.replace(' ', '')}/{current_version}",
        })

    def check_for_updates(self, timeout=12):
        """
        Consulta la última release publicada en GitHub y devuelve un diccionario con la información
        de la actualización (instalador y archivo de checksum).
        """
        url = f"https://api.github.com/repos/{self.repo}/releases/latest"
        try:
            resp = self.session.get(url, timeout=timeout)
            if resp.status_code == 404:
                return {
                    "has_update": False,
                    "current_version": self.current_version,
                    "latest_version": self.current_version,
                    "release_notes": "",
                    "release_url": f"https://github.com/{self.repo}/releases",
                    "installer_name": None,
                    "installer_url": None,
                    "installer_size": 0,
                    "checksum_url": None,
                }
            resp.raise_for_status()
            data = resp.json()
        except requests.RequestException as e:
            raise UpdateError(f"No se pudo consultar GitHub Releases: {e}") from e
        except ValueError as e:
            raise UpdateError(f"Respuesta inválida de GitHub Releases: {e}") from e

        tag_name = data.get("tag_name") or ""
        latest_version = tag_name.lstrip("vV") or self.current_version
        assets = data.get("assets") or []

        installer_asset = None
        checksum_asset = None

        # Priorizar instalador (*Setup*.exe) sobre otros .exe
        for asset in assets:
            name = (asset.get("name") or "").lower()
            if name.endswith(".exe") and "setup" in name:
                installer_asset = asset
                break
        if installer_asset is None:
            for asset in assets:
                name = (asset.get("name") or "").lower()
                if name.endswith(".exe"):
                    installer_asset = asset
                    break

        for asset in assets:
            name = (asset.get("name") or "").lower()
            if name in ("sha256sums.txt", "sha256sums", "checksums.txt") or name.endswith(".sha256"):
                checksum_asset = asset
                break

        return {
            "has_update": is_newer_version(latest_version, self.current_version),
            "current_version": self.current_version,
            "latest_version": latest_version,
            "release_name": data.get("name") or f"v{latest_version}",
            "release_notes": (data.get("body") or "").strip(),
            "release_url": data.get("html_url") or f"https://github.com/{self.repo}/releases",
            "installer_name": installer_asset.get("name") if installer_asset else None,
            "installer_url": installer_asset.get("browser_download_url") if installer_asset else None,
            "installer_size": int(installer_asset.get("size") or 0) if installer_asset else 0,
            "checksum_url": checksum_asset.get("browser_download_url") if checksum_asset else None,
        }

    def fetch_expected_checksum(self, checksum_url, installer_name, timeout=15):
        """Descarga SHA256SUMS.txt y devuelve el hash SHA-256 esperado para el instalador."""
        if not checksum_url:
            raise UpdateError(
                "La release no incluye un archivo de checksum (SHA256SUMS.txt). "
                "Por seguridad, la actualización automática fue cancelada."
            )
        try:
            resp = self.session.get(checksum_url, timeout=timeout)
            resp.raise_for_status()
            expected = parse_sha256sums(resp.text, installer_name)
        except requests.RequestException as e:
            raise UpdateError(f"No se pudo descargar el checksum SHA-256: {e}") from e

        if not expected:
            raise UpdateError(
                f"No se encontró un hash SHA-256 válido para '{installer_name}' en SHA256SUMS.txt."
            )
        return expected

    def download_and_verify(self, update_info, progress_cb=None, status_cb=None):
        """
        Descarga el instalador en una carpeta temporal y verifica su integridad contra el SHA-256
        publicado en la release antes de permitir ejecutarlo.
        """
        installer_url = update_info.get("installer_url")
        installer_name = update_info.get("installer_name")
        checksum_url = update_info.get("checksum_url")

        if not installer_url or not installer_name:
            raise UpdateError("La release no contiene un instalador de Windows (.exe).")

        if status_cb:
            status_cb("Obteniendo checksum SHA-256 de la release...")
        expected_sha256 = self.fetch_expected_checksum(checksum_url, installer_name)

        update_dir = os.path.join(tempfile.gettempdir(), "MonitorDeArbitraje_Update")
        os.makedirs(update_dir, exist_ok=True)

        final_path = os.path.join(update_dir, os.path.basename(installer_name))
        part_path = final_path + ".part"

        if status_cb:
            status_cb(f"Descargando {installer_name}...")

        hasher = hashlib.sha256()
        downloaded = 0
        total = int(update_info.get("installer_size") or 0)

        try:
            with self.session.get(installer_url, stream=True, timeout=60) as resp:
                resp.raise_for_status()
                header_len = int(resp.headers.get("Content-Length") or 0)
                if header_len > 0:
                    total = header_len
                with open(part_path, "wb") as f:
                    for chunk in resp.iter_content(chunk_size=65536):
                        if not chunk:
                            continue
                        f.write(chunk)
                        hasher.update(chunk)
                        downloaded += len(chunk)
                        if progress_cb:
                            progress_cb(downloaded, total)
        except Exception as e:
            self._safe_remove(part_path)
            raise UpdateError(f"Error descargando el instalador: {e}") from e

        if status_cb:
            status_cb("Verificando integridad (SHA-256)...")

        actual_sha256 = hasher.hexdigest().lower()
        if not hmac.compare_digest(actual_sha256, expected_sha256.lower()):
            self._safe_remove(part_path)
            raise ChecksumError(
                "El checksum SHA-256 del instalador descargado NO coincide.\n"
                f"Esperado: {expected_sha256}\n"
                f"Obtenido: {actual_sha256}\n"
                "El archivo fue eliminado por seguridad."
            )

        if os.path.exists(final_path):
            self._safe_remove(final_path)
        os.replace(part_path, final_path)

        logger.info("Instalador verificado correctamente (%s): SHA-256=%s", final_path, actual_sha256)
        return final_path, actual_sha256

    def launch_installer(self, installer_path):
        """Ejecuta el instalador Inno Setup en modo silencioso con cierre y reinicio automático."""
        if not os.path.exists(installer_path):
            raise UpdateError("No se encontró el instalador descargado.")
        subprocess.Popen(
            [
                installer_path,
                "/SILENT",
                "/CLOSEAPPLICATIONS",
                "/RESTARTAPPLICATIONS",
            ],
            close_fds=True,
        )

    @staticmethod
    def _safe_remove(path):
        try:
            if os.path.exists(path):
                os.remove(path)
        except OSError:
            pass
