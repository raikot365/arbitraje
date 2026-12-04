import math
import threading
from datetime import datetime
import customtkinter as ctk

from src.settings import load_settings, save_settings

EXAMPLES_1 = {
    "cant_usdt": "1000",
    "usdc_usdt": "1.0007",
    "usdc_usd": "1.00",
    "precio_usdt": "1150",
}

EXAMPLES_2 = {
    "cant_usdt": "1000",
    "usdt_usd": "1.00",
    "precio_usdt": "1150",
}

# Colores fieles al diseño de la calculadora
BG_CARD = "#181a20"
BG_INNER = "#0b0e11"
BG_BADGE = "#1e2329"
BORDER_COLOR = "#2b3139"
TEXT_PRIMARY = "#eaecef"
TEXT_MUTED = "#848e9c"
ACCENT_GREEN = "#0ecb81"
ACCENT_GREEN_HOVER = "#0bb874"
ACCENT_YELLOW = "#fcd535"
ACCENT_YELLOW_HOVER = "#e5c02b"


def parse_num(val):
    """
    Parsea texto numérico aceptando tanto coma (,) como punto (.) como separador decimal.
    Ej: "1000,50" -> 1000.5 | "1000.50" -> 1000.5 | "1.0007" -> 1.0007
    """
    if val is None:
        return None
    s = "".join(str(val).split())
    if not s:
        return None

    last_comma = s.rfind(",")
    last_dot = s.rfind(".")

    if last_comma > -1 and last_dot > -1:
        if last_comma > last_dot:
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif last_comma > -1:
        parts = s.split(",")
        if len(parts) == 2:
            s = parts[0] + "." + parts[1]
        else:
            s = s.replace(",", "")

    try:
        num = float(s)
        return num if math.isfinite(num) else None
    except ValueError:
        return None


def fmt_number(num, min_decimals=2, max_decimals=4):
    """Formatea un número en estilo es-AR ('.' miles, ',' decimales)."""
    if num is None or not math.isfinite(num):
        return "—"
    rounded = f"{num:,.{max_decimals}f}"
    if "." in rounded:
        int_part, dec_part = rounded.split(".")
        dec_part = dec_part.rstrip("0")
        if len(dec_part) < min_decimals:
            dec_part = dec_part.ljust(min_decimals, "0")
        int_part = int_part.replace(",", ".")
        return f"{int_part},{dec_part}" if dec_part else int_part
    return rounded.replace(",", ".")


def fmt_currency(num, min_decimals=2, max_decimals=4):
    """Formatea moneda con prefijo $."""
    if num is None or not math.isfinite(num):
        return "—"
    return "$" + fmt_number(num, min_decimals, max_decimals)


def _fmt_input_rate(value, decimals=4):
    """Formatea un precio/tasa para precargarlo limpio en un campo de entrada."""
    text = f"{value:.{decimals}f}".rstrip("0").rstrip(".")
    return text if text else "0"


