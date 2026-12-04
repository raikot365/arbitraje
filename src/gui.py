import os
import time
import threading
import tkinter as tk
from datetime import datetime
import customtkinter as ctk
from PIL import Image, ImageTk

from src.config import resource_path, get_logo_path, OFICIAL_ENTITIES, CRIPTO_EXCHANGES, BRIDGE_LIST
from src.api_client import APIClient
from src.analyzer import ArbitrageAnalyzer
from src.notifier import TelegramNotifier
from src.calculator_tab import CalculatorTab
from src.updater import AppUpdater, ChecksumError, UpdateError
from src.version import APP_NAME, APP_VERSION

class ArbitrageBotGUI(ctk.CTk):
    def __init__(self):
        super().__init__()
        
        self.api_client = APIClient()
        self.analyzer = ArbitrageAnalyzer()
        self.notifier = TelegramNotifier()
        self.updater = AppUpdater()
        
        self.is_running = False
        self.proxima_actualizacion = 0
        self._image_cache = {}
        self._pending_update_info = None
        self._sidebar_save_after_id = None
        self._suppress_sidebar_save = False
        self._config_expanded = True
        
        self.tasas_disponibles = self.api_client.get_initial_tasas()

        self.after(0, lambda: self.wm_state('zoomed'))
        self.title(f"{APP_NAME} v{APP_VERSION}")
        
        icon_path = resource_path("app_icon.ico")
        if os.path.exists(icon_path):
            try:
                self.iconbitmap(default=icon_path)
            except Exception:
                pass
            try:
                self.iconbitmap(icon_path)
            except Exception:
                pass
            try:
                icon_img = Image.open(icon_path)
                self._app_icon_photo = ImageTk.PhotoImage(icon_img)
                self.wm_iconphoto(True, self._app_icon_photo)
            except Exception:
                pass
            try:
                self.after(200, lambda: self.wm_iconbitmap(icon_path))
            except Exception:
                pass

        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)
        self.setup_sidebar()
        self.setup_main_area()

        # Quitar el foco de cualquier Entry al hacer click fuera o presionar Escape/Enter
        self.bind_all("<Button-1>", self._clear_entry_focus_on_click, add="+")
        self.bind_all("<Escape>", self._clear_entry_focus_on_key, add="+")
        self.bind_all("<Return>", self._clear_entry_focus_on_key, add="+")

        # Comprobación silenciosa de actualizaciones al iniciar
        self.after(2000, self._check_updates_background)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _clear_entry_focus_on_click(self, event):
        widget = event.widget
        if isinstance(widget, (tk.Entry, tk.Text)):
            return
        if isinstance(getattr(widget, "master", None), (ctk.CTkEntry, ctk.CTkTextbox)):
            return
        try:
            focused = self.focus_get()
            if isinstance(focused, (tk.Entry, tk.Text)):
                try:
                    focused.selection_clear()
                except Exception:
                    pass
                widget.winfo_toplevel().focus_set()
        except Exception:
            pass

    def _clear_entry_focus_on_key(self, event):
        try:
            focused = self.focus_get()
            if isinstance(focused, tk.Entry):
                try:
                    focused.selection_clear()
                except Exception:
                    pass
                focused.winfo_toplevel().focus_set()
        except Exception:
            pass

    def get_image(self, name, size):
        key = (name, size)
        if key in self._image_cache:
            return self._image_cache[key]
        
        logo_path = get_logo_path(name)
        if logo_path and os.path.exists(logo_path):
            try:
                pil_img = Image.open(logo_path)
                ctk_img = ctk.CTkImage(pil_img, size=size)
                self._image_cache[key] = ctk_img
                return ctk_img
            except Exception:
                pass
        return None

    def setup_sidebar(self):
        self.sidebar = ctk.CTkFrame(self, width=320, corner_radius=0)
        self.sidebar.grid(row=0, column=0, sticky="nsew")
        self.sidebar.grid_propagate(False)
        
        # Header con logo de la aplicación y título
        header_frame = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        header_frame.pack(pady=(12, 6))
        
        icon_path = resource_path("app_icon.ico")
        if os.path.exists(icon_path):
            try:
                app_img = ctk.CTkImage(Image.open(icon_path), size=(26, 26))
                self._app_logo_img = app_img
                ctk.CTkLabel(header_frame, image=app_img, text="").pack(side="left", padx=(0, 8))
            except Exception:
                pass
        
        ctk.CTkLabel(header_frame, text="CONFIGURACIÓN", font=ctk.CTkFont(size=18, weight="bold")).pack(side="left")

        # Footer fijo en la parte inferior (siempre visible sin importar el tamaño de pantalla)
        footer_frame = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        footer_frame.pack(side="bottom", fill="x", padx=16, pady=(6, 12))
        self.btn_toggle = ctk.CTkButton(
            footer_frame,
            text="INICIAR BOT",
            fg_color="#28a745",
            height=42,
            command=self.toggle_bot,
            font=ctk.CTkFont(weight="bold"),
        )
        self.btn_toggle.pack(fill="x")

        # Botón desplegable para la sección de configuración general
        self.btn_config_collapse = ctk.CTkButton(
            self.sidebar,
            text="▼ Configuración general",
            anchor="w",
            fg_color="#252525",
            hover_color="#333333",
            height=28,
            font=ctk.CTkFont(size=12, weight="bold"),
            command=self.toggle_config_panel,
        )
        self.btn_config_collapse.pack(fill="x", padx=14, pady=(2, 4))

        # Panel desplegable de configuraciones
        self.config_panel = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        self.config_panel.pack(fill="x")

        self.threshold_entry = self.create_input_with_presets("Umbral de Alerta (%)", "1.0", [("1%", 1.0), ("2%", 2.0), ("3%", 3.0), ("5%", 5.0)], parent=self.config_panel)
        self.interval_entry = self.create_input_with_presets("Intervalo Consulta (seg)", "30", [("30s", 30), ("1m", 60), ("5m", 300), ("10m", 600)], parent=self.config_panel)
        self.cooldown_entry = self.create_input_with_presets("Cooldown Alertas (seg)", "300", [("5m", 300), ("10m", 600), ("15m", 900), ("30m", 1800)], parent=self.config_panel)
        
        ctk.CTkLabel(self.config_panel, text="TASA COSTO OPORTUNIDAD", font=ctk.CTkFont(size=12, weight="bold"), text_color="#3BD0C9").pack(pady=(6, 2))
        self.tasa_selector = ctk.CTkOptionMenu(
            self.config_panel,
            values=list(self.tasas_disponibles.keys()),
            fg_color="#333",
            button_color="#444",
            command=lambda _: self._save_sidebar_settings(),
        )
        self.tasa_selector.set("Ninguna (0%)")
        self.tasa_selector.pack(pady=3, padx=20, fill="x")

        self.only_best_var = ctk.BooleanVar(value=True)
        ctk.CTkCheckBox(
            self.config_panel,
            text="Telegram: Solo la más alta",
            variable=self.only_best_var,
            command=self._save_sidebar_settings,
        ).pack(pady=(6, 4), padx=20, anchor="w")
        
        self.btn_config_tg = ctk.CTkButton(self.config_panel, text="⚙️ Configurar Telegram", fg_color="#444", height=28, command=self.open_telegram_config)
        self.btn_config_tg.pack(pady=3, padx=20, fill="x")

        self.btn_check_update = ctk.CTkButton(self.config_panel, text="🔄 Buscar actualizaciones", fg_color="#333", hover_color="#444", height=28, command=self.open_update_dialog)
        self.btn_check_update.pack(pady=(2, 4), padx=20, fill="x")

        # Área desplazable de exchanges y entidades (ocupa el espacio restante entre config y botón Iniciar)
        self.ex_scroll = ctk.CTkScrollableFrame(self.sidebar, height=80, fg_color="transparent")
        self.ex_scroll.pack(fill="both", expand=True, padx=10, pady=(4, 4))
        self.exchange_vars = {}; self.bridge_vars = {} 
        ctk.CTkLabel(self.ex_scroll, text="--- CRIPTO ---", font=ctk.CTkFont(size=10, slant="italic")).pack()
        self.create_bulk_buttons(self.ex_scroll, "cripto")
        for eid, name in CRIPTO_EXCHANGES.items(): self.create_check(eid, name, self.exchange_vars)
        ctk.CTkLabel(self.ex_scroll, text="--- OFICIAL ---", font=ctk.CTkFont(size=10, slant="italic")).pack(pady=(15,0))
        self.create_bulk_buttons(self.ex_scroll, "oficial")
        for eid, name in OFICIAL_ENTITIES.items(): self.create_check(f"oficial_{eid}", name, self.exchange_vars)
        ctk.CTkLabel(self.ex_scroll, text="--- PUENTE (USD) ---", font=ctk.CTkFont(size=10, slant="italic"), text_color="#3b8ed0").pack(pady=(15,0))
        self.create_bulk_buttons(self.ex_scroll, "bridge")
        for eid, name in BRIDGE_LIST.items(): self.create_check(eid, name, self.bridge_vars)

        self._load_sidebar_settings()

    def toggle_config_panel(self, save=True):
        if self._config_expanded:
            self.config_panel.pack_forget()
            self.btn_config_collapse.configure(text="▶ Configuración general")
            self._config_expanded = False
        else:
            self.config_panel.pack(fill="x", after=self.btn_config_collapse)
            self.btn_config_collapse.configure(text="▼ Configuración general")
            self._config_expanded = True
        if save:
            self._save_sidebar_settings()

    def _schedule_sidebar_save(self, *_args):
        if self._suppress_sidebar_save:
            return
        if self._sidebar_save_after_id:
            try:
                self.after_cancel(self._sidebar_save_after_id)
            except Exception:
                pass
        self._sidebar_save_after_id = self.after(300, self._save_sidebar_settings)

    def _save_sidebar_settings(self):
        if self._suppress_sidebar_save:
            return
        self._sidebar_save_after_id = None
        from src.settings import load_settings, save_settings
        settings = load_settings()
        settings["sidebar"] = {
            "threshold": self.threshold_entry.get().strip(),
            "interval": self.interval_entry.get().strip(),
            "cooldown": self.cooldown_entry.get().strip(),
            "tasa": self.tasa_selector.get(),
            "only_best": bool(self.only_best_var.get()),
            "config_expanded": bool(self._config_expanded),
            "exchanges": {k: bool(v.get()) for k, v in self.exchange_vars.items()},
            "bridges": {k: bool(v.get()) for k, v in self.bridge_vars.items()},
        }
        save_settings(settings)

    def _load_sidebar_settings(self):
        from src.settings import load_settings
        saved = load_settings().get("sidebar")
        if not isinstance(saved, dict):
            return

        self._suppress_sidebar_save = True
        try:
            for key, entry in (
                ("threshold", self.threshold_entry),
                ("interval", self.interval_entry),
                ("cooldown", self.cooldown_entry),
            ):
                val = saved.get(key)
                if isinstance(val, str) and val.strip():
                    entry.delete(0, "end")
                    entry.insert(0, val.strip())

            saved_tasa = saved.get("tasa")
            if isinstance(saved_tasa, str):
                available = list(self.tasas_disponibles.keys())
                if saved_tasa in available:
                    self.tasa_selector.set(saved_tasa)
                else:
                    # Coincidencia por nombre base si cambió la TNA diaria (ej. "Uala (32%)" -> "Uala (30%)")
                    prefix = saved_tasa.split(" (")[0]
                    match = next((k for k in available if k.split(" (")[0] == prefix), None)
                    if match:
                        self.tasa_selector.set(match)

            if "only_best" in saved:
                self.only_best_var.set(bool(saved["only_best"]))

            saved_ex = saved.get("exchanges")
            if isinstance(saved_ex, dict):
                for k, var in self.exchange_vars.items():
                    if k in saved_ex:
                        var.set(bool(saved_ex[k]))

            saved_br = saved.get("bridges")
            if isinstance(saved_br, dict):
                for k, var in self.bridge_vars.items():
                    if k in saved_br:
                        var.set(bool(saved_br[k]))

            if saved.get("config_expanded") is False and self._config_expanded:
                self.toggle_config_panel(save=False)
        finally:
            self._suppress_sidebar_save = False

    def _on_close(self):
        try:
            self.is_running = False
            self._save_sidebar_settings()
        except Exception:
            pass
        self.destroy()

    def open_telegram_config(self):
        from src.settings import load_settings, save_settings
        config_win = ctk.CTkToplevel(self)
        config_win.title("Configuración de Telegram")
        config_win.geometry("400x320")
        config_win.grab_set()
        
        settings = load_settings()
        
        ctk.CTkLabel(config_win, text="Telegram Bot Token:").pack(pady=(20, 5))
        token_entry = ctk.CTkEntry(config_win, width=300)
        token_entry.pack()
        token_entry.insert(0, settings.get("telegram_token", ""))
        
        ctk.CTkLabel(config_win, text="Chat ID:").pack(pady=(10, 5))
        chat_entry = ctk.CTkEntry(config_win, width=300)
        chat_entry.pack()
        chat_entry.insert(0, settings.get("chat_id", ""))
        
        ctk.CTkLabel(config_win, text="Capital Inicial (USD):").pack(pady=(10, 5))
        capital_entry = ctk.CTkEntry(config_win, width=300)
        capital_entry.pack()
        capital_entry.insert(0, str(settings.get("capital_usd", 1000.0)))
        
        def save_and_close():
            new_settings = load_settings()
            new_settings["telegram_token"] = token_entry.get().strip()
            new_settings["chat_id"] = chat_entry.get().strip()
            try:
                new_settings["capital_usd"] = float(capital_entry.get().strip())
            except:
                pass
            save_settings(new_settings)
            self.notifier.reload_config()
            config_win.destroy()
            
        ctk.CTkButton(config_win, text="Guardar", command=save_and_close, fg_color="#28a745").pack(pady=20)

    def _check_updates_background(self):
        def worker():
            try:
                info = self.updater.check_for_updates(timeout=8)
                if info.get("has_update"):
                    self._pending_update_info = info
                    self.after(0, lambda: self._show_update_banner(info))
            except Exception:
                pass

        threading.Thread(target=worker, daemon=True).start()

    def _show_update_banner(self, info):
        try:
            ver = info.get("latest_version", "")
            self.btn_update_banner.configure(text=f"⬆ Actualizar a v{ver}")
            self.btn_update_banner.pack(side="right", padx=(0, 8), pady=6)
        except Exception:
            pass

    def open_update_dialog(self, prefetched_info=None):
        win = ctk.CTkToplevel(self)
        win.title(f"Actualizaciones — {APP_NAME}")
        win.geometry("500x400")
        win.resizable(False, False)
        win.grab_set()

        icon_path = resource_path("app_icon.ico")
        if os.path.exists(icon_path):
            try:
                win.after(150, lambda: win.iconbitmap(icon_path))
            except Exception:
                pass

        ctk.CTkLabel(
            win,
            text=f"{APP_NAME} (actual: v{APP_VERSION})",
            font=ctk.CTkFont(size=16, weight="bold"),
        ).pack(pady=(16, 4))

        status_lbl = ctk.CTkLabel(
            win,
            text="Buscando actualizaciones en GitHub...",
            font=ctk.CTkFont(size=12),
            text_color="#fcd535",
            wraplength=460,
        )
        status_lbl.pack(pady=(4, 8), padx=16)

        notes_box = ctk.CTkTextbox(win, height=160, width=460, fg_color="#111", border_width=1, border_color="#333")
        notes_box.pack(padx=20, pady=(0, 10))
        notes_box.insert("1.0", "Consultando la última release publicada...")
        notes_box.configure(state="disabled")

        progress_bar = ctk.CTkProgressBar(win, width=460)
        progress_bar.set(0)
        progress_bar.pack(padx=20, pady=(0, 6))

        detail_lbl = ctk.CTkLabel(win, text="", font=ctk.CTkFont(size=11), text_color="#848e9c", wraplength=460)
        detail_lbl.pack(padx=20, pady=(0, 10))

        btn_row = ctk.CTkFrame(win, fg_color="transparent")
        btn_row.pack(fill="x", padx=20, pady=(0, 14))

        btn_install = ctk.CTkButton(
            btn_row,
            text="Descargar e instalar",
            fg_color="#0ecb81",
            hover_color="#0bb874",
            text_color="#0b0e11",
            font=ctk.CTkFont(weight="bold"),
            state="disabled",
        )
        btn_install.pack(side="left", expand=True, fill="x", padx=(0, 8))

        btn_close = ctk.CTkButton(btn_row, text="Cerrar", fg_color="#444", hover_color="#555", command=win.destroy, width=100)
        btn_close.pack(side="right")

        state = {"info": None, "downloading": False}

        def set_notes(text):
            notes_box.configure(state="normal")
            notes_box.delete("1.0", "end")
            notes_box.insert("1.0", text)
            notes_box.configure(state="disabled")

        def render_info(info):
            if not win.winfo_exists():
                return
            state["info"] = info
            latest = info.get("latest_version", APP_VERSION)
            if info.get("has_update"):
                size_mb = info.get("installer_size", 0) / (1024 * 1024)
                size_str = f" ({size_mb:.1f} MB)" if size_mb > 0 else ""
                status_lbl.configure(
                    text=f"Nueva versión disponible: v{latest}{size_str}",
                    text_color="#0ecb81",
                )
                notes = info.get("release_notes") or "Sin notas de versión adicionales."
                set_notes(notes)
                if info.get("installer_url") and info.get("checksum_url"):
                    detail_lbl.configure(
                        text=f"Instalador: {info['installer_name']}  •  Verificación SHA-256 habilitada ✓",
                        text_color="#848e9c",
                    )
                    btn_install.configure(state="normal")
                else:
                    detail_lbl.configure(
                        text="La release no contiene instalador y archivo SHA256SUMS.txt completos.",
                        text_color="#e74c3c",
                    )
            else:
                status_lbl.configure(
                    text=f"✓ Ya estás usando la última versión (v{APP_VERSION}).",
                    text_color="#0ecb81",
                )
                set_notes("No hay actualizaciones pendientes.")
                detail_lbl.configure(text="")

        def start_download():
            if state["downloading"] or not state["info"]:
                return
            state["downloading"] = True
            btn_install.configure(state="disabled", text="Descargando...")
            btn_close.configure(state="disabled")
            progress_bar.set(0)

            def on_progress(done, total):
                if not win.winfo_exists():
                    return
                if total > 0:
                    ratio = min(1.0, done / total)
                    pct = int(ratio * 100)
                    done_mb = done / (1024 * 1024)
                    tot_mb = total / (1024 * 1024)
                    win.after(0, lambda r=ratio, p=pct, d=done_mb, t=tot_mb: (
                        progress_bar.set(r),
                        detail_lbl.configure(text=f"Descargando: {d:.1f} / {t:.1f} MB ({p}%)", text_color="#eaecef"),
                    ))

            def on_status(msg):
                if not win.winfo_exists():
                    return
                win.after(0, lambda m=msg: status_lbl.configure(text=m, text_color="#fcd535"))

            def worker():
                try:
                    installer_path, verified_hash = self.updater.download_and_verify(
                        state["info"],
                        progress_cb=on_progress,
                        status_cb=on_status,
                    )
                    def on_verified():
                        if not win.winfo_exists():
                            return
                        progress_bar.set(1.0)
                        status_lbl.configure(text="Checksum SHA-256 verificado ✓. Iniciando instalador...", text_color="#0ecb81")
                        detail_lbl.configure(text=f"SHA-256: {verified_hash[:24]}...", text_color="#0ecb81")
                        self.is_running = False
                        try:
                            self.updater.launch_installer(installer_path)
                            self.after(700, self.destroy)
                        except Exception as launch_err:
                            state["downloading"] = False
                            status_lbl.configure(text=f"No se pudo iniciar el instalador: {launch_err}", text_color="#e74c3c")
                            btn_install.configure(state="normal", text="Reintentar")
                            btn_close.configure(state="normal")
                    win.after(0, on_verified)
                except ChecksumError as ce:
                    def on_cs_err():
                        if not win.winfo_exists():
                            return
                        state["downloading"] = False
                        status_lbl.configure(text="Error de seguridad: checksum SHA-256 inválido", text_color="#e74c3c")
                        detail_lbl.configure(text=str(ce), text_color="#e74c3c")
                        btn_install.configure(state="normal", text="Reintentar")
                        btn_close.configure(state="normal")
                    win.after(0, on_cs_err)
                except UpdateError as ue:
                    def on_upd_err():
                        if not win.winfo_exists():
                            return
                        state["downloading"] = False
                        status_lbl.configure(text="Error durante la actualización", text_color="#e74c3c")
                        detail_lbl.configure(text=str(ue), text_color="#e74c3c")
                        btn_install.configure(state="normal", text="Reintentar")
                        btn_close.configure(state="normal")
                    win.after(0, on_upd_err)

            threading.Thread(target=worker, daemon=True).start()

        btn_install.configure(command=start_download)

        if prefetched_info is not None:
            render_info(prefetched_info)
        else:
            def check_worker():
                try:
                    info = self.updater.check_for_updates()
                    if info.get("has_update"):
                        self._pending_update_info = info
                        self.after(0, lambda i=info: self._show_update_banner(i))
                    win.after(0, lambda i=info: render_info(i))
                except UpdateError as e:
                    win.after(0, lambda err=str(e): (
                        status_lbl.configure(text="No se pudo comprobar actualizaciones", text_color="#e74c3c"),
                        set_notes(err),
                    ))
            threading.Thread(target=check_worker, daemon=True).start()

    def create_bulk_buttons(self, parent, group):
        f = ctk.CTkFrame(parent, fg_color="transparent"); f.pack(fill="x", pady=2)
        ctk.CTkButton(f, text="Todos", width=60, height=18, font=ctk.CTkFont(size=9), fg_color="#333", command=lambda: self.toggle_group_vars(group, True)).pack(side="left", padx=(10, 5))
        ctk.CTkButton(f, text="Ninguno", width=60, height=18, font=ctk.CTkFont(size=9), fg_color="#333", command=lambda: self.toggle_group_vars(group, False)).pack(side="left")

    def toggle_group_vars(self, group, state):
        target = self.bridge_vars if group == "bridge" else self.exchange_vars
        for k, v in target.items():
            if group == "bridge" or (group == "oficial" and k.startswith("oficial_")) or (group == "cripto" and not k.startswith("oficial_")): v.set(state)
        self._save_sidebar_settings()

    def create_input_with_presets(self, label, default, presets, parent=None):
        container = parent if parent is not None else self.sidebar
        c = ctk.CTkFrame(container, fg_color="transparent"); c.pack(fill="x", pady=3); ctk.CTkLabel(c, text=label, font=ctk.CTkFont(size=12)).pack()
        e = ctk.CTkEntry(c, justify="center", width=120, height=26); e.insert(0, default); e.pack(pady=2)
        e.bind("<KeyRelease>", self._schedule_sidebar_save)
        p = ctk.CTkFrame(c, fg_color="transparent"); p.pack()
        for t, v in presets:
            ctk.CTkButton(
                p, text=t, width=42, height=20, font=ctk.CTkFont(size=10), fg_color="#333",
                command=lambda val=v, ent=e: (ent.delete(0, "end"), ent.insert(0, str(val)), self._save_sidebar_settings())
            ).pack(side="left", padx=2)
        return e
    
    def create_check(self, internal_id, name, target_dict):
        f = ctk.CTkFrame(self.ex_scroll, fg_color="transparent"); f.pack(fill="x", pady=1); var = ctk.BooleanVar(value=True); target_dict[internal_id] = var
        img = self.get_image(name, (20, 20))
        if img:
            ctk.CTkLabel(f, image=img, text="").pack(side="left", padx=5)
        ctk.CTkCheckBox(f, text=name, variable=var, font=ctk.CTkFont(size=11), command=self._save_sidebar_settings).pack(side="left")

    def setup_main_area(self):
        self.status_bar = ctk.CTkFrame(self, height=40, fg_color="#1a1a1a"); self.status_bar.grid(row=0, column=1, sticky="new", padx=10, pady=(10, 0))
        self.status_label = ctk.CTkLabel(self.status_bar, text="Bot detenido.", font=ctk.CTkFont(weight="bold")); self.status_label.pack(side="left", padx=20)
        self.version_label = ctk.CTkLabel(self.status_bar, text=f"v{APP_VERSION}", font=ctk.CTkFont(size=11), text_color="#888")
        self.version_label.pack(side="right", padx=15)
        self.btn_update_banner = ctk.CTkButton(
            self.status_bar,
            text="",
            fg_color="#0ecb81",
            hover_color="#0bb874",
            text_color="#0b0e11",
            font=ctk.CTkFont(size=11, weight="bold"),
            height=26,
            corner_radius=8,
            command=lambda: self.open_update_dialog(self._pending_update_info),
        )
        self.tabview = ctk.CTkTabview(self, fg_color="#0a0a0a"); self.tabview.grid(row=0, column=1, padx=10, pady=(55, 10), sticky="nsew")
        self.tabs_map = {"USDT": self.tabview.add("USDT (CriptoYa)"), "OFICIAL": self.tabview.add("OFICIAL (ComparaDolar)"), "MIX": self.tabview.add("OFICIAL vs USDT"), "MEP_USDT": self.tabview.add("MEP vs USDT"), "OFICIAL_MEP": self.tabview.add("OFICIAL vs MEP"), "USDT_MEP": self.tabview.add("USDT vs MEP"), "TRIANGULAR": self.tabview.add("TRIANGULAR")}
        self.containers = {k: ctk.CTkScrollableFrame(v, fg_color="transparent") for k, v in self.tabs_map.items()}
        for c in self.containers.values(): c.pack(fill="both", expand=True)

        # Pestaña independiente de calculadoras (actualización manual, fuera del loop automático)
        self.calc_tab_frame = self.tabview.add("CALCULADORA USD")
        self.calculator_tab = CalculatorTab(
            self.calc_tab_frame,
            self.api_client,
            self._get_active_calculator_keys,
        )

    def _get_active_calculator_keys(self):
        cripto_keys = [k for k, v in self.exchange_vars.items() if v.get() and not k.startswith("oficial_")]
        bridge_keys = [k for k, v in self.bridge_vars.items() if v.get()]
        return cripto_keys, bridge_keys

    def toggle_bot(self):
        if not self.is_running:
            self.is_running = True
            self.btn_toggle.configure(text="DETENER BOT", fg_color="#dc3545")
            threading.Thread(target=self.main_loop, daemon=True).start()
            self.update_countdown_ui()
        else:
            self.is_running = False
            self.btn_toggle.configure(text="INICIAR BOT", fg_color="#28a745")

    def update_countdown_ui(self):
        if not self.is_running: 
            self.status_label.configure(text="Bot detenido.")
            return
        restance = int(max(0, self.proxima_actualizacion - time.time()))
        self.status_label.configure(text=f"Próxima actualización en: {restance}s")
        self.after(1000, self.update_countdown_ui)

    def clear_container(self, cat):
        for w in self.containers[cat].winfo_children(): w.destroy()
        
    def main_loop(self):
        import concurrent.futures
        while self.is_running:
            try:
                interval = int(self.interval_entry.get())
                self.proxima_actualizacion = time.time() + interval
                keys = [k for k, v in self.exchange_vars.items() if v.get()]
                bridges_keys = [k for k, v in self.bridge_vars.items() if v.get()]
                threshold = float(self.threshold_entry.get())
                y_diario = (self.tasas_disponibles.get(self.tasa_selector.get(), 0.0) / 100) / 365 
                cooldown_secs = float(self.cooldown_entry.get())
                only_best = self.only_best_var.get()
                
                from src.settings import load_settings
                settings = load_settings()
                capital = float(settings.get("capital_usd", 1000.0))

                for cat in self.containers: self.after(0, lambda c=cat: self.clear_container(c))

                p_oficial = self.api_client.fetch_oficial_api([k for k in keys if k.startswith("oficial_")])
                p_mep = self.api_client.fetch_mep_full()
                fees = self.api_client.fetch_fees()
                
                # Fetch coins for standard and triangular (max 2 workers to avoid 429)
                cripto_keys = [k for k in keys if not k.startswith("oficial_")]
                coins_to_fetch = ["usdt", "btc", "eth", "usdc", "dai"]
                coin_precios = {}
                with concurrent.futures.ThreadPoolExecutor(max_workers=2) as exe:
                    futures = {exe.submit(self.api_client.fetch_coin_criptoya, cripto_keys, c): c for c in coins_to_fetch}
                    for f in concurrent.futures.as_completed(futures):
                        coin_precios[futures[f]] = f.result()
                        
                p_usdt = coin_precios.get("usdt", {})
                binance_tickers = self.api_client.fetch_binance_tickers()

                all_alerts = []

                cards, alerts = self.analyzer.analyze_standard(p_usdt, threshold, "USDT", fees=fees, capital_usd=capital)
                self.render_cards("USDT", cards)
                all_alerts.extend(alerts)
                
                # Triangular analyze
                cards_tri = self.analyzer.analyze_triangular(coin_precios, binance_tickers, fees, threshold, capital_usd=capital)
                self.render_cards("TRIANGULAR", cards_tri)

                cards, alerts = self.analyzer.analyze_standard(p_oficial, threshold, "OFICIAL")
                self.render_cards("OFICIAL", cards)
                all_alerts.extend(alerts)

                cards, alerts = self.analyzer.analyze_oficial_mep(p_oficial, p_mep, threshold, y_diario)
                self.render_cards("OFICIAL_MEP", cards)
                all_alerts.extend(alerts)
                
                if bridges_keys:
                    raw_parities = self.api_client.fetch_parities(bridges_keys)
                    parities = {}
                    for ex, (n, a, b) in raw_parities.items():
                        if a: parities[ex] = {"ask": a, "bid": b, "name": BRIDGE_LIST.get(ex, ex.capitalize())}
                            
                    if parities:
                        b_ask = min(parities.values(), key=lambda x: x["ask"])
                        cards, alerts = self.analyzer.analyze_cross(p_oficial, p_usdt, b_ask, threshold, "MIX")
                        self.render_cards("MIX", cards)
                        all_alerts.extend(alerts)
                        
                        cards, alerts = self.analyzer.analyze_cross_mep(p_mep, p_usdt, b_ask, threshold, "MEP_USDT")
                        self.render_cards("MEP_USDT", cards)
                        all_alerts.extend(alerts)
                        
                        b_bid = max(parities.values(), key=lambda x: x["bid"])
                        cards, alerts = self.analyzer.analyze_usdt_mep(p_usdt, p_mep, b_bid, threshold, y_diario)
                        self.render_cards("USDT_MEP", cards)
                        all_alerts.extend(alerts)

                self.notifier.process_alerts(all_alerts, cooldown_secs, only_best)

                while time.time() < self.proxima_actualizacion and self.is_running: time.sleep(0.5)
            except Exception as e:
                import traceback
                traceback.print_exc()
                time.sleep(2)
                
    def render_cards(self, cat, cards):
        for card_data in cards:
            self.after(0, lambda c=card_data: self._ui_render_card(self.containers[cat], c))

    def _ui_render_card(self, container, c_data):
        ex1 = c_data["ex1"]; ex2 = c_data["ex2"]
        d1 = c_data["d1"]; d2 = c_data["d2"]
        spread = c_data["spread"]; cat = c_data["cat"]
        is_m = c_data["is_m"]
        try:
            card = ctk.CTkFrame(container, fg_color="#161616", corner_radius=12, border_width=1, border_color="#555" if is_m else "#333")
            card.pack(fill="x", pady=8, padx=10, side="top")
            h = ctk.CTkFrame(card, fg_color="transparent"); h.pack(fill="x", padx=15, pady=8)
            bh = ctk.CTkFrame(h, fg_color="#2b2b2b" if is_m else "#1e8449", corner_radius=6); bh.pack(side="left")
            ctk.CTkLabel(bh, text="MERCADO" if is_m else "OPORTUNIDAD", font=ctk.CTkFont(weight="bold", size=13)).pack(padx=10, pady=2)
            if cat.startswith("TRIANGULAR"):
                cat_badge = ctk.CTkFrame(h, fg_color="#222", corner_radius=6, border_width=1, border_color="#3BD0C9")
                cat_badge.pack(side="left", padx=10)
                ctk.CTkLabel(cat_badge, text=cat, font=ctk.CTkFont(size=11, weight="bold"), text_color="#3BD0C9").pack(padx=8, pady=2)
            ctk.CTkLabel(h, text=datetime.now().strftime("%H:%M:%S"), font=ctk.CTkFont(size=11), text_color="#666").pack(side="right")
            body = ctk.CTkFrame(card, fg_color="transparent"); body.pack(fill="x", padx=10, pady=10)
            if cat.startswith("TRIANGULAR"):
                body.grid_columnconfigure((0,1,2,3), weight=1, uniform="group")
            else:
                body.grid_columnconfigure((0,1,2), weight=1, uniform="group")
            
            def box_ui(parent, name, p_data, txt, color, is_sell, col, step_title=None):
                b = ctk.CTkFrame(parent, fg_color="#222", corner_radius=10, border_width=1, border_color="#444"); b.grid(row=0, column=col, sticky="nsew", padx=5)
                if step_title:
                    f_st = ctk.CTkFrame(b, fg_color=color, corner_radius=4)
                    f_st.pack(pady=(6, 2), padx=10)
                    ctk.CTkLabel(f_st, text=step_title, font=ctk.CTkFont(size=10, weight="bold"), text_color="#fff" if color != "#f3ba2f" else "#000").pack(padx=8, pady=1)
                
                img = self.get_image(name, (34, 34))
                if img:
                    ctk.CTkLabel(b, image=img, text="").pack(pady=(4 if step_title else 10, 0))

                ctk.CTkLabel(b, text=name, font=ctk.CTkFont(size=11, weight="bold")).pack()
                val_p = p_data['bid'] if is_sell else p_data['ask']
                ctk.CTkLabel(b, text=f"${val_p:,.2f}", font=ctk.CTkFont(size=16, weight="bold"), text_color=color).pack()
                if is_sell and "mep_24" in p_data: ctk.CTkLabel(b, text=f"CI: ${p_data['bid']:,.2f}\n24h: ${p_data['mep_24']:,.2f}", font=ctk.CTkFont(size=11, weight="bold"), text_color="#aaa").pack(pady=(5, 10))
                elif not is_sell and "bridge_name" in p_data:
                    info = f"{'USDT' if '(U)' in name else 'Banco'}: ${p_data['raw_price']:,.2f}\nvia {p_data['bridge_name']} (x{p_data['parity']})"
                    ctk.CTkLabel(b, text=info, font=ctk.CTkFont(size=11), text_color="#aaa").pack(pady=(5, 10))
                else: 
                    fee_txt = f"\n(Fee: {p_data.get('fee', 0):.4f})" if "fee" in p_data else ""
                    ctk.CTkLabel(b, text=txt + fee_txt, font=ctk.CTkFont(size=10), text_color="#aaa" if step_title else "#555").pack(pady=(2, 8))
                
            if cat.startswith("TRIANGULAR") and "extra" in c_data:
                extra = c_data["extra"]
                steps = extra.get("steps", [])
                total_steps = len(steps) + 2
                
                # Paso 1: Compra inicial en exchange local con ARS
                start_coin_txt = f"COMPRA {d1.get('coin', '')} (con ARS)"
                box_ui(body, ex1, d1, start_coin_txt, "#28a745", False, 0, step_title="PASO 1")
                
                # Paso(s) en Binance Spot
                mid = ctk.CTkFrame(body, fg_color="#222", corner_radius=10, border_width=1, border_color="#444")
                mid.grid(row=0, column=1, padx=5, sticky="nsew")
                
                if len(steps) == 1:
                    step = steps[0]
                    operacion = "Vender" if step["action"] == "Bid" else "Comprar"
                    precio = step['rate']
                    p_str = f"{precio:,.6f}" if precio < 10 else f"{precio:,.2f}"
                    
                    f_st = ctk.CTkFrame(mid, fg_color="#f3ba2f", corner_radius=4)
                    f_st.pack(pady=(6, 2), padx=10)
                    ctk.CTkLabel(f_st, text="PASO 2", font=ctk.CTkFont(size=10, weight="bold"), text_color="#000").pack(padx=8, pady=1)
                    
                    img = self.get_image("Binance Spot", (34, 34))
                    if img:
                        ctk.CTkLabel(mid, image=img, text="").pack(pady=(4, 0))
                    
                    ctk.CTkLabel(mid, text="Binance Spot", font=ctk.CTkFont(size=11, weight="bold")).pack()
                    ctk.CTkLabel(mid, text=f"${p_str}", font=ctk.CTkFont(size=16, weight="bold"), text_color="#f3ba2f").pack()
                    info_sub = f"{operacion} {step['from']} ➔ {step['to']}"
                    ctk.CTkLabel(mid, text=info_sub, font=ctk.CTkFont(size=10), text_color="#aaa").pack(pady=(2, 8))
                else:
                    f_st = ctk.CTkFrame(mid, fg_color="#f3ba2f", corner_radius=4)
                    f_st.pack(pady=(6, 4), padx=10)
                    ctk.CTkLabel(f_st, text="BINANCE SPOT", font=ctk.CTkFont(size=10, weight="bold"), text_color="#000").pack(padx=8, pady=1)
                    
                    for idx, step in enumerate(steps):
                        step_num = idx + 2
                        operacion = "Vender" if step["action"] == "Bid" else "Comprar"
                        precio = step['rate']
                        p_str = f"{precio:,.6f}" if precio < 10 else f"{precio:,.2f}"
                        
                        f_step = ctk.CTkFrame(mid, fg_color="#2a2a2a", corner_radius=6)
                        f_step.pack(fill="x", pady=2, padx=6)
                        title = f"Paso {step_num}: {step['from']} ➔ {step['to']}"
                        sub = f"{operacion} a ${p_str}"
                        ctk.CTkLabel(f_step, text=title, font=ctk.CTkFont(size=10, weight="bold"), text_color="#f3ba2f").pack(pady=(2, 0))
                        ctk.CTkLabel(f_step, text=sub, font=ctk.CTkFont(size=10), text_color="#ddd").pack(pady=(0, 2))
                
                # Paso Final: Venta de USDT por ARS en exchange local
                final_step_title = f"PASO {total_steps}"
                box_ui(body, ex2, d2, "VENTA USDT (por ARS)", "#e74c3c", True, 2, step_title=final_step_title)
                
                s_box = ctk.CTkFrame(body, fg_color="transparent"); s_box.grid(row=0, column=3, padx=10, sticky="nsew")
                one_box = ctk.CTkFrame(s_box, fg_color="#3b8ed0", corner_radius=15); one_box.pack(fill="both", expand=True)
                ctk.CTkLabel(one_box, text="PROFIT TOTAL", font=ctk.CTkFont(size=11, weight="bold"), text_color="black").pack(expand=True, pady=(15,0))
                ctk.CTkLabel(one_box, text=f"{spread:.2f}%", font=ctk.CTkFont(size=28, weight="bold"), text_color="black").pack(expand=True, pady=(0,20))
            else:
                box_ui(body, ex1, d1, "COMPRA", "#28a745", False, 0)
                box_ui(body, ex2, d2, "VENTA", "#e74c3c", True, 2)
                s_box = ctk.CTkFrame(body, fg_color="transparent"); s_box.grid(row=0, column=1, padx=10, sticky="nsew")
                if isinstance(spread, dict):
                    top = ctk.CTkFrame(s_box, fg_color="#3b8ed0", corner_radius=15); top.pack(fill="both", expand=True, pady=(0, 2))
                    ctk.CTkLabel(top, text="PROFIT CI", font=ctk.CTkFont(size=10, weight="bold"), text_color="black").pack(pady=(8,0))
                    ctk.CTkLabel(top, text=f"{spread['ci']:.2f}%", font=ctk.CTkFont(size=20, weight="bold"), text_color="black").pack()
                    bot = ctk.CTkFrame(s_box, fg_color="#3BD0C9", corner_radius=15); bot.pack(fill="both", expand=True)
                    ctk.CTkLabel(bot, text="PROFIT 24H", font=ctk.CTkFont(size=10, weight="bold"), text_color="black").pack(pady=(5,0))
                    ctk.CTkLabel(bot, text=f"{spread['24h']:.2f}%", font=ctk.CTkFont(size=20, weight="bold"), text_color="black").pack(pady=(0,8))
                else:
                    one_box = ctk.CTkFrame(s_box, fg_color="#3b8ed0", corner_radius=15); one_box.pack(fill="both", expand=True)
                    ctk.CTkLabel(one_box, text="PROFIT TOTAL", font=ctk.CTkFont(size=11, weight="bold"), text_color="black").pack(expand=True, pady=(15,0))
                    ctk.CTkLabel(one_box, text=f"{spread:.2f}%", font=ctk.CTkFont(size=28, weight="bold"), text_color="black").pack(expand=True, pady=(0,20))
        except: pass
