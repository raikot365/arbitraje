import json
import os
import sys
import logging

logger = logging.getLogger(__name__)


def get_data_dir():
    """
    Devuelve el directorio persistente de datos del usuario:
    - Ejecutable instalado (frozen): %APPDATA%\\MonitorDeArbitraje (evita PermissionError en Program Files y conserva config al actualizar)
    - Modo desarrollo: raíz del proyecto
    """
    if getattr(sys, "frozen", False):
        appdata = os.getenv("APPDATA") or os.path.expanduser("~")
        data_dir = os.path.join(appdata, "MonitorDeArbitraje")
        os.makedirs(data_dir, exist_ok=True)
        return data_dir
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


BASE_DIR = get_data_dir()
CONFIG_FILE = os.path.join(BASE_DIR, "config.json")

def load_settings():
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            logger.error(f"Error loading config.json: {e}")
    return {}

def save_settings(data):
    try:
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=4)
    except Exception as e:
        logger.error(f"Error saving config.json: {e}")