class CalculatorTab:
    def __init__(self, parent, api_client, get_active_keys_cb):
        self.parent = parent
        self.api_client = api_client
        self.get_active_keys_cb = get_active_keys_cb

        self._suppress_events = False
        self._save_after_id = None
        self._flash_after_id = None
        self._copy1_after_id = None
        self._copy2_after_id = None
        self._is_fetching = False

        self.summary1 = ""
        self.summary2 = ""

        self.scroll = ctk.CTkScrollableFrame(parent, fg_color="transparent")
        self.scroll.pack(fill="both", expand=True)

        self._build_header()
        self._build_calculators()

        self._load_state()
        self.calculate1()
        self.calculate2()

    def _build_header(self):
        header = ctk.CTkFrame(self.scroll, fg_color=BG_CARD, corner_radius=12, border_width=1, border_color=BORDER_COLOR)
        header.pack(fill="x", padx=10, pady=(6, 10))

        top_row = ctk.CTkFrame(header, fg_color="transparent")
        top_row.pack(fill="x", padx=16, pady=(12, 6))

        # Título e info izquierda
        left = ctk.CTkFrame(top_row, fg_color="transparent")
        left.pack(side="left", fill="x", expand=True)

        title_row = ctk.CTkFrame(left, fg_color="transparent")
        title_row.pack(anchor="w")
        ctk.CTkLabel(title_row, text="●", text_color=ACCENT_GREEN, font=ctk.CTkFont(size=14)).pack(side="left", padx=(0, 6))
        ctk.CTkLabel(
            title_row,
            text="Calculadoras de Precio Final USD",
            font=ctk.CTkFont(size=18, weight="bold"),
            text_color=TEXT_PRIMARY,
        ).pack(side="left")

        ctk.CTkLabel(
            left,
            text="Calculá al instante el costo real por cada dólar comprando USDT y pasando vía USDC o directo a USD.",
            font=ctk.CTkFont(size=12),
            text_color=TEXT_MUTED,
        ).pack(anchor="w", pady=(2, 0))

        # Controles derecha: checkbox Solo Binance Spot + botón actualizar manual + indicador guardado
        right = ctk.CTkFrame(top_row, fg_color="transparent")
        right.pack(side="right", padx=(10, 0))

        self.only_binance_spot_var = ctk.BooleanVar(value=True)
        self.chk_only_binance = ctk.CTkCheckBox(
            right,
            text="Solo Binance Spot",
            variable=self.only_binance_spot_var,
            command=self._save_state,
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color=ACCENT_YELLOW,
            fg_color=ACCENT_YELLOW,
            hover_color=ACCENT_YELLOW_HOVER,
            checkmark_color=BG_INNER,
            checkbox_width=18,
            checkbox_height=18,
        )
        self.chk_only_binance.pack(side="left", padx=(0, 12))

        self.btn_refresh = ctk.CTkButton(
            right,
            text="🔄 Actualizar precios",
            command=self.refresh_prices_manual,
            fg_color="#1f6aa5",
            hover_color="#144870",
            font=ctk.CTkFont(size=12, weight="bold"),
            height=34,
            corner_radius=10,
        )
        self.btn_refresh.pack(side="left", padx=(0, 8))

        self.autosave_badge = ctk.CTkFrame(
            right,
            fg_color=BG_INNER,
            corner_radius=10,
            border_width=1,
            border_color=BORDER_COLOR,
        )
        self.autosave_badge.pack(side="left")
        self.autosave_label = ctk.CTkLabel(
            self.autosave_badge,
            text="● Guardado ✓",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color=ACCENT_GREEN,
        )
        self.autosave_label.pack(padx=12, pady=6)

        # Barra de estado de la última actualización manual
        self.source_label = ctk.CTkLabel(
            header,
            text="Actualización: presioná 'Actualizar precios' para traer cotizaciones actuales.",
            font=ctk.CTkFont(size=11),
            text_color=TEXT_MUTED,
            anchor="w",
        )
        self.source_label.pack(fill="x", padx=16, pady=(0, 10))

    def _build_calculators(self):
        grid_frame = ctk.CTkFrame(self.scroll, fg_color="transparent")
        grid_frame.pack(fill="both", expand=True, padx=6, pady=(0, 10))
        grid_frame.grid_columnconfigure((0, 1), weight=1, uniform="calc_cols")

        self._build_card1(grid_frame)
        self._build_card2(grid_frame)

    def _create_input_field(self, parent, label_text, placeholder, unit_text, unit_color, var, prefix=None):
        box = ctk.CTkFrame(parent, fg_color="transparent")

        ctk.CTkLabel(
            box,
            text=label_text,
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color=TEXT_MUTED,
        ).pack(anchor="w", pady=(0, 4))

        input_wrap = ctk.CTkFrame(
            box,
            fg_color=BG_INNER,
            corner_radius=10,
            border_width=1,
            border_color=BORDER_COLOR,
        )
        input_wrap.pack(fill="x")

        if prefix:
            ctk.CTkLabel(
                input_wrap,
                text=prefix,
                font=ctk.CTkFont(family="Consolas", size=14, weight="bold"),
                text_color=TEXT_MUTED,
            ).pack(side="left", padx=(10, 2), pady=6)

        entry = ctk.CTkEntry(
            input_wrap,
            textvariable=var,
            placeholder_text=placeholder,
            fg_color="transparent",
            border_width=0,
            font=ctk.CTkFont(family="Consolas", size=14, weight="bold"),
            text_color=TEXT_PRIMARY,
            height=34,
        )
        entry.pack(side="left", fill="x", expand=True, padx=(8 if not prefix else 2, 4), pady=4)

        badge = ctk.CTkFrame(input_wrap, fg_color=BG_BADGE, corner_radius=6)
        badge.pack(side="right", padx=6, pady=6)
        ctk.CTkLabel(
            badge,
            text=unit_text,
            font=ctk.CTkFont(size=10, weight="bold"),
            text_color=unit_color,
        ).pack(padx=7, pady=2)

        return box, entry

    def _create_step_row(self, parent, title, default_formula, value_color=TEXT_PRIMARY):
        row = ctk.CTkFrame(
            parent,
            fg_color=BG_INNER,
            corner_radius=10,
            border_width=1,
            border_color=BORDER_COLOR,
        )
        row.pack(fill="x", pady=3)

        left = ctk.CTkFrame(row, fg_color="transparent")
        left.pack(side="left", fill="x", expand=True, padx=12, pady=8)

        ctk.CTkLabel(
            left,
            text=title,
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color=TEXT_PRIMARY,
            anchor="w",
        ).pack(anchor="w")

        formula_lbl = ctk.CTkLabel(
            left,
            text=default_formula,
            font=ctk.CTkFont(family="Consolas", size=11),
            text_color=TEXT_MUTED,
            anchor="w",
        )
        formula_lbl.pack(anchor="w")

        val_lbl = ctk.CTkLabel(
            row,
            text="—",
            font=ctk.CTkFont(family="Consolas", size=13, weight="bold"),
            text_color=value_color,
        )
        val_lbl.pack(side="right", padx=12, pady=8)

        return formula_lbl, val_lbl

    def _build_card1(self, parent):
        card = ctk.CTkFrame(parent, fg_color=BG_CARD, corner_radius=14, border_width=1, border_color=BORDER_COLOR)
        card.grid(row=0, column=0, sticky="nsew", padx=5, pady=4)

        # Cabecera Tarjeta 1
        head = ctk.CTkFrame(card, fg_color="transparent")
        head.pack(fill="x", padx=16, pady=(14, 10))

        h_left = ctk.CTkFrame(head, fg_color="transparent")
        h_left.pack(side="left")
        ctk.CTkLabel(
            h_left,
            text="CALCULADORA 1 • RUTA CON USDC",
            font=ctk.CTkFont(size=10, weight="bold"),
            text_color=ACCENT_GREEN,
        ).pack(anchor="w")
        ctk.CTkLabel(
            h_left,
            text="USDT → USDC → USD",
            font=ctk.CTkFont(size=16, weight="bold"),
            text_color=TEXT_PRIMARY,
        ).pack(anchor="w")

        h_right = ctk.CTkFrame(head, fg_color="transparent")
        h_right.pack(side="right")
        ctk.CTkButton(
            h_right,
            text="Cargar ejemplo",
            width=105,
            height=28,
            corner_radius=8,
            fg_color=BG_INNER,
            hover_color=BORDER_COLOR,
            border_width=1,
            border_color=BORDER_COLOR,
            text_color=ACCENT_GREEN,
            font=ctk.CTkFont(size=11, weight="bold"),
            command=self._load_example1,
        ).pack(side="left", padx=(0, 6))
        ctk.CTkButton(
            h_right,
            text="Limpiar",
            width=68,
            height=28,
            corner_radius=8,
            fg_color=BG_INNER,
            hover_color=BORDER_COLOR,
            border_width=1,
            border_color=BORDER_COLOR,
            text_color=TEXT_MUTED,
            font=ctk.CTkFont(size=11, weight="bold"),
            command=self._clear1,
        ).pack(side="left")

        ctk.CTkFrame(card, height=1, fg_color=BORDER_COLOR).pack(fill="x", padx=16, pady=(0, 12))

        # Entradas Tarjeta 1 (2x2)
        inputs = ctk.CTkFrame(card, fg_color="transparent")
        inputs.pack(fill="x", padx=16, pady=(0, 12))
        inputs.grid_columnconfigure((0, 1), weight=1, uniform="c1_in")

        self.c1_cant_usdt = ctk.StringVar()
        self.c1_usdc_usdt = ctk.StringVar()
        self.c1_usdc_usd = ctk.StringVar()
        self.c1_precio_usdt = ctk.StringVar()

        f1, _ = self._create_input_field(inputs, "Cantidad de USDT", "Ej: 1000", "USDT", ACCENT_GREEN, self.c1_cant_usdt)
        f1.grid(row=0, column=0, sticky="ew", padx=(0, 6), pady=(0, 8))

        f2, _ = self._create_input_field(inputs, "USDC / USDT", "Ej: 1.0007", "TASA", TEXT_MUTED, self.c1_usdc_usdt)
        f2.grid(row=0, column=1, sticky="ew", padx=(6, 0), pady=(0, 8))

        f3, _ = self._create_input_field(inputs, "USDC / USD", "Ej: 1.00", "PAR", TEXT_MUTED, self.c1_usdc_usd)
        f3.grid(row=1, column=0, sticky="ew", padx=(0, 6))

        f4, _ = self._create_input_field(inputs, "Precio de USDT", "Ej: 1150", "ARS", ACCENT_YELLOW, self.c1_precio_usdt, prefix="$")
        f4.grid(row=1, column=1, sticky="ew", padx=(6, 0))

        for var in (self.c1_cant_usdt, self.c1_usdc_usdt, self.c1_usdc_usd, self.c1_precio_usdt):
            var.trace_add("write", lambda *_: self._on_change1())

        # Resultado Principal Destacado
        res_box = ctk.CTkFrame(card, fg_color=BG_INNER, corner_radius=12, border_width=2, border_color=ACCENT_GREEN)
        res_box.pack(fill="x", padx=16, pady=(2, 10))

        res_left = ctk.CTkFrame(res_box, fg_color="transparent")
        res_left.pack(side="left", padx=14, pady=12)
        ctk.CTkLabel(
            res_left,
            text="Paso 3 • Precio final por cada 1 USD",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color=TEXT_MUTED,
        ).pack(anchor="w")
        self.c1_final_price = ctk.CTkLabel(
            res_left,
            text="—",
            font=ctk.CTkFont(family="Consolas", size=28, weight="bold"),
            text_color=ACCENT_GREEN,
        )
        self.c1_final_price.pack(anchor="w")

        res_right = ctk.CTkFrame(res_box, fg_color="transparent")
        res_right.pack(side="right", padx=14, pady=12)
        ctk.CTkLabel(
            res_right,
            text="Total invertido",
            font=ctk.CTkFont(size=10),
            text_color=TEXT_MUTED,
        ).pack(anchor="e")
        inv_badge = ctk.CTkFrame(res_right, fg_color=BG_CARD, corner_radius=8, border_width=1, border_color=BORDER_COLOR)
        inv_badge.pack(anchor="e", pady=(3, 0))
        self.c1_total_inv_badge = ctk.CTkLabel(
            inv_badge,
            text="—",
            font=ctk.CTkFont(family="Consolas", size=12, weight="bold"),
            text_color=TEXT_PRIMARY,
        )
        self.c1_total_inv_badge.pack(padx=10, pady=4)

        # Desglose paso a paso
        steps_frame = ctk.CTkFrame(card, fg_color="transparent")
        steps_frame.pack(fill="x", padx=16, pady=(0, 12))

        self.c1_formula_1, self.c1_res_1 = self._create_step_row(
            steps_frame, "Paso 1: Cantidad de USDC obtenida", "Cantidad de USDT ÷ (USDC / USDT)", TEXT_PRIMARY
        )
        self.c1_formula_2, self.c1_res_2 = self._create_step_row(
            steps_frame, "Paso 2: Cantidad de USD obtenida", "Cantidad de USDC × (USDC / USD)", ACCENT_YELLOW
        )
        self.c1_formula_inv, self.c1_res_inv = self._create_step_row(
            steps_frame, "Total invertido", "Cantidad de USDT × Precio de USDT", TEXT_PRIMARY
        )
        self.c1_formula_3, self.c1_res_3 = self._create_step_row(
            steps_frame, "Paso 3: Precio final por 1 USD", "Total invertido ÷ Cantidad de USD", ACCENT_GREEN
        )

        # Botón copiar
        self.btn1_copy = ctk.CTkButton(
            card,
            text="Copiar resultado",
            height=38,
            corner_radius=10,
            fg_color=ACCENT_GREEN,
            hover_color=ACCENT_GREEN_HOVER,
            text_color=BG_INNER,
            font=ctk.CTkFont(size=13, weight="bold"),
            command=self._copy1,
        )
        self.btn1_copy.pack(fill="x", padx=16, pady=(0, 16))

    def _build_card2(self, parent):
        card = ctk.CTkFrame(parent, fg_color=BG_CARD, corner_radius=14, border_width=1, border_color=BORDER_COLOR)
        card.grid(row=0, column=1, sticky="nsew", padx=5, pady=4)

        # Cabecera Tarjeta 2
        head = ctk.CTkFrame(card, fg_color="transparent")
        head.pack(fill="x", padx=16, pady=(14, 10))

        h_left = ctk.CTkFrame(head, fg_color="transparent")
        h_left.pack(side="left")
        ctk.CTkLabel(
            h_left,
            text="CALCULADORA 2 • RUTA DIRECTA",
            font=ctk.CTkFont(size=10, weight="bold"),
            text_color=ACCENT_YELLOW,
        ).pack(anchor="w")
        ctk.CTkLabel(
            h_left,
            text="USDT → USD",
            font=ctk.CTkFont(size=16, weight="bold"),
            text_color=TEXT_PRIMARY,
        ).pack(anchor="w")

        h_right = ctk.CTkFrame(head, fg_color="transparent")
        h_right.pack(side="right")
        ctk.CTkButton(
            h_right,
            text="Cargar ejemplo",
            width=105,
            height=28,
            corner_radius=8,
            fg_color=BG_INNER,
            hover_color=BORDER_COLOR,
            border_width=1,
            border_color=BORDER_COLOR,
            text_color=ACCENT_YELLOW,
            font=ctk.CTkFont(size=11, weight="bold"),
            command=self._load_example2,
        ).pack(side="left", padx=(0, 6))
        ctk.CTkButton(
            h_right,
            text="Limpiar",
            width=68,
            height=28,
            corner_radius=8,
            fg_color=BG_INNER,
            hover_color=BORDER_COLOR,
            border_width=1,
            border_color=BORDER_COLOR,
            text_color=TEXT_MUTED,
            font=ctk.CTkFont(size=11, weight="bold"),
            command=self._clear2,
        ).pack(side="left")

        ctk.CTkFrame(card, height=1, fg_color=BORDER_COLOR).pack(fill="x", padx=16, pady=(0, 12))

        # Entradas Tarjeta 2
        inputs = ctk.CTkFrame(card, fg_color="transparent")
        inputs.pack(fill="x", padx=16, pady=(0, 12))
        inputs.grid_columnconfigure((0, 1), weight=1, uniform="c2_in")

        self.c2_cant_usdt = ctk.StringVar()
        self.c2_usdt_usd = ctk.StringVar()
        self.c2_precio_usdt = ctk.StringVar()

        f1, _ = self._create_input_field(inputs, "Cantidad de USDT", "Ej: 1000", "USDT", ACCENT_GREEN, self.c2_cant_usdt)
        f1.grid(row=0, column=0, sticky="ew", padx=(0, 6), pady=(0, 8))

        f2, _ = self._create_input_field(inputs, "USDT / USD", "Ej: 1.00", "PAR", TEXT_MUTED, self.c2_usdt_usd)
        f2.grid(row=0, column=1, sticky="ew", padx=(6, 0), pady=(0, 8))

        f3, _ = self._create_input_field(inputs, "Precio de USDT", "Ej: 1150", "ARS", ACCENT_YELLOW, self.c2_precio_usdt, prefix="$")
        f3.grid(row=1, column=0, columnspan=2, sticky="ew")

        for var in (self.c2_cant_usdt, self.c2_usdt_usd, self.c2_precio_usdt):
            var.trace_add("write", lambda *_: self._on_change2())

        # Resultado Principal Destacado
        res_box = ctk.CTkFrame(card, fg_color=BG_INNER, corner_radius=12, border_width=2, border_color=ACCENT_YELLOW)
        res_box.pack(fill="x", padx=16, pady=(2, 10))

        res_left = ctk.CTkFrame(res_box, fg_color="transparent")
        res_left.pack(side="left", padx=14, pady=12)
        ctk.CTkLabel(
            res_left,
            text="Paso 2 • Precio final por cada 1 USD",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color=TEXT_MUTED,
        ).pack(anchor="w")
        self.c2_final_price = ctk.CTkLabel(
            res_left,
            text="—",
            font=ctk.CTkFont(family="Consolas", size=28, weight="bold"),
            text_color=ACCENT_YELLOW,
        )
        self.c2_final_price.pack(anchor="w")

        res_right = ctk.CTkFrame(res_box, fg_color="transparent")
        res_right.pack(side="right", padx=14, pady=12)
        ctk.CTkLabel(
            res_right,
            text="Total invertido",
            font=ctk.CTkFont(size=10),
            text_color=TEXT_MUTED,
        ).pack(anchor="e")
        inv_badge = ctk.CTkFrame(res_right, fg_color=BG_CARD, corner_radius=8, border_width=1, border_color=BORDER_COLOR)
        inv_badge.pack(anchor="e", pady=(3, 0))
        self.c2_total_inv_badge = ctk.CTkLabel(
            inv_badge,
            text="—",
            font=ctk.CTkFont(family="Consolas", size=12, weight="bold"),
            text_color=TEXT_PRIMARY,
        )
        self.c2_total_inv_badge.pack(padx=10, pady=4)

        # Desglose paso a paso
        steps_frame = ctk.CTkFrame(card, fg_color="transparent")
        steps_frame.pack(fill="x", padx=16, pady=(0, 12))

        self.c2_formula_1, self.c2_res_1 = self._create_step_row(
            steps_frame, "Paso 1: Cantidad de USD obtenida", "Cantidad de USDT × (USDT / USD)", TEXT_PRIMARY
        )
        self.c2_formula_inv, self.c2_res_inv = self._create_step_row(
            steps_frame, "Total invertido", "Cantidad de USDT × Precio de USDT", TEXT_PRIMARY
        )
        self.c2_formula_2, self.c2_res_2 = self._create_step_row(
            steps_frame, "Paso 2: Precio final por 1 USD", "Total invertido ÷ Cantidad de USD", ACCENT_YELLOW
        )

        # Botón copiar
        self.btn2_copy = ctk.CTkButton(
            card,
            text="Copiar resultado",
            height=38,
            corner_radius=10,
            fg_color=ACCENT_YELLOW,
            hover_color=ACCENT_YELLOW_HOVER,
            text_color=BG_INNER,
            font=ctk.CTkFont(size=13, weight="bold"),
            command=self._copy2,
        )
        self.btn2_copy.pack(fill="x", padx=16, pady=(0, 16))

    # --- Lógica de cálculo en tiempo real ---

    def _on_change1(self):
        if self._suppress_events:
            return
        self.calculate1()
        self._schedule_save()

    def _on_change2(self):
        if self._suppress_events:
            return
        self.calculate2()
        self._schedule_save()

    def calculate1(self):
        cant_usdt = parse_num(self.c1_cant_usdt.get())
        usdc_usdt = parse_num(self.c1_usdc_usdt.get())
        usdc_usd = parse_num(self.c1_usdc_usd.get())
        precio_usdt = parse_num(self.c1_precio_usdt.get())

        is_valid = (
            cant_usdt is not None and cant_usdt > 0
            and usdc_usdt is not None and usdc_usdt > 0
            and usdc_usd is not None and usdc_usd > 0
            and precio_usdt is not None and precio_usdt > 0
        )

        if not is_valid:
            self.c1_final_price.configure(text="—")
            self.c1_total_inv_badge.configure(text="—")
            self.c1_formula_1.configure(text="Cantidad de USDT ÷ (USDC / USDT)")
            self.c1_res_1.configure(text="—")
            self.c1_formula_2.configure(text="Cantidad de USDC × (USDC / USD)")
            self.c1_res_2.configure(text="—")
            self.c1_formula_inv.configure(text="Cantidad de USDT × Precio de USDT")
            self.c1_res_inv.configure(text="—")
            self.c1_formula_3.configure(text="Total invertido ÷ Cantidad de USD")
            self.c1_res_3.configure(text="—")
            self.summary1 = ""
            return

        cant_usdc = cant_usdt / usdc_usdt
        cant_usd = cant_usdc * usdc_usd
        total_invested = cant_usdt * precio_usdt
        final_usd_price = total_invested / cant_usd

        str_final = fmt_currency(final_usd_price, 2, 4)
        str_inv = fmt_currency(total_invested, 2, 2)
        str_usdc = fmt_number(cant_usdc, 4, 4)
        str_usd = fmt_number(cant_usd, 4, 4)

        self.c1_final_price.configure(text=str_final)
        self.c1_total_inv_badge.configure(text=str_inv)

        self.c1_formula_1.configure(text=f"{fmt_number(cant_usdt, 0, 4)} ÷ {fmt_number(usdc_usdt, 2, 6)}")
        self.c1_res_1.configure(text=f"{str_usdc} USDC")

        self.c1_formula_2.configure(text=f"{str_usdc} × {fmt_number(usdc_usd, 2, 6)}")
        self.c1_res_2.configure(text=f"{str_usd} USD")

        self.c1_formula_inv.configure(text=f"{fmt_number(cant_usdt, 0, 4)} × {fmt_currency(precio_usdt, 2, 4)}")
        self.c1_res_inv.configure(text=str_inv)

        self.c1_formula_3.configure(text=f"{str_inv} ÷ {str_usd} USD")
        self.c1_res_3.configure(text=str_final)

        self.summary1 = "\n".join([
            "Ruta USDT → USDC → USD",
            f"• Paso 1 (USDC): {fmt_number(cant_usdt, 0, 4)} ÷ {fmt_number(usdc_usdt, 2, 6)} = {str_usdc} USDC",
            f"• Paso 2 (USD): {str_usdc} × {fmt_number(usdc_usd, 2, 6)} = {str_usd} USD",
            f"• Total invertido: {str_inv}",
            f"• Precio final por 1 USD: {str_final}",
        ])

    def calculate2(self):
        cant_usdt = parse_num(self.c2_cant_usdt.get())
        usdt_usd = parse_num(self.c2_usdt_usd.get())
        precio_usdt = parse_num(self.c2_precio_usdt.get())

        is_valid = (
            cant_usdt is not None and cant_usdt > 0
            and usdt_usd is not None and usdt_usd > 0
            and precio_usdt is not None and precio_usdt > 0
        )

        if not is_valid:
            self.c2_final_price.configure(text="—")
            self.c2_total_inv_badge.configure(text="—")
            self.c2_formula_1.configure(text="Cantidad de USDT × (USDT / USD)")
            self.c2_res_1.configure(text="—")
            self.c2_formula_inv.configure(text="Cantidad de USDT × Precio de USDT")
            self.c2_res_inv.configure(text="—")
            self.c2_formula_2.configure(text="Total invertido ÷ Cantidad de USD")
            self.c2_res_2.configure(text="—")
            self.summary2 = ""
            return

        cant_usd = cant_usdt * usdt_usd
        total_invested = cant_usdt * precio_usdt
        final_usd_price = total_invested / cant_usd

        str_final = fmt_currency(final_usd_price, 2, 4)
        str_inv = fmt_currency(total_invested, 2, 2)
        str_usd = fmt_number(cant_usd, 4, 4)

        self.c2_final_price.configure(text=str_final)
        self.c2_total_inv_badge.configure(text=str_inv)

        self.c2_formula_1.configure(text=f"{fmt_number(cant_usdt, 0, 4)} × {fmt_number(usdt_usd, 2, 6)}")
        self.c2_res_1.configure(text=f"{str_usd} USD")

        self.c2_formula_inv.configure(text=f"{fmt_number(cant_usdt, 0, 4)} × {fmt_currency(precio_usdt, 2, 4)}")
        self.c2_res_inv.configure(text=str_inv)

        self.c2_formula_2.configure(text=f"{str_inv} ÷ {str_usd} USD")
        self.c2_res_2.configure(text=str_final)

        self.summary2 = "\n".join([
            "Ruta Directa USDT → USD",
            f"• Paso 1 (USD): {fmt_number(cant_usdt, 0, 4)} × {fmt_number(usdt_usd, 2, 6)} = {str_usd} USD",
            f"• Total invertido: {str_inv}",
            f"• Precio final por 1 USD: {str_final}",
        ])

    # --- Botones de acción ---

    def _load_example1(self):
        self._suppress_events = True
        self.c1_cant_usdt.set(EXAMPLES_1["cant_usdt"])
        self.c1_usdc_usdt.set(EXAMPLES_1["usdc_usdt"])
        self.c1_usdc_usd.set(EXAMPLES_1["usdc_usd"])
        self.c1_precio_usdt.set(EXAMPLES_1["precio_usdt"])
        self._suppress_events = False
        self.calculate1()
        self._save_state()

    def _clear1(self):
        self._suppress_events = True
        self.c1_cant_usdt.set("")
        self.c1_usdc_usdt.set("")
        self.c1_usdc_usd.set("")
        self.c1_precio_usdt.set("")
        self._suppress_events = False
        self.calculate1()
        self._save_state()

    def _load_example2(self):
        self._suppress_events = True
        self.c2_cant_usdt.set(EXAMPLES_2["cant_usdt"])
        self.c2_usdt_usd.set(EXAMPLES_2["usdt_usd"])
        self.c2_precio_usdt.set(EXAMPLES_2["precio_usdt"])
        self._suppress_events = False
        self.calculate2()
        self._save_state()

    def _clear2(self):
        self._suppress_events = True
        self.c2_cant_usdt.set("")
        self.c2_usdt_usd.set("")
        self.c2_precio_usdt.set("")
        self._suppress_events = False
        self.calculate2()
        self._save_state()

    def _copy_to_clipboard(self, text, button, attr_name):
        prev_after = getattr(self, attr_name)
        if prev_after:
            try:
                self.parent.after_cancel(prev_after)
            except Exception:
                pass

        if not text:
            button.configure(text="Completá los datos primero")
            setattr(self, attr_name, self.parent.after(1500, lambda: button.configure(text="Copiar resultado")))
            return

        try:
            self.parent.clipboard_clear()
            self.parent.clipboard_append(text)
            self.parent.update_idletasks()
        except Exception:
            pass

        button.configure(text="¡Copiado! ✓")
        setattr(self, attr_name, self.parent.after(1600, lambda: button.configure(text="Copiar resultado")))

    def _copy1(self):
        self._copy_to_clipboard(self.summary1, self.btn1_copy, "_copy1_after_id")

    def _copy2(self):
        self._copy_to_clipboard(self.summary2, self.btn2_copy, "_copy2_after_id")

    # --- Actualización manual de precios ---

    def refresh_prices_manual(self):
        if self._is_fetching:
            return
        self._is_fetching = True
        only_binance = self.only_binance_spot_var.get()
        source_txt = "Binance Spot" if only_binance else "CriptoYa y Binance Spot"
        self.btn_refresh.configure(state="disabled", text="Actualizando...")
        self.source_label.configure(text=f"Consultando cotizaciones actuales ({source_txt})...", text_color=ACCENT_YELLOW)

        cripto_keys, bridge_keys = self.get_active_keys_cb()

        def worker():
            prices = self.api_client.fetch_calculator_prices(
                cripto_keys,
                bridge_keys,
                only_binance_spot=only_binance,
            )
            self.parent.after(0, lambda: self._apply_fetched_prices(prices))

        threading.Thread(target=worker, daemon=True).start()

    def _apply_fetched_prices(self, prices):
        self._is_fetching = False
        self.btn_refresh.configure(state="normal", text="🔄 Actualizar precios")

        parts = []
        self._suppress_events = True
        try:
            usdt_ars = prices.get("usdt_ars")
            if usdt_ars:
                val = _fmt_input_rate(usdt_ars["price"], 2)
                self.c1_precio_usdt.set(val)
                self.c2_precio_usdt.set(val)
                parts.append(f"USDT: {fmt_currency(usdt_ars['price'], 2, 2)} ({usdt_ars['exchange']})")

            usdc_usdt = prices.get("usdc_usdt")
            if usdc_usdt:
                val = _fmt_input_rate(usdc_usdt["price"], 5)
                self.c1_usdc_usdt.set(val)
                parts.append(f"USDC/USDT: {val} ({usdc_usdt['exchange']})")

            usdc_usd = prices.get("usdc_usd")
            if usdc_usd:
                val = _fmt_input_rate(usdc_usd["price"], 5)
                self.c1_usdc_usd.set(val)
                parts.append(f"USDC/USD: {val} ({usdc_usd['exchange']})")

            usdt_usd = prices.get("usdt_usd")
            if usdt_usd:
                val = _fmt_input_rate(usdt_usd["price"], 5)
                self.c2_usdt_usd.set(val)
                parts.append(f"USDT/USD: {val} ({usdt_usd['exchange']})")
        finally:
            self._suppress_events = False

        self.calculate1()
        self.calculate2()
        self._save_state()

        now_str = datetime.now().strftime("%H:%M:%S")
        if parts:
            self.source_label.configure(
                text=f"Actualizado {now_str}  •  " + "  |  ".join(parts),
                text_color=ACCENT_GREEN,
            )
        else:
            self.source_label.configure(
                text=f"No se pudieron obtener cotizaciones a las {now_str}. Verificá tu conexión e intentá nuevamente.",
                text_color="#e74c3c",
            )

    # --- Persistencia automática ---

    def _schedule_save(self):
        if self._save_after_id:
            try:
                self.parent.after_cancel(self._save_after_id)
            except Exception:
                pass
        self._save_after_id = self.parent.after(350, self._save_state)

    def _save_state(self):
        self._save_after_id = None
        settings = load_settings()
        settings["calculator"] = {
            "only_binance_spot": bool(self.only_binance_spot_var.get()),
            "c1": {
                "cant_usdt": self.c1_cant_usdt.get(),
                "usdc_usdt": self.c1_usdc_usdt.get(),
                "usdc_usd": self.c1_usdc_usd.get(),
                "precio_usdt": self.c1_precio_usdt.get(),
            },
            "c2": {
                "cant_usdt": self.c2_cant_usdt.get(),
                "usdt_usd": self.c2_usdt_usd.get(),
                "precio_usdt": self.c2_precio_usdt.get(),
            },
        }
        save_settings(settings)
        self._flash_saved()

    def _flash_saved(self):
        if self._flash_after_id:
            try:
                self.parent.after_cancel(self._flash_after_id)
            except Exception:
                pass
        self.autosave_badge.configure(border_color=ACCENT_GREEN)
        self._flash_after_id = self.parent.after(
            650, lambda: self.autosave_badge.configure(border_color=BORDER_COLOR)
        )

    def _load_state(self):
        settings = load_settings()
        calc = settings.get("calculator")

        self._suppress_events = True
        try:
            if isinstance(calc, dict) and ("c1" in calc or "c2" in calc):
                self.only_binance_spot_var.set(bool(calc.get("only_binance_spot", True)))
                c1 = calc.get("c1", {})
                c2 = calc.get("c2", {})
                self.c1_cant_usdt.set(str(c1.get("cant_usdt", "")))
                self.c1_usdc_usdt.set(str(c1.get("usdc_usdt", "")))
                self.c1_usdc_usd.set(str(c1.get("usdc_usd", "")))
                self.c1_precio_usdt.set(str(c1.get("precio_usdt", "")))

                self.c2_cant_usdt.set(str(c2.get("cant_usdt", "")))
                self.c2_usdt_usd.set(str(c2.get("usdt_usd", "")))
                self.c2_precio_usdt.set(str(c2.get("precio_usdt", "")))
            else:
                self.c1_cant_usdt.set(EXAMPLES_1["cant_usdt"])
                self.c1_usdc_usdt.set(EXAMPLES_1["usdc_usdt"])
                self.c1_usdc_usd.set(EXAMPLES_1["usdc_usd"])
                self.c1_precio_usdt.set(EXAMPLES_1["precio_usdt"])

                self.c2_cant_usdt.set(EXAMPLES_2["cant_usdt"])
                self.c2_usdt_usd.set(EXAMPLES_2["usdt_usd"])
                self.c2_precio_usdt.set(EXAMPLES_2["precio_usdt"])
        finally:
            self._suppress_events = False
