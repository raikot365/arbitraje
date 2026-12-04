import sys
import os
import ctypes
import logging
import customtkinter as ctk

if getattr(sys, "frozen", False):
    APP_DIR = os.path.dirname(sys.executable)
    DATA_DIR = os.path.join(os.getenv("APPDATA") or os.path.expanduser("~"), "MonitorDeArbitraje")
    os.makedirs(DATA_DIR, exist_ok=True)
else:
    APP_DIR = os.path.dirname(os.path.abspath(__file__))
    DATA_DIR = APP_DIR

if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)

log_file = os.path.join(DATA_DIR, "arbitraje.log")
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s - %(message)s",
    handlers=[
        logging.FileHandler(log_file, encoding="utf-8"),
        logging.StreamHandler(sys.stdout)
    ]
)

try:
    myappid = 'raikot365.monitordearbitraje.app.1'
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(myappid)
except:
    pass

ctk.set_appearance_mode("Dark")
ctk.set_default_color_theme("blue")

def main():
    from src.gui import ArbitrageBotGUI
    app = ArbitrageBotGUI()
    app.mainloop()

if __name__ == "__main__":
    main()
