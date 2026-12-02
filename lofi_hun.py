import sys
import random
import math
import os
import sqlite3
import calendar
import ctypes
import ctypes.wintypes
import json
import os
import urllib.error
import urllib.request
from datetime import datetime, timedelta
from PyQt6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QLabel, QPushButton, QHBoxLayout,
    QListWidget, QListWidgetItem, QFileDialog, QComboBox, QMessageBox,
    QAbstractItemView, QSystemTrayIcon, QMenu, QDialog, QLineEdit,
    QFormLayout, QScrollArea, QFrame, QProgressBar
)
from PyQt6.QtCore import (
    Qt, QTimer, QTime, QPoint, QVariantAnimation, QRectF, QUrl, QRect, QSize,
    QAbstractNativeEventFilter, QMarginsF, QObject, QThread, pyqtSignal
)
from PyQt6.QtGui import (
    QPainter, QColor, QPen, QBrush, QPainterPath, QIcon, QGuiApplication, QPolygon,
    QPixmap, QImage, QPdfWriter, QPageSize, QPageLayout
)
from PyQt6.QtMultimedia import QMediaPlayer, QAudioOutput, QSoundEffect

def get_app_icon() -> QIcon:
    base_dir = sys._MEIPASS if hasattr(sys, "_MEIPASS") else os.path.dirname(os.path.abspath(__file__))
    icon_path = os.path.join(base_dir, "icon.ico")
    return QIcon(icon_path) if os.path.exists(icon_path) else QIcon()

class LofiOrb(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowIcon(get_app_icon())
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.room_manager_dialog = None
        self.leaderboard_dialog = None
        self.size = 350
        self.mini_size = 140
        self.current_window_size = self.size
        self.setFixedSize(self.current_window_size, self.current_window_size)
        self.window_opacity = 1.0
        
        self.seasons = ["MONSOON", "AUTUMN", "WINTER", "SPRING", "SUMMER"]
        self.current_season_idx = 0
        
        self.sound_files = {
            "MONSOON": "sounds/monsoon.mp3", "AUTUMN": "sounds/autumn.mp3",
            "WINTER": "sounds/winter.mp3", "SPRING": "sounds/spring.mp3", "SUMMER": "sounds/summer.mp3"
        }
        
        # Timer & Tracking Variables
        self.total_pomo_time = 25 * 60
        self.pomo_time_left = self.total_pomo_time
        self.is_pomo_running = False
        self.is_focus_mode = True
        self.is_mini_mode = False
        self.drag_pos = QPoint()
        self.focus_duration = 25 * 60
        self.rest_duration = 5 * 60
        self.custom_focus_mins = 25
        self.custom_rest_mins = 5
        self.in_attic = False
        self.attic_offset = 0.0
        
        # View State
        self.current_view = "TIMER"
        self.slide_offset = 0.0
        
        # Dual-Level Garden Data
        self.garden_date = self.get_current_logical_date()
        self.garden_tab = "D"
        self.active_dates = []
        self.active_minutes = []
        self.in_basement = False
        self.basement_offset = 0.0
        
        self.init_db()

        base_dir = os.path.dirname(os.path.abspath(self.db_path))
        self.friend_sync = FriendSyncClient(base_dir, self)
        self.friend_sync.sync_error.connect(lambda err: print(f"[FriendSync] {err}"))

        self.sync_timer = QTimer(self)
        self.sync_timer.timeout.connect(self.trigger_friend_sync)
        self.sync_timer.start(90_000)
        QTimer.singleShot(1500, self.trigger_friend_sync)
        
        # Animations
        self.focus_anim = QVariantAnimation(self)
        self.focus_anim.setDuration(500)
        self.focus_anim.valueChanged.connect(self.animate_focus)

        self.window_anim = QVariantAnimation(self)
        self.window_anim.setDuration(400)
        self.window_anim.valueChanged.connect(self.animate_window_size)
        
        self.slide_anim = QVariantAnimation(self)
        self.slide_anim.setDuration(400)
        self.slide_anim.valueChanged.connect(self.animate_slide)

        self.basement_anim = QVariantAnimation(self)
        self.basement_anim.setDuration(400)
        self.basement_anim.valueChanged.connect(self.animate_basement)
        self.attic_anim = QVariantAnimation(self)
        self.attic_anim.setDuration(400)
        self.attic_anim.valueChanged.connect(self.animate_attic)

        # Audio Engine
        self.player = QMediaPlayer()
        self.audio_output = QAudioOutput()
        self.player.setAudioOutput(self.audio_output)
        self.current_volume = 0.4
        self.audio_output.setVolume(self.current_volume)
        self.is_audio_muted = False
        self.player.mediaStatusChanged.connect(self.check_audio_loop)

        self.particles = []
        self.reset_particles()
        
        self.init_ui()
        
        self.clock_timer = QTimer(self)
        self.clock_timer.timeout.connect(self.update_clock)
        self.clock_timer.start(1000)
        
        self.particle_timer = QTimer(self)
        self.particle_timer.timeout.connect(self.update_particles)
        self.particle_timer.start(30) 
        
        self.play_season_audio()
        
        # Initialize the BoomBot
        self.bot = BoomBot(self)
        self.bot.current_season = self.seasons[self.current_season_idx] # <--- ADD THIS LINE
        self.bot.show()
        self.pinned_snips = []
        self.snip_overlay = None
        self.is_snipping = False
        self.stash_gallery = None
        self.hotkey_filter = None

    # --- DATABASE LOGIC ---
    def get_current_logical_date(self):
        now = datetime.now()
        if now.hour < 4: now -= timedelta(days=1)
        return now.date()

    def init_db(self):
        if getattr(sys, 'frozen', False):
            base_dir = os.path.dirname(sys.executable)
        else:
            base_dir = os.path.dirname(os.path.abspath(__file__))
            
        self.db_path = os.path.join(base_dir, "zen_garden.db")
        self.stash_dir = os.path.join(base_dir, "stash_cache")
        os.makedirs(self.stash_dir, exist_ok=True)
        self.conn = sqlite3.connect(self.db_path)
        self.cursor = self.conn.cursor()
        self.cursor.execute("CREATE TABLE IF NOT EXISTS daily_focus (date TEXT PRIMARY KEY, minutes INTEGER)")
        self.conn.commit()

    def add_focus_minutes(self, minutes):
        if minutes <= 0: return
        date_str = self.get_current_logical_date().strftime("%Y-%m-%d")
        self.cursor.execute("SELECT minutes FROM daily_focus WHERE date = ?", (date_str,))
        row = self.cursor.fetchone()
        if row: 
            self.cursor.execute("UPDATE daily_focus SET minutes = minutes + ? WHERE date = ?", (minutes, date_str))
        else: 
            self.cursor.execute("INSERT INTO daily_focus (date, minutes) VALUES (?, ?)", (date_str, minutes))
        self.conn.commit()
        
    def get_minutes_for_date(self, target_date):
        date_str = target_date.strftime("%Y-%m-%d")
        self.cursor.execute("SELECT minutes FROM daily_focus WHERE date = ?", (date_str,))
        row = self.cursor.fetchone()
        return row[0] if row else 0

    # --- UI SETUP ---
    def init_ui(self):
        self.analytics_container = QWidget(self)
        self.analytics_container.setFixedSize(self.size, self.size)
        self.analytics_container.move(-self.size, 0)
        
        self.timer_container = QWidget(self)
        self.timer_container.setFixedSize(self.size, self.size)
        self.timer_container.move(0, 0)
        
        self.garden_container = QWidget(self)
        self.garden_container.setFixedSize(self.size, self.size)
        self.garden_container.move(self.size, 0)
        
        self.basement_container = QWidget(self)
        self.basement_container.setFixedSize(self.size, self.size)
        self.basement_container.move(self.size, self.size)
        self.attic_container = QWidget(self)
        self.attic_container.setFixedSize(self.size, self.size)
        self.attic_container.move(0, -self.size)

        self.setup_attic_ui()
        
        self.setup_analytics_ui()
        self.setup_timer_ui()
        self.setup_garden_ui()
        
        self.nav_left = self.create_main_nav_btn("<", 10, self.on_nav_left_clicked)
        self.nav_right = self.create_main_nav_btn(">", self.size - 30, self.on_nav_right_clicked)
        self.nav_up = QPushButton("▲", self)
        self.nav_up.setGeometry(self.size // 2 - 15, 8, 30, 20)
        self.nav_up.setCursor(Qt.CursorShape.PointingHandCursor)
        self.nav_up.setStyleSheet("background: transparent; color: #a9b1d6; font-size: 14px; font-weight: bold; border: none;")
        self.nav_up.clicked.connect(self.toggle_attic)

    def create_main_nav_btn(self, text, x_pos, callback):
        btn = QPushButton(text, self)
        btn.setGeometry(x_pos, self.size // 2 - 15, 20, 30)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setStyleSheet("background: transparent; color: #a9b1d6; font-size: 16px; font-weight: bold; border: none;")
        btn.clicked.connect(callback)
        return btn

    def on_nav_left_clicked(self):
        if self.current_view == "TIMER": self.switch_view("ANALYTICS")
        elif self.current_view == "GARDEN": self.switch_view("TIMER")

    def on_nav_right_clicked(self):
        if self.current_view == "TIMER": self.switch_view("GARDEN")
        elif self.current_view == "ANALYTICS": self.switch_view("TIMER")

    def setup_analytics_ui(self):
        layout = QVBoxLayout(self.analytics_container)
        layout.setContentsMargins(40, 40, 40, 40)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)

        title = QLabel("BAMBOO FOREST")
        title.setStyleSheet("color: #a9b1d6; font-size: 13px; font-weight: bold; letter-spacing: 3px;")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title)
        
        stats_lbl = QLabel("PAST 7 DAYS")
        stats_lbl.setStyleSheet("color: #10b981; font-size: 11px; font-weight: bold; letter-spacing: 1px;")
        stats_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(stats_lbl)

        squad_btn = self.create_button("SQUADS", self.open_friend_leaderboard)
        squad_btn.setFixedWidth(90)
        layout.addSpacing(6)
        layout.addWidget(squad_btn, alignment=Qt.AlignmentFlag.AlignHCenter)
        
        layout.addStretch()

    def setup_timer_ui(self):
        layout = QVBoxLayout(self.timer_container)
        layout.setContentsMargins(50, 40, 50, 40)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.title_lbl = QLabel("MIDNIGHT ORB")
        self.title_lbl.setStyleSheet("color: #a9b1d6; font-size: 11px; font-weight: bold; letter-spacing: 2px;")
        self.title_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.title_lbl)
        layout.addSpacing(10)

        self.clock_lbl = QLabel("00:00")
        self.clock_lbl.setStyleSheet("color: #ffb347; font-size: 50px; font-weight: bold; font-family: 'Consolas';")
        self.clock_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.clock_lbl)
        layout.addSpacing(10)

        self.pomo_status = QLabel("FOCUS")
        self.pomo_status.setStyleSheet("color: #ff6b6b; font-size: 13px; font-weight: bold; letter-spacing: 4px;")
        self.pomo_status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.pomo_status)
        
        self.pomo_lbl = QLabel("25:00")
        self.pomo_lbl.setStyleSheet("color: #ff6b6b; font-size: 32px; font-weight: bold; font-family: 'Consolas';")
        self.pomo_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.pomo_lbl)

        self.mini_season_btn = QPushButton(f"✦ {self.seasons[self.current_season_idx][:3]} ✦")
        self.mini_season_btn.setStyleSheet("background: transparent; color: #a9b1d6; border: none; font-size: 10px; font-weight: bold; letter-spacing: 2px;")
        self.mini_season_btn.clicked.connect(self.cycle_season)
        self.mini_season_btn.hide()
        layout.addWidget(self.mini_season_btn)

        self.time_adjust_widget = QWidget()
        ta_layout = QHBoxLayout(self.time_adjust_widget)
        ta_layout.setContentsMargins(0, 0, 0, 0)
        ta_layout.addWidget(self.create_button("- 5m", lambda: self.adjust_time(-5)))
        ta_layout.addWidget(self.create_button("+ 5m", lambda: self.adjust_time(5)))
        layout.addWidget(self.time_adjust_widget)
        layout.addSpacing(5)

        self.pomo_btn_widget = QWidget()
        pb_layout = QHBoxLayout(self.pomo_btn_widget)
        pb_layout.setContentsMargins(0, 0, 0, 0)
        self.start_btn = self.create_button("START", self.toggle_pomo)
        self.reset_btn = self.create_button("SAVE && QUIT", self.reset_pomo)
        pb_layout.addWidget(self.start_btn)
        pb_layout.addWidget(self.reset_btn)
        layout.addWidget(self.pomo_btn_widget)
        layout.addSpacing(5)

        self.util_widget = QWidget()
        u_layout = QHBoxLayout(self.util_widget)
        u_layout.setContentsMargins(0, 0, 0, 0)
        self.season_btn = self.create_button(f"S: {self.seasons[self.current_season_idx]}", self.cycle_season)
        self.audio_btn = self.create_button("🎵 ON", self.toggle_audio)
        self.snip_btn = self.create_button("📌 SNIP", self.start_snip)
        self.close_btn = self.create_button("CLOSE", self.close)
        u_layout.addWidget(self.season_btn)
        u_layout.addWidget(self.audio_btn)
        u_layout.addWidget(self.snip_btn)
        u_layout.addWidget(self.close_btn)
        layout.addWidget(self.util_widget)

    def setup_garden_ui(self):
        layout = QVBoxLayout(self.garden_container)
        layout.setContentsMargins(20, 25, 20, 25)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)

        tabs_widget = QWidget()
        tabs_layout = QHBoxLayout(tabs_widget)
        tabs_layout.setContentsMargins(0,0,0,0)
        tabs_layout.setSpacing(10)
        
        self.tab_btns = {}
        for tab in ["D", "W", "M", "Y"]:
            btn = QPushButton(tab)
            btn.setFixedSize(24, 24)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda checked, t=tab: self.set_garden_tab(t))
            self.tab_btns[tab] = btn
            tabs_layout.addWidget(btn)
        layout.addWidget(tabs_widget, alignment=Qt.AlignmentFlag.AlignCenter)
        layout.addSpacing(5)

        picker_widget = QWidget()
        picker_layout = QHBoxLayout(picker_widget)
        picker_layout.setContentsMargins(0,0,0,0)
        prev_btn = self.create_picker_arrow("◄", lambda: self.shift_garden_date(-1))
        self.date_lbl = QLabel("")
        self.date_lbl.setStyleSheet("color: #ffb347; font-size: 13px; font-weight: bold; font-family: 'Consolas';")
        self.date_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        next_btn = self.create_picker_arrow("►", lambda: self.shift_garden_date(1))
        picker_layout.addWidget(prev_btn)
        picker_layout.addWidget(self.date_lbl)
        picker_layout.addWidget(next_btn)
        layout.addWidget(picker_widget)
        
        layout.addStretch()
        
        self.garden_stats_lbl = QLabel("")
        self.garden_stats_lbl.setStyleSheet("color: #10b981; font-size: 11px; font-weight: bold; letter-spacing: 1px;")
        self.garden_stats_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.garden_stats_lbl)
        
        self.overflow_btn = QPushButton("▼ EXPLORE ROOTS ▼")
        self.overflow_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.overflow_btn.setStyleSheet("background: transparent; color: #ffb347; font-size: 11px; font-weight: bold; letter-spacing: 2px; border: none;")
        self.overflow_btn.clicked.connect(lambda: self.toggle_basement())
        layout.addWidget(self.overflow_btn, alignment=Qt.AlignmentFlag.AlignCenter)
        
        b_layout = QVBoxLayout(self.basement_container)
        b_layout.setContentsMargins(20, 30, 20, 30)
        
        self.return_btn = QPushButton("▲ BACK TO SHELVES ▲")
        self.return_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.return_btn.setStyleSheet("background: transparent; color: #a9b1d6; font-size: 11px; font-weight: bold; letter-spacing: 2px; border: none;")
        self.return_btn.clicked.connect(lambda: self.toggle_basement())
        b_layout.addWidget(self.return_btn, alignment=Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)
        
        b_layout.addStretch()
        
        self.basement_stats_lbl = QLabel("")
        self.basement_stats_lbl.setStyleSheet("color: #ffb347; font-size: 13px; font-weight: bold; font-family: 'Consolas'; letter-spacing: 1px;")
        self.basement_stats_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        b_layout.addWidget(self.basement_stats_lbl)
        
        self.update_garden_data()
    
    def setup_attic_ui(self):
        layout = QVBoxLayout(self.attic_container)
        layout.setContentsMargins(48, 34, 48, 22)
        layout.setSpacing(8)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)

        title = QLabel("POMODORO")
        title.setStyleSheet("color: #a9b1d6; font-size: 13px; font-weight: bold; letter-spacing: 3px;")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title)
        layout.addSpacing(4)

        # 2x2 Quick Presets (Row 1 & Row 2)
        for pair in [[(25, 5), (60, 30)], [(90, 30), (120, 30)]]:
            row = QHBoxLayout()
            row.setSpacing(8)
            for f_m, r_m in pair:
                btn = self.create_button(f"{f_m}m / {r_m}m", lambda _, f=f_m, r=r_m: self.apply_pomo_preset(f, r))
                row.addWidget(btn)
            layout.addLayout(row)

        layout.addSpacing(6)

        # Custom Focus Row
        f_row = QHBoxLayout()
        f_tag = QLabel("FOCUS")
        f_tag.setStyleSheet("color: #ff6b6b; font-size: 11px; font-weight: bold; letter-spacing: 2px; min-width: 50px;")
        f_dec = self.create_button("-", lambda: self.adjust_custom_pomo("focus", -5))
        f_dec.setFixedSize(26, 24)
        self.custom_focus_lbl = QLabel(f"{self.custom_focus_mins}m")
        self.custom_focus_lbl.setStyleSheet("color: #ff6b6b; font-size: 14px; font-weight: bold; font-family: 'Consolas'; min-width: 42px;")
        self.custom_focus_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        f_inc = self.create_button("+", lambda: self.adjust_custom_pomo("focus", 5))
        f_inc.setFixedSize(26, 24)
        f_row.addWidget(f_tag)
        f_row.addStretch()
        f_row.addWidget(f_dec)
        f_row.addWidget(self.custom_focus_lbl)
        f_row.addWidget(f_inc)
        layout.addLayout(f_row)

        # Custom Rest Row
        r_row = QHBoxLayout()
        r_tag = QLabel("REST")
        r_tag.setStyleSheet("color: #10b981; font-size: 11px; font-weight: bold; letter-spacing: 2px; min-width: 50px;")
        r_dec = self.create_button("-", lambda: self.adjust_custom_pomo("rest", -1))
        r_dec.setFixedSize(26, 24)
        self.custom_rest_lbl = QLabel(f"{self.custom_rest_mins}m")
        self.custom_rest_lbl.setStyleSheet("color: #10b981; font-size: 14px; font-weight: bold; font-family: 'Consolas'; min-width: 42px;")
        self.custom_rest_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        r_inc = self.create_button("+", lambda: self.adjust_custom_pomo("rest", 1))
        r_inc.setFixedSize(26, 24)
        r_row.addWidget(r_tag)
        r_row.addStretch()
        r_row.addWidget(r_dec)
        r_row.addWidget(self.custom_rest_lbl)
        r_row.addWidget(r_inc)
        layout.addLayout(r_row)

        layout.addSpacing(4)
        apply_btn = self.create_button("APPLY CUSTOM", lambda: self.apply_pomo_preset(self.custom_focus_mins, self.custom_rest_mins))
        layout.addWidget(apply_btn)

        layout.addStretch()

        back_btn = QPushButton("▼")
        back_btn.setFixedSize(30, 20)
        back_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        back_btn.setStyleSheet("background: transparent; color: #a9b1d6; font-size: 14px; font-weight: bold; border: none;")
        back_btn.clicked.connect(self.toggle_attic)
        layout.addWidget(back_btn, alignment=Qt.AlignmentFlag.AlignCenter)

    def adjust_custom_pomo(self, target, delta):
        if target == "focus":
            self.custom_focus_mins = max(5, min(240, self.custom_focus_mins + delta))
            self.custom_focus_lbl.setText(f"{self.custom_focus_mins}m")
        else:
            self.custom_rest_mins = max(1, min(60, self.custom_rest_mins + delta))
            self.custom_rest_lbl.setText(f"{self.custom_rest_mins}m")

    def apply_pomo_preset(self, focus_mins, rest_mins):
        self.focus_duration = focus_mins * 60
        self.rest_duration = rest_mins * 60
        self.custom_focus_mins = focus_mins
        self.custom_rest_mins = rest_mins
        self.custom_focus_lbl.setText(f"{focus_mins}m")
        self.custom_rest_lbl.setText(f"{rest_mins}m")
        self.reset_pomo()
        self.toggle_attic()
        self.show_status_feedback(f"SET {focus_mins}/{rest_mins}M")

    def toggle_attic(self):
        if self.is_mini_mode or self.current_view != "TIMER":
            return
        self.in_attic = not self.in_attic
        self.attic_anim.stop()
        self.attic_anim.setStartValue(self.attic_offset)
        self.attic_anim.setEndValue(float(self.size) if self.in_attic else 0.0)

        if self.in_attic:
            self.nav_up.hide()
            self.nav_left.hide()
            self.nav_right.hide()
        else:
            self.nav_up.show()
            self.nav_left.show()
            self.nav_right.show()

        self.attic_anim.start()

    def animate_attic(self, val):
        self.attic_offset = float(val)
        self.timer_container.move(int(-self.slide_offset), int(self.attic_offset))
        self.attic_container.move(int(-self.slide_offset), int(self.attic_offset - self.size))
        self.update()    

    def create_picker_arrow(self, text, callback):
        btn = QPushButton(text)
        btn.setFixedSize(20, 20)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setStyleSheet("background: transparent; color: #a9b1d6; font-size: 14px; font-weight: bold; border: none;")
        btn.clicked.connect(callback)
        return btn

    def create_button(self, text, callback):
        btn = QPushButton(text)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setStyleSheet("""
            QPushButton { background-color: rgba(42, 42, 53, 200); color: #a9b1d6; border: 2px solid #444; border-radius: 12px; padding: 6px 0px; font-family: 'Consolas'; font-weight: bold; font-size: 11px; }
            QPushButton:hover { background-color: rgba(63, 63, 78, 255); border: 2px solid #ffb347; color: #ffb347; }
        """)
        btn.clicked.connect(callback)
        return btn

    # --- GARDEN NAVIGATION & DATA ---
    def set_garden_tab(self, tab_id):
        self.garden_tab = tab_id
        self.update_garden_data()

    def shift_garden_date(self, delta):
        if self.garden_tab == "D":
            new_date = self.garden_date + timedelta(days=delta)
            if new_date.month != self.garden_date.month:
                _, last_day = calendar.monthrange(self.garden_date.year, self.garden_date.month)
                self.garden_date = self.garden_date.replace(day=1 if delta > 0 else last_day)
            else:
                self.garden_date = new_date
        elif self.garden_tab == "W":
            new_date = self.garden_date + timedelta(days=delta * 7)
            if new_date.month != self.garden_date.month:
                _, last_day = calendar.monthrange(self.garden_date.year, self.garden_date.month)
                self.garden_date = self.garden_date.replace(day=1 if delta > 0 else last_day)
            else:
                self.garden_date = new_date
        elif self.garden_tab == "M":
            m = self.garden_date.month - 1 + delta
            y = self.garden_date.year + m // 12
            self.garden_date = self.garden_date.replace(year=y, month=m % 12 + 1, day=1)
        elif self.garden_tab == "Y":
            self.garden_date = self.garden_date.replace(year=self.garden_date.year + delta)
        self.update_garden_data()

    def update_garden_data(self):
        d = self.garden_date
        if self.garden_tab == "D":
            self.active_dates = [d]
            self.date_lbl.setText(d.strftime("%b %d, %Y").upper())
        elif self.garden_tab == "W":
            start = d - timedelta(days=d.weekday())
            end = start + timedelta(days=6)
            self.active_dates = [start + timedelta(days=i) for i in range(7)]
            if start.month == end.month:
                self.date_lbl.setText(f"{start.strftime('%b %d')}-{end.strftime('%d')}, {start.year}".upper())
            else:
                self.date_lbl.setText(f"{start.strftime('%b %d')}-{end.strftime('%b %d')}, {start.year}".upper())
        elif self.garden_tab == "M":
            _, days = calendar.monthrange(d.year, d.month)
            self.active_dates = [d.replace(day=i+1) for i in range(days)]
            self.date_lbl.setText(d.strftime("%B %Y").upper())
        elif self.garden_tab == "Y":
            start = d.replace(month=1, day=1)
            days = 366 if calendar.isleap(d.year) else 365
            self.active_dates = [start + timedelta(days=i) for i in range(days)]
            self.date_lbl.setText(f"{d.year}")
            
        self.active_minutes = [self.get_minutes_for_date(date) for date in self.active_dates]
        
        for tab_name, btn in self.tab_btns.items():
            if tab_name == self.garden_tab:
                btn.setStyleSheet("background-color: #ffb347; color: #1d110d; font-weight: bold; border-radius: 4px;")
            else:
                btn.setStyleSheet("background-color: rgba(255, 255, 255, 30); color: #a9b1d6; font-weight: bold; border-radius: 4px;")
                
        total_pots = max(1, math.ceil(self.active_minutes[0] / 100)) if self.garden_tab == "D" and self.active_minutes[0] > 0 else len(self.active_dates)
        if total_pots > 12:
            self.overflow_btn.show()
        else:
            self.overflow_btn.hide()
            if self.in_basement:
                self.in_basement = False
                self.basement_anim.stop()
                self.basement_offset = 0.0
                
        t_mins = sum(self.active_minutes)
        t_lotuses = sum(m // 100 for m in self.active_minutes)
        self.garden_stats_lbl.setText(f"FOCUS: {t_mins} MINS")
        self.basement_stats_lbl.setText(f"{t_mins} TOTAL MINUTES\n{t_lotuses} GOLDEN LOTUSES")
        self.update()

    # --- ANIMATIONS (Slide & Basement) ---
    def switch_view(self, target_view):
        if self.current_view == target_view or self.is_mini_mode: return
        
        if self.current_view == "GARDEN" and target_view == "TIMER" and self.in_basement:
            self.toggle_basement()
            
        self.current_view = target_view
        self.slide_anim.stop()
        
        target_val = {"ANALYTICS": -1.0, "TIMER": 0.0, "GARDEN": 1.0}[target_view]
        current_val = self.slide_offset / self.size
        
        self.slide_anim.setStartValue(current_val)
        self.slide_anim.setEndValue(target_val)
        
        if target_view == "TIMER":
            self.nav_up.show()
            self.nav_left.show()
            self.nav_right.show()
        elif target_view == "GARDEN":
            self.nav_up.hide()
            self.nav_left.show()
            self.nav_right.hide()
            self.update_garden_data()
        elif target_view == "ANALYTICS":
            self.nav_up.hide()
            self.nav_left.hide()
            self.nav_right.show()
            
        self.slide_anim.start()

    def animate_slide(self, val):
        self.slide_offset = float(val) * self.size
        self.timer_container.move(int(-self.slide_offset), int(self.attic_offset))
        self.attic_container.move(int(-self.slide_offset), int(self.attic_offset - self.size))
        self.garden_container.move(int(self.size - self.slide_offset), int(-self.basement_offset))
        self.basement_container.move(int(self.size - self.slide_offset), int(self.size - self.basement_offset))
        self.analytics_container.move(int(-self.size - self.slide_offset), 0)
        self.update()

    def toggle_basement(self):
        self.in_basement = not self.in_basement
        self.basement_anim.stop()
        self.basement_anim.setStartValue(self.basement_offset)
        self.basement_anim.setEndValue(float(self.size) if self.in_basement else 0.0)
        self.basement_anim.start()

    def animate_basement(self, val):
        self.basement_offset = float(val)
        self.garden_container.move(int(self.size - self.slide_offset), int(-self.basement_offset))
        self.basement_container.move(int(self.size - self.slide_offset), int(self.size - self.basement_offset))
        self.update()

    # --- CORE TIMER LOGIC ---
    def adjust_time(self, minutes):
        new_time = self.total_pomo_time + (minutes * 60)
        if new_time >= 60: 
            self.total_pomo_time = new_time
            self.pomo_time_left = self.total_pomo_time
            self.update_pomo_label()

    def update_pomo_label(self):
        m = self.pomo_time_left // 60
        s = self.pomo_time_left % 60
        self.pomo_lbl.setText(f"{m:02d}:{s:02d}")

    def update_clock(self):
        self.clock_lbl.setText(QTime.currentTime().toString("HH:mm"))
        if self.is_pomo_running:
            if self.pomo_time_left > 0:
                self.pomo_time_left -= 1
                self.update_pomo_label()
                
                # 5-minute warning trigger
                if self.is_focus_mode and self.pomo_time_left == 5 * 60:
                    self.bot.speak("5 mins left! òwó")
            else:
                try:
                    self.is_pomo_running = False
                    if self.is_focus_mode:
                        self.add_focus_minutes(int(self.total_pomo_time // 60))
                        self.update_garden_data() 
                        self.trigger_friend_sync()

                    if self.is_mini_mode: self.toggle_mini_mode()
                    self.is_focus_mode = not self.is_focus_mode
                    self.trigger_friend_sync()
                    self.total_pomo_time = self.focus_duration if self.is_focus_mode else self.rest_duration
                    self.pomo_time_left = self.total_pomo_time
                    
                    if not self.is_focus_mode:
                        self.pomo_status.setText("REST")
                        self.pomo_status.setStyleSheet("color: #10b981; font-size: 24px; font-weight: bold; letter-spacing: 4px;")
                        self.bot.is_focusing = False # Update bot eye to green
                    else:
                        self.bot.is_focusing = True
                    
                    self.start_btn.setText("START")
                    self.update_pomo_label()
                    self.trigger_focus_animation()
                except Exception as e:
                    print(f"CRASH PREVENTED in update_clock: {e}")
                    
            self.update()
    
    def toggle_pomo(self, *args):
        self.is_pomo_running = not self.is_pomo_running
        self.start_btn.setText("PAUSE" if self.is_pomo_running else "START")
        
        if not self.is_pomo_running:
            self.bot.speak("Paused zZz...")
        elif self.is_focus_mode:
            self.bot.speak("Let's go! òwó")
            
        self.trigger_focus_animation()
        self.trigger_friend_sync()

    def reset_pomo(self, *args):
        try:
            if self.is_focus_mode:
                elapsed_seconds = self.total_pomo_time - self.pomo_time_left
                minutes_to_save = int(round(elapsed_seconds / 60.0)) 
                if minutes_to_save > 0:
                    self.add_focus_minutes(minutes_to_save)
                    self.update_garden_data() 
                    self.repaint() 
                    
            self.is_pomo_running = False
            self.is_focus_mode = True
            self.total_pomo_time = self.focus_duration
            self.pomo_time_left = self.total_pomo_time
            self.start_btn.setText("START")
            self.pomo_status.setText("FOCUS")
            self.pomo_status.setStyleSheet("color: #ff6b6b; font-size: 24px; font-weight: bold; letter-spacing: 4px;")
            self.bot.is_focusing = True # Reset bot eye to red
            self.trigger_friend_sync()
            self.update_pomo_label()
            self.trigger_focus_animation()
            self.update()
        except Exception as e:
            print(f"CRASH PREVENTED in reset_pomo: {e}")

    # --- DRAWING THE GARDENS ---
    def draw_garden_shelves(self, painter):
        if self.garden_tab == "D":
            mins = self.active_minutes[0]
            num_pots = max(1, math.ceil(mins / 100)) if mins > 0 else 1
            if num_pots <= 4: shelf_ys = [220]
            elif num_pots <= 8: shelf_ys = [150, 240]
            else: shelf_ys = [120, 190, 260]
        elif self.garden_tab == "W":
            shelf_ys = [150, 240]
        else:
            shelf_ys = [120, 190, 260]
            
        for y in shelf_ys:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(QColor(139, 90, 43))) 
            painter.drawRect(40, y, 270, 8)
            painter.setBrush(QBrush(QColor(101, 67, 33))) 
            painter.drawRect(40, y + 8, 270, 4)

    def draw_garden_pots(self, painter):
        today = self.get_current_logical_date()
        spacing = 65
        if self.garden_tab == "D":
            mins = self.active_minutes[0]
            num_pots = max(1, math.ceil(mins / 100)) if mins > 0 else 1
            shelf_ys = [220] if num_pots <= 4 else [150, 240] if num_pots <= 8 else [120, 190, 260]
            for i in range(min(12, num_pots)):
                row, col = i // 4, i % 4
                pots_in_row = min(4, num_pots - row * 4)
                start_x = self.size // 2 - ((pots_in_row - 1) * spacing) / 2
                pot_mins = max(0, min(100, mins - (i * 100)))
                self.draw_potted_plant(painter, int(start_x + (col * spacing)), shelf_ys[row], min(4, pot_mins // 25), self.active_dates[0] == today)
        elif self.garden_tab == "W":
            shelf_ys = [150, 240]
            for i in range(7):
                row = 0 if i < 4 else 1
                col = i if row == 0 else i - 4
                pots_in_row = 4 if row == 0 else 3
                start_x = self.size // 2 - ((pots_in_row - 1) * spacing) / 2
                mins = self.active_minutes[i]
                self.draw_potted_plant(painter, int(start_x + (col * spacing)), shelf_ys[row], min(4, mins // 25) if mins > 0 else 0, self.active_dates[i] == today)
        else: 
            shelf_ys = [120, 190, 260]
            earned_days = [(d, m) for d, m in zip(self.active_dates, self.active_minutes) if m > 0]
            for i in range(min(12, len(earned_days))):
                row, col = i // 4, i % 4
                start_x = self.size // 2 - (1.5 * spacing)
                date_obj, mins = earned_days[i]
                self.draw_potted_plant(painter, int(start_x + (col * spacing)), shelf_ys[row], min(4, mins // 25), date_obj == today)

    def draw_potted_plant(self, painter, x, y, level, is_today):
        painter.save()
        painter.translate(x, y)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor(204, 102, 51)))
        
        pot_path = QPainterPath()
        pot_path.moveTo(-11, -5)
        pot_path.lineTo(11, -5)
        pot_path.lineTo(7, 5)
        pot_path.lineTo(-7, 5)
        painter.drawPath(pot_path)
        
        painter.drawRect(-13, -9, 26, 4)
        painter.setBrush(QBrush(QColor(50, 30, 15)))
        painter.drawEllipse(-10, -10, 20, 4)

        if level > 0:
            pen = QPen(QColor(139, 195, 74, 230))
            pen.setWidth(2)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            stem_height = int(min(25, 5 + (level * 5)))
            painter.drawLine(0, -10, 0, -10 - stem_height)

            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(QColor(168, 228, 160, 240)))
            if level >= 1: painter.drawEllipse(2, -18, 5, 3)
            if level >= 2: painter.drawEllipse(-7, -24, 5, 3)
            if level >= 3: painter.drawEllipse(2, -30, 5, 3)
            
            if level >= 4:
                flowers = ["🌸", "🌻", "🌺", "🌷", "🪷"]
                flower_idx = (abs(int(x)) * 37 + abs(int(y)) * 13) % len(flowers)
                flower = flowers[flower_idx]  
                font = painter.font()
                font.setPointSize(16) 
                painter.setFont(font)
                painter.setPen(QColor(255, 255, 255))
                rect = QRectF(-20, -10 - stem_height - 25, 40, 40)
                painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, flower)

        if is_today:
            painter.setPen(QPen(QColor(255, 255, 255, 150), 1, Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(-16, -14, 32, 22)
        painter.restore()

    def draw_ancient_tree(self, painter, total_mins):
        center = self.size / 2
        bottom = self.size - 60 
        scale = min(1.0, total_mins / 3000.0) 
        
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor(60, 40, 20)))
        trunk_w = 6 + (24 * scale)
        height = 40 + (120 * scale)
        
        path = QPainterPath()
        path.moveTo(center - trunk_w - 20*scale, bottom)
        path.quadTo(center - trunk_w, bottom - 10, center - trunk_w, bottom - height/2)
        path.lineTo(center + trunk_w, bottom - height/2)
        path.quadTo(center + trunk_w, bottom - 10, center + trunk_w + 20*scale, bottom)
        painter.drawPath(path)
        
        if total_mins > 0:
            canopy_sz = 40 + (140 * scale)
            if total_mins >= 100:
                painter.setBrush(QBrush(QColor(255, 179, 71, 30)))
                painter.drawEllipse(int(center - canopy_sz), int(bottom - height - canopy_sz), int(canopy_sz*2), int(canopy_sz*2))
            leaf_color = QColor(255, 179, 71, 220) if total_mins >= 100 else QColor(139, 195, 74, 220)
            painter.setBrush(QBrush(leaf_color))
            painter.drawEllipse(int(center - canopy_sz/2), int(bottom - height - canopy_sz/2), int(canopy_sz), int(canopy_sz))
            if total_mins >= 100:
                painter.setBrush(QBrush(QColor(255, 200, 100, 255)))
                painter.drawEllipse(int(center - canopy_sz/3), int(bottom - height - canopy_sz/3), int(canopy_sz*0.66), int(canopy_sz*0.66))

    # --- DRAWING THE BAMBOO CHART ---
    def draw_bamboo_chart(self, painter):
        today = self.get_current_logical_date()
        dates = [today - timedelta(days=i) for i in range(6, -1, -1)]
        minutes = [self.get_minutes_for_date(d) for d in dates]
        
        max_mins = max(100, max(minutes)) if minutes else 100
        bottom_y = self.size - 70
        chart_h = 160
        spacing = 35
        start_x = self.size // 2 - (3 * spacing)
        
        for i, mins in enumerate(minutes):
            x = start_x + (i * spacing)
            day_str = dates[i].strftime("%a")[0]
            painter.setPen(QColor(169, 177, 214))
            font = painter.font()
            font.setPointSize(10)
            font.setBold(True)
            painter.setFont(font)
            painter.drawText(int(x - 10), int(bottom_y + 15), 20, 20, Qt.AlignmentFlag.AlignCenter, day_str)
            
            if mins == 0:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QBrush(QColor(50, 60, 50)))
                painter.drawRect(int(x - 5), int(bottom_y - 4), 10, 4)
                continue
                
            bar_h = int((mins / max_mins) * chart_h)
            if mins >= 100:
                base_color = QColor(218, 165, 32)
                highlight = QColor(255, 200, 100)
                shadow = QColor(160, 120, 20)
            else:
                base_color = QColor(76, 175, 80)
                highlight = QColor(129, 199, 132)
                shadow = QColor(56, 142, 60)
            
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(shadow))
            painter.drawRect(int(x - 6), int(bottom_y - bar_h), 12, bar_h)
            painter.setBrush(QBrush(base_color))
            painter.drawRect(int(x - 4), int(bottom_y - bar_h), 8, bar_h)
            painter.setBrush(QBrush(highlight))
            painter.drawRect(int(x - 4), int(bottom_y - bar_h), 2, bar_h)
            
            painter.setPen(QPen(shadow, 2))
            num_segments = max(1, bar_h // 25)
            for s in range(1, num_segments + 1):
                seg_y = int(bottom_y - (s * 25))
                if seg_y > bottom_y - bar_h + 5:
                    painter.drawLine(int(x - 7), seg_y, int(x + 7), seg_y)
                    
            hours_str = f"{mins / 60.0:.1f}h"
            painter.setPen(QColor(255, 255, 255, 200))
            font.setPointSize(8)
            font.setBold(False)
            painter.setFont(font)
            painter.drawText(int(x - 20), int(bottom_y - bar_h - 22), 40, 15, Qt.AlignmentFlag.AlignCenter, hours_str)

    # --- CORE PAINT EVENT ---
    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        
        season = self.seasons[self.current_season_idx]
        hour = QTime.currentTime().hour()
        if season == "MONSOON": base = QColor(15, 17, 26)
        elif season == "AUTUMN": base = QColor(26, 15, 12)
        elif season == "WINTER": base = QColor(12, 16, 24)
        elif season == "SPRING": base = QColor(24, 15, 20)
        elif season == "SUMMER": base = QColor(10, 20, 15)
        
        r, g, b = base.red(), base.green(), base.blue()
        if 6 <= hour < 16: r, g, b = int(r * 1.1), int(g * 1.1), b
        elif 16 <= hour < 19: r, g, b = int(r * 1.4), int(g * 1.1), int(b * 0.9)
        elif 19 <= hour <= 23 or 0 <= hour < 5: r, g, b = int(r * 0.7), int(g * 0.7), int(b * 1.3)
        else: r, g, b = int(r * 0.9), g, int(b * 1.2)

        painter.save()
        painter.translate(-int(self.slide_offset), int(self.attic_offset))
        painter.setBrush(QBrush(QColor(min(255, max(0, r)), min(255, max(0, g)), min(255, max(0, b)), 240)))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(0, 0, self.current_window_size, self.current_window_size)

        if self.is_pomo_running:
            ring_color = QColor("#ff6b6b") if self.is_focus_mode else QColor("#10b981")
            pen = QPen(ring_color)
            pen.setWidth(4)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            margin = 6
            rect = QRectF(margin, margin, self.current_window_size - margin*2, self.current_window_size - margin*2)
            progress = self.pomo_time_left / self.total_pomo_time
            painter.drawArc(rect, 90 * 16, int(-360 * 16 * progress))

        painter.save()
        scale = self.current_window_size / self.size
        painter.scale(scale, scale)
        clip_path = QPainterPath()
        clip_path.addEllipse(0.0, 0.0, float(self.size), float(self.size))
        painter.setClipPath(clip_path)

        for p in self.particles:
            painter.setBrush(QBrush(p['color']))
            if p['type'] == 'line':
                pen = QPen(p['color'])
                pen.setWidth(2)
                painter.setPen(pen)
                painter.drawLine(int(p['x']), int(p['y']), int(p['x'] + p['sx']*2), int(p['y'] + p['len']))
            elif p['type'] == 'ellipse' or p['type'] == 'glow':
                painter.setPen(Qt.PenStyle.NoPen)
                sway = math.sin(p['angle']) * 15 if p.get('sway_speed') else 0
                if p['type'] == 'glow':
                    glow = QColor(p['color'])
                    glow.setAlpha(40)
                    painter.setBrush(QBrush(glow))
                    painter.drawEllipse(int(p['x'] + sway - 2), int(p['y'] - 2), p['w'] + 4, p['h'] + 4)
                    painter.setBrush(QBrush(p['color']))
                painter.drawEllipse(int(p['x'] + sway), int(p['y']), p['w'], p['h'])
                
        painter.restore()
        painter.restore()

        if self.attic_offset > 0:
            painter.save()
            painter.translate(int(-self.slide_offset), int(self.attic_offset - self.size))
            painter.setBrush(QBrush(QColor(min(255, max(0, r)), min(255, max(0, g)), min(255, max(0, b)), 240)))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(0, 0, self.size, self.size)
            painter.restore()

        if self.slide_offset > 0:
            painter.save()
            painter.translate(int(self.size - self.slide_offset), int(-self.basement_offset))
            painter.setBrush(QBrush(QColor(62, 39, 35))) 
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(0, 0, self.size, self.size)
            self.draw_garden_shelves(painter)
            self.draw_garden_pots(painter)
            painter.restore()

            if self.basement_offset > 0:
                painter.save()
                painter.translate(int(self.size - self.slide_offset), int(self.size - self.basement_offset))
                painter.setBrush(QBrush(QColor(29, 17, 13)))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawEllipse(0, 0, self.size, self.size)
                t_mins = sum(self.active_minutes)
                self.draw_ancient_tree(painter, t_mins)
                painter.restore()

        if self.slide_offset < 0:
            painter.save()
            painter.translate(int(-self.size - self.slide_offset), 0)
            painter.setBrush(QBrush(QColor(15, 25, 20))) 
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(0, 0, self.size, self.size)
            self.draw_bamboo_chart(painter)
            painter.restore()

    # --- OTHER UI & EVENT HANDLERS ---
    def wheelEvent(self, event):
        delta = event.angleDelta().y()
        if event.modifiers() == Qt.KeyboardModifier.ShiftModifier:
            self.window_opacity = min(1.0, max(0.2, self.window_opacity + (0.05 if delta > 0 else -0.05)))
            self.setWindowOpacity(self.window_opacity)
            self.show_status_feedback(f"OPACITY {int(self.window_opacity * 100)}%")
        else:
            self.current_volume = min(1.0, max(0.0, self.current_volume + (0.05 if delta > 0 else -0.05)))
            self.audio_output.setVolume(self.current_volume)
            self.show_status_feedback(f"VOL {int(self.current_volume * 100)}%")
            if self.current_volume > 0 and self.is_audio_muted: self.toggle_audio()

    def show_status_feedback(self, text):
        if self.current_view != "TIMER": return 
        self.pomo_status.setText(text)
        self.pomo_status.setStyleSheet("color: #ffb347; font-size: 13px; font-weight: bold; letter-spacing: 2px;")
        QTimer.singleShot(1200, self.restore_status)

    def restore_status(self):
        status_text = "FOCUS" if self.is_focus_mode else "REST"
        color = "#ff6b6b" if self.is_focus_mode else "#10b981"
        font_sz = 24 if self.focus_anim.currentValue() == 1.0 else 13
        if self.is_mini_mode: font_sz = 10
        self.pomo_status.setText(status_text)
        self.pomo_status.setStyleSheet(f"color: {color}; font-size: {font_sz}px; font-weight: bold; letter-spacing: 4px;")

    def trigger_focus_animation(self):
        self.focus_anim.stop()
        # Hide clutter whenever the timer is actively running (Focus OR Rest)
        if self.is_pomo_running:
            self.focus_anim.setStartValue(0.0)
            self.focus_anim.setEndValue(1.0)
            self.time_adjust_widget.hide()
            self.util_widget.hide()
            self.nav_right.hide()
            self.nav_up.hide()
            
            # Sync the bot's state with the current mode
            self.bot.is_focusing = self.is_focus_mode
            self.bot.show()
        else:
            self.focus_anim.setStartValue(1.0)
            self.focus_anim.setEndValue(0.0)
            
            # Only restore full UI buttons if we are NOT in mini mode
            if not self.is_mini_mode:
                self.time_adjust_widget.show()
                self.util_widget.show()
                if self.current_view == "TIMER": 
                    self.nav_right.show()
                    self.nav_up.show()
        self.focus_anim.start()

    def animate_focus(self, val):
        val = float(val)
        color = "#ff6b6b" if self.is_focus_mode else "#10b981"
        self.pomo_lbl.setStyleSheet(f"color: {color}; font-size: {int(32 + (48 * val))}px; font-weight: bold; font-family: 'Consolas';")
        self.pomo_status.setStyleSheet(f"color: {color}; font-size: {int(13 + (11 * val))}px; font-weight: bold; letter-spacing: 4px;")
        
        clock_sz = int(50 - (38 * val)) 
        if clock_sz <= 15:
            self.clock_lbl.hide()
            self.title_lbl.hide()
        else:
            self.clock_lbl.show()
            self.title_lbl.show()
            self.clock_lbl.setStyleSheet(f"color: rgba(255, 179, 71, {int(255 * (1-val))}); font-size: {clock_sz}px; font-weight: bold; font-family: 'Consolas';")
            self.title_lbl.setStyleSheet(f"color: rgba(169, 177, 214, {int(255 * (1-val))}); font-size: {max(1, int(11 - (10 * val)))}px; font-weight: bold; letter-spacing: 2px;")

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.is_pomo_running and self.current_view == "TIMER": 
            self.toggle_mini_mode()

    def toggle_mini_mode(self):
        self.is_mini_mode = not self.is_mini_mode
        self.window_anim.stop()
        self.window_anim.setStartValue(self.current_window_size)
        
        if self.is_mini_mode:
            self.window_anim.setEndValue(self.mini_size)
            self.pomo_btn_widget.hide()
            self.time_adjust_widget.hide()
            self.util_widget.hide()
            self.nav_right.hide()
            self.nav_up.hide()
            self.mini_season_btn.setText(f"✦ {self.seasons[self.current_season_idx][:3]} ✦")
            self.mini_season_btn.show()
        else:
            self.window_anim.setEndValue(self.size)
            self.pomo_btn_widget.show()
            self.mini_season_btn.hide()
            if not self.is_pomo_running:
                self.time_adjust_widget.show()
                self.util_widget.show()
                if self.current_view == "TIMER":
                    self.nav_right.show()
                    self.nav_up.show()
        self.window_anim.start()

    def animate_window_size(self, val):
        val = float(val)
        delta = self.current_window_size - int(val)
        self.move(self.x() + delta // 2, self.y() + delta // 2)
        
        self.current_window_size = int(val)
        self.setFixedSize(self.current_window_size, self.current_window_size)
        
        self.timer_container.setFixedSize(self.current_window_size, self.current_window_size)
        self.garden_container.setFixedSize(self.current_window_size, self.current_window_size)
        self.basement_container.setFixedSize(self.current_window_size, self.current_window_size)
        self.analytics_container.setFixedSize(self.current_window_size, self.current_window_size)
        self.attic_container.setFixedSize(self.current_window_size, self.current_window_size)
        
        progress = (val - self.mini_size) / (self.size - self.mini_size) 
        m = int(10 + (30 * progress)) 
        self.timer_container.layout().setContentsMargins(m, m, m, m)
        self.timer_container.layout().setSpacing(int(10 * progress))
        
        color = "#ff6b6b" if self.is_focus_mode else "#10b981"
        self.pomo_lbl.setStyleSheet(f"color: {color}; font-size: {int(24 + (56 * progress))}px; font-weight: bold; font-family: 'Consolas';")
        self.pomo_status.setStyleSheet(f"color: {color}; font-size: {int(10 + (14 * progress))}px; font-weight: bold; letter-spacing: 2px;")
        self.update()

    def reset_particles(self):
        self.particles.clear()
        for _ in range(80): self.spawn_particle(init_random_y=True)

    def spawn_particle(self, init_random_y=False):
        season = self.seasons[self.current_season_idx]
        p = { 'x': random.randint(0, self.size), 'y': random.randint(0, self.size) if init_random_y else -20, 'angle': random.uniform(0, math.pi * 2) }

        if season == "MONSOON": p.update({'type': 'line', 'color': QColor(174, 194, 224, 150), 'sy': random.uniform(12.0, 20.0), 'sx': random.uniform(-2.0, -1.0), 'len': random.randint(10, 25)})
        elif season == "AUTUMN": p.update({'type': 'ellipse', 'color': QColor(*random.choice([(212, 91, 18), (235, 140, 52), (194, 69, 14)]), random.randint(180, 255)), 'sy': random.uniform(1.5, 3.0), 'sx': random.uniform(-1.0, 1.0), 'w': random.randint(6, 10), 'h': random.randint(4, 7), 'sway_speed': random.uniform(0.02, 0.05)})
        elif season == "WINTER": p.update({'type': 'ellipse', 'color': QColor(255, 255, 255, random.randint(150, 255)), 'sy': random.uniform(0.5, 2.0), 'sx': random.uniform(-0.5, 0.5), 'w': random.randint(3, 7), 'h': random.randint(3, 7), 'sway_speed': random.uniform(0.01, 0.03)})
        elif season == "SPRING": p.update({'type': 'ellipse', 'color': QColor(255, 183, 197, random.randint(180, 255)), 'sy': random.uniform(1.0, 2.5), 'sx': random.uniform(1.5, 3.0), 'w': random.randint(5, 8), 'h': random.randint(3, 5), 'sway_speed': random.uniform(0.03, 0.06)})
        elif season == "SUMMER": p.update({'type': 'glow', 'color': QColor(204, 255, 51, random.randint(100, 220)), 'y': random.randint(0, self.size) if init_random_y else self.size + 20, 'sy': random.uniform(-0.3, -1.2), 'sx': random.uniform(-0.5, 0.5), 'w': random.randint(2, 5), 'h': random.randint(2, 5), 'sway_speed': random.uniform(0.02, 0.04)})
        self.particles.append(p)

    def update_particles(self):
        season = self.seasons[self.current_season_idx]
        for i in range(len(self.particles) - 1, -1, -1):
            p = self.particles[i]
            p['x'] += p['sx']
            p['y'] += p['sy']
            if 'angle' in p: p['angle'] += p.get('sway_speed', 0)
            
            if (season == "SUMMER" and p['y'] < -20) or (season != "SUMMER" and p['y'] > self.size + 20) or p['x'] < -50 or p['x'] > self.size + 50:
                self.particles.pop(i)
                self.spawn_particle()
        self.update() 

    def cycle_season(self):
        self.current_season_idx = (self.current_season_idx + 1) % len(self.seasons)
        self.season_btn.setText(f"S: {self.seasons[self.current_season_idx]}")
        self.mini_season_btn.setText(f"✦ {self.seasons[self.current_season_idx][:3]} ✦")
        
        # Syncs the bot's particles
        self.bot.current_season = self.seasons[self.current_season_idx] 
        
        self.reset_particles()
        
        # These two lines were missing!
        self.play_season_audio() 
        self.update()

    def play_season_audio(self):
        if self.is_audio_muted: return
        season = self.seasons[self.current_season_idx]
        base_dir = sys._MEIPASS if hasattr(sys, '_MEIPASS') else os.path.dirname(os.path.abspath(__file__))
        file_path = os.path.join(base_dir, self.sound_files.get(season, ""))
        if os.path.exists(file_path):
            self.player.setSource(QUrl.fromLocalFile(file_path))
            self.player.play()
        else: self.player.stop()

    def toggle_audio(self):
        self.is_audio_muted = not self.is_audio_muted
        if self.is_audio_muted:
            self.player.pause()
            self.audio_btn.setText("🎵 OFF")
            self.audio_btn.setStyleSheet(self.audio_btn.styleSheet().replace("color: #a9b1d6;", "color: #666;"))
        else:
            self.play_season_audio()
            self.audio_btn.setText("🎵 ON")
            self.audio_btn.setStyleSheet(self.audio_btn.styleSheet().replace("color: #666;", "color: #a9b1d6;"))

    def check_audio_loop(self, status):
        if status == QMediaPlayer.MediaStatus.EndOfMedia:
            self.player.setPosition(0)
            self.player.play()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton: self.drag_pos = event.globalPosition().toPoint()

    def mouseMoveEvent(self, event):
        if event.buttons() == Qt.MouseButton.LeftButton:
            delta = event.globalPosition().toPoint() - self.drag_pos
            self.move(self.pos() + delta)
            self.drag_pos = event.globalPosition().toPoint()

    def start_snip(self):
        if self.is_snipping:
            return
        self.is_snipping = True
        self.snip_overlay = SnipOverlay(self, mode="PIN")

    def start_stash_snip(self):
        # Guard against double-triggering or capturing the gallery itself
        if self.is_snipping:
            return
        if self.stash_gallery and self.stash_gallery.isVisible():
            return

        self.is_snipping = True
        self._orb_was_visible = self.isVisible()
        self._bot_was_visible = self.bot.isVisible()

        # Hide Orb & BoomBot so they don't photobomb the screenshot
        self.hide()
        self.bot.hide()
        self.bot.bubble.hide()

        QTimer.singleShot(120, self._launch_stash_overlay)

    def _launch_stash_overlay(self):
        self.snip_overlay = SnipOverlay(self, mode="STASH")

    def open_stash_gallery(self):
        if self.is_snipping:
            return
        if self.stash_gallery is None:
            self.stash_gallery = StashGallery(self)
        self.stash_gallery.refresh_gallery()
        self.stash_gallery.show()
        self.stash_gallery.raise_()
        self.stash_gallery.activateWindow()

    def closeEvent(self, event):
        if self.hotkey_filter:
            self.hotkey_filter.unregister_all()
        if self.stash_gallery:
            self.stash_gallery.close()
        for pin in self.pinned_snips[:]:
            pin.close()
        self.player.stop()
        self.clock_timer.stop()
        self.particle_timer.stop()
        if hasattr(self, "sync_timer"):
            self.sync_timer.stop()
        self.bot.hide()
        self.conn.close()
        QApplication.quit()
        event.accept()

    def get_total_focus_minutes(self) -> int:
        row = self.cursor.execute("SELECT COALESCE(SUM(minutes), 0) FROM daily_focus").fetchone()
        return int(row[0]) if row else 0

    def get_current_study_status(self) -> str:
        if not self.is_pomo_running:
            return "IDLE"
        return "FOCUS" if self.is_focus_mode else "REST"

    def trigger_friend_sync(self):
        if not hasattr(self, "friend_sync") or not self.friend_sync:
            return
        logical_date = self.get_current_logical_date()
        today_str = logical_date.strftime("%Y-%m-%d")
        today_mins = self.get_minutes_for_date(logical_date)
        total_mins = self.get_total_focus_minutes()
        self.friend_sync.sync_all_rooms(
            logical_date_str=today_str,
            today_mins=today_mins,
            total_mins=total_mins,
            status=self.get_current_study_status(),
        )
    def open_room_manager(self):
        if self.room_manager_dialog is None:
            self.room_manager_dialog = RoomManagerDialog(self, self)
            self.room_manager_dialog.rooms_changed.connect(self._on_rooms_changed)
        self.room_manager_dialog._refresh_rooms_list()
        self.room_manager_dialog.show()
        self.room_manager_dialog.raise_()
        self.room_manager_dialog.activateWindow()

    def open_friend_leaderboard(self):
        if self.leaderboard_dialog is None:
            self.leaderboard_dialog = FriendLeaderboardDialog(self, self)
        self.leaderboard_dialog.refresh_room_dropdown()
        self.leaderboard_dialog.show()
        self.leaderboard_dialog.raise_()
        self.leaderboard_dialog.activateWindow()
        self.trigger_friend_sync()

    def _on_rooms_changed(self):
        if self.leaderboard_dialog is not None:
            self.leaderboard_dialog.refresh_room_dropdown()

from PyQt6.QtCore import QRect, QSize

class PinnedSnip(QWidget):
    def __init__(self, pixmap, pos, dpr=1.0, parent_orb=None):
        super().__init__()
        self.setWindowIcon(get_app_icon())
        self.parent_orb = parent_orb
        self.original_pixmap = pixmap
        self.dpr = dpr
        self.scale_factor = 1.0
        self.opacity_val = 1.0
        self.drag_pos = QPoint()
        self.border_pad = 4

        # Base logical size so it matches the exact screen size you selected
        self.base_w = int(self.original_pixmap.width() / self.dpr)
        self.base_h = int(self.original_pixmap.height() / self.dpr)

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint | 
            Qt.WindowType.WindowStaysOnTopHint | 
            Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.update_dimensions()
        self.move(pos.x() - self.border_pad, pos.y() - self.border_pad)
        self.show()

    def update_dimensions(self):
        logical_w = max(40, int(self.base_w * self.scale_factor))
        logical_h = max(25, int(self.base_h * self.scale_factor))
        
        # Scale using physical pixels so high-DPI text stays razor sharp
        target_px_w = int(logical_w * self.dpr)
        target_px_h = int(logical_h * self.dpr)
        
        self.scaled_pixmap = self.original_pixmap.scaled(
            QSize(target_px_w, target_px_h),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation
        )
        self.scaled_pixmap.setDevicePixelRatio(self.dpr)
        
        actual_logical_w = int(self.scaled_pixmap.width() / self.dpr)
        actual_logical_h = int(self.scaled_pixmap.height() / self.dpr)

        self.setFixedSize(
            actual_logical_w + self.border_pad * 2,
            actual_logical_h + self.border_pad * 2
        )
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        painter.setBrush(QBrush(QColor(20, 20, 25, 230)))
        painter.setPen(QPen(QColor(136, 163, 140), 2))
        painter.drawRoundedRect(1, 1, self.width() - 2, self.height() - 2, 6, 6)

        painter.drawPixmap(self.border_pad, self.border_pad, self.scaled_pixmap)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.drag_pos = event.globalPosition().toPoint()
        elif event.button() == Qt.MouseButton.RightButton:
            if self.parent_orb and self in self.parent_orb.pinned_snips:
                self.parent_orb.pinned_snips.remove(self)
            self.close()

    def mouseMoveEvent(self, event):
        if event.buttons() == Qt.MouseButton.LeftButton:
            delta = event.globalPosition().toPoint() - self.drag_pos
            self.move(self.pos() + delta)
            self.drag_pos = event.globalPosition().toPoint()

    def wheelEvent(self, event):
        delta = event.angleDelta().y()
        if event.modifiers() == Qt.KeyboardModifier.ShiftModifier:
            self.opacity_val = min(1.0, max(0.2, self.opacity_val + (0.08 if delta > 0 else -0.08)))
            self.setWindowOpacity(self.opacity_val)
        else:
            self.scale_factor = min(3.0, max(0.5, self.scale_factor + (0.1 if delta > 0 else -0.1)))
            self.update_dimensions()


class SnipOverlay(QWidget):
    def __init__(self, parent_orb, mode="PIN"):
        super().__init__()
        self.setWindowIcon(get_app_icon())
        self.parent_orb = parent_orb
        self.mode = mode
        self.start_pos = QPoint()
        self.end_pos = QPoint()
        self.is_selecting = False

        screen = QGuiApplication.primaryScreen()
        self.full_pixmap = screen.grabWindow(0)
        self.dpr = self.full_pixmap.devicePixelRatio()

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint |
            Qt.WindowType.WindowStaysOnTopHint |
            Qt.WindowType.Tool
        )
        self.setGeometry(screen.geometry())
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.show()
        self.activateWindow()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.drawPixmap(0, 0, self.full_pixmap)
        painter.fillRect(self.rect(), QColor(10, 10, 15, 140))

        if self.is_selecting:
            sel_rect = QRect(self.start_pos, self.end_pos).normalized()
            if sel_rect.width() > 2 and sel_rect.height() > 2:
                src_rect = QRect(
                    int(sel_rect.x() * self.dpr),
                    int(sel_rect.y() * self.dpr),
                    int(sel_rect.width() * self.dpr),
                    int(sel_rect.height() * self.dpr)
                )
                painter.drawPixmap(sel_rect, self.full_pixmap, src_rect)
                # Sage green dashed border for Stash, amber for Pin
                border_col = QColor("#10b981") if self.mode == "STASH" else QColor("#ffb347")
                painter.setPen(QPen(border_col, 2, Qt.PenStyle.DashLine))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRect(sel_rect)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.start_pos = event.position().toPoint()
            self.end_pos = self.start_pos
            self.is_selecting = True
            self.update()
        elif event.button() == Qt.MouseButton.RightButton:
            self.close()

    def mouseMoveEvent(self, event):
        if self.is_selecting:
            self.end_pos = event.position().toPoint()
            self.update()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.is_selecting:
            self.is_selecting = False
            sel_rect = QRect(self.start_pos, self.end_pos).normalized()
            self.close()

            if sel_rect.width() > 15 and sel_rect.height() > 15:
                src_rect = QRect(
                    int(sel_rect.x() * self.dpr),
                    int(sel_rect.y() * self.dpr),
                    int(sel_rect.width() * self.dpr),
                    int(sel_rect.height() * self.dpr)
                )
                cropped = self.full_pixmap.copy(src_rect)

                if self.mode == "STASH":
                    ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
                    out_path = os.path.join(self.parent_orb.stash_dir, f"stash_{ts}.png")
                    cropped.save(out_path, "PNG")
                    count = len([f for f in os.listdir(self.parent_orb.stash_dir) if f.lower().endswith(".png")])
                    self.parent_orb.bot.speak(f"Stashed! ({count})")
                    self.parent_orb.bot.sfx_pet.play()
                else:
                    pin = PinnedSnip(cropped, sel_rect.topLeft(), self.dpr, self.parent_orb)
                    self.parent_orb.pinned_snips.append(pin)
                    self.parent_orb.bot.speak("Pinned! òwó")
                    self.parent_orb.bot.sfx_pet.play()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.close()

    def closeEvent(self, event):
        self.parent_orb.is_snipping = False
        if self.mode == "STASH":
            if getattr(self.parent_orb, "_orb_was_visible", True):
                self.parent_orb.show()
            if getattr(self.parent_orb, "_bot_was_visible", True):
                self.parent_orb.bot.show()
        event.accept()

class SpeechBubble(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedSize(120, 50)
        
        self.text = ""
        self.hide_timer = QTimer(self)
        self.hide_timer.timeout.connect(self.hide)
        
    def show_message(self, text, x, y):
        self.text = text
        self.move(x, y)
        self.show()
        self.hide_timer.start(3000) 
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        
        # Draw the bubble box
        painter.setPen(QPen(QColor(136, 163, 140), 2)) 
        painter.setBrush(QBrush(QColor(20, 20, 25, 240)))
        painter.drawRoundedRect(2, 2, 116, 35, 8, 8)
        
        # Draw the little tail pointing down to the bot
        path = QPainterPath()
        path.moveTo(50, 37)
        path.lineTo(60, 47)
        path.lineTo(70, 37)
        painter.setBrush(QBrush(QColor(20, 20, 25, 240)))
        painter.drawPath(path)
        
        # Draw the text
        painter.setPen(QColor(255, 255, 255))
        font = painter.font()
        font.setFamily("Consolas")
        font.setPointSize(9)
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(2, 2, 116, 35, Qt.AlignmentFlag.AlignCenter, self.text)

class BoomBot(QWidget):
    def __init__(self, parent_orb=None):
        super().__init__()
        self.parent_orb = parent_orb
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedSize(120, 140) 
        
        screen_geom = QGuiApplication.primaryScreen().availableGeometry()
        self.screen_w = screen_geom.width()
        self.ground_y = screen_geom.height() - self.height()
        
        self.x_pos = self.screen_w - self.width() - 20 
        self.move(self.x_pos, self.ground_y)
        
        self.is_focusing = True
        self.is_petted = False 
        self.is_dragging = False 
        
        self.blink_counter = 0
        self.tick_counter = 0 
        self.pause_ticks = 0
        self.glitch_x = 0
        self.glitch_y = 0
        self.bob_y = 0
        self.flicker_alpha = 255

        # Gravity & Walking Physics
        self.vy = 0.0
        self.gravity = 1.2
        self.bounce_damping = -0.45
        self.is_airborne = False
        self.squish_frames = 0
        
        self.walk_dir = 0      # -1 = left, 0 = paused/sipping tea, 1 = right
        self.walk_timer = 0    # Ticks remaining in current walk/pause state
        self.walk_speed = 1.5
        
        self.current_season = "MONSOON"
        self.energy_particles = []
        
        # Right-click cycle when pristine
        self.idle_props = ["KATANA", "TEA", "GRASS", "NONE"]
        self.current_prop_idx = 0
        
        self.bubble = SpeechBubble()
        
        base_dir = sys._MEIPASS if hasattr(sys, "_MEIPASS") else os.path.dirname(os.path.abspath(__file__))

        self.sfx_pet = QSoundEffect()
        self.sfx_pet.setSource(QUrl.fromLocalFile(os.path.join(base_dir, "sounds", "petting.wav")))
        self.sfx_pet.setVolume(0.4)

        self.sfx_panic = QSoundEffect()
        self.sfx_panic.setSource(QUrl.fromLocalFile(os.path.join(base_dir, "sounds", "panic.wav")))
        self.sfx_panic.setVolume(0.4)
        
        self.roam_timer = QTimer(self)
        self.roam_timer.timeout.connect(self.update_physics)
        self.roam_timer.start(30)

    def speak(self, text):
        bx = self.x() + (self.width() // 2) - (self.bubble.width() // 2)
        by = self.y() - self.bubble.height() + 5
        self.bubble.show_message(text, bx, by)

    def update_physics(self):
        import random
        import math
        
        self.tick_counter += 1
        self.bob_y = int(math.sin(self.tick_counter * 0.15) * 2)
        
        if self.squish_frames > 0:
            self.squish_frames -= 1
            
        self.blink_counter += 1
        if self.blink_counter > 100:
            self.blink_counter = 0
            
        if random.random() < 0.15:
            self.glitch_x = random.randint(-4, 4)
            self.glitch_y = random.randint(-3, 3)
            self.flicker_alpha = random.randint(50, 150)
        else:
            self.glitch_x = 0
            self.glitch_y = 0
            self.flicker_alpha = 255

        # --- 1. GRAVITY & BOUNCE PHYSICS ---
        if not self.is_dragging:
            curr_x = self.x()
            curr_y = self.y()
            
            # Keep within horizontal screen bounds
            curr_x = max(10, min(self.screen_w - self.width() - 10, curr_x))
            
            if curr_y < self.ground_y or abs(self.vy) > 0.1:
                self.is_airborne = True
                self.vy += self.gravity
                new_y = int(curr_y + self.vy)
                
                # Floor Collision
                if new_y >= self.ground_y:
                    new_y = self.ground_y
                    if self.vy > 10.0:
                        self.squish_frames = 6
                        self.speak("Oof! >_<")
                    
                    if abs(self.vy) > 3.5:
                        self.vy *= self.bounce_damping
                    else:
                        self.vy = 0.0
                        self.is_airborne = False
                        
                self.move(curr_x, new_y)
            else:
                self.is_airborne = False
                self.vy = 0.0

        # --- 2. REST MODE AUTONOMOUS STROLLING ---
        is_running = self.parent_orb.is_pomo_running if self.parent_orb else False
        is_pristine = (self.parent_orb.pomo_time_left == self.parent_orb.total_pomo_time) if self.parent_orb else True

        if not self.is_focusing and not self.is_dragging and not self.is_airborne and not self.is_petted:
            self.walk_timer -= 1
            if self.walk_timer <= 0:
                # 50% chance to pause and sip tea, 50% chance to stroll left or right
                self.walk_dir = random.choice([-1, 0, 0, 1])
                self.walk_timer = random.randint(50, 140)
                if self.walk_dir == 0 and random.random() < 0.35:
                    self.speak("*sips tea* U_U")
                    
            if self.walk_dir != 0:
                next_x = int(self.x() + (self.walk_dir * self.walk_speed))
                # Turn around at screen edges
                if next_x <= 20:
                    next_x = 20
                    self.walk_dir = 1
                elif next_x >= self.screen_w - self.width() - 20:
                    next_x = self.screen_w - self.width() - 20
                    self.walk_dir = -1
                    
                self.move(next_x, self.y())
                if self.bubble.isVisible():
                    bx = self.x() + (self.width() // 2) - (self.bubble.width() // 2)
                    by = self.y() - self.bubble.height() + 5
                    self.bubble.move(bx, by)
        else:
            self.walk_dir = 0

        # --- 3. PAUSE TRACKER & SEASONAL PARTICLES ---
        if not is_running and not is_pristine:
            self.pause_ticks += 1
        else:
            self.pause_ticks = 0

        if self.is_focusing and is_running:
            if random.random() < 0.25:
                p = {
                    'x': random.randint(5, 115),
                    'angle': random.uniform(0, math.pi * 2),
                    'is_foreground': random.choice([True, False])
                }
                
                if self.current_season == "MONSOON": 
                    p.update({'y': -10, 'type': 'line', 'color': QColor(174, 194, 224, 150), 'sy': random.uniform(10.0, 18.0), 'sx': random.uniform(-2.0, -1.0), 'len': random.randint(10, 25)})
                elif self.current_season == "AUTUMN": 
                    p.update({'y': -10, 'type': 'ellipse', 'color': QColor(*random.choice([(212, 91, 18), (235, 140, 52), (194, 69, 14)]), random.randint(180, 255)), 'sy': random.uniform(1.5, 3.0), 'sx': random.uniform(-1.0, 1.0), 'size': random.randint(4, 7), 'sway': random.uniform(0.02, 0.05)})
                elif self.current_season == "WINTER": 
                    p.update({'y': -10, 'type': 'ellipse', 'color': QColor(255, 255, 255, random.randint(150, 255)), 'sy': random.uniform(0.5, 2.0), 'sx': random.uniform(-0.5, 0.5), 'size': random.randint(3, 6), 'sway': random.uniform(0.01, 0.03)})
                elif self.current_season == "SPRING": 
                    p.update({'y': -10, 'type': 'ellipse', 'color': QColor(255, 183, 197, random.randint(180, 255)), 'sy': random.uniform(1.0, 2.5), 'sx': random.uniform(1.5, 3.0), 'size': random.randint(4, 7), 'sway': random.uniform(0.03, 0.06)})
                elif self.current_season == "SUMMER": 
                    p.update({'y': self.height() + 10, 'type': 'glow', 'color': QColor(204, 255, 51, random.randint(100, 220)), 'sy': random.uniform(-0.5, -1.5), 'sx': random.uniform(-0.5, 0.5), 'size': random.randint(2, 4), 'sway': random.uniform(0.02, 0.04)})

                self.energy_particles.append(p)
                
        for p in self.energy_particles[:]:
            p['x'] += p['sx']
            p['y'] += p['sy']
            if 'angle' in p: p['angle'] += p.get('sway', 0)
            
            if p['y'] > self.height() + 20 or p['y'] < -20 or p['x'] < -30 or p['x'] > self.width() + 30:
                self.energy_particles.remove(p)
            
        self.update()
    def enterEvent(self, event):
        if not self.is_dragging:
            self.is_petted = True
            self.speak("Hello! >w<")
            self.sfx_pet.play()
            self.update()

    def leaveEvent(self, event):
        self.is_petted = False
        self.update()

    def mousePressEvent(self, event):
        # Shift + Left-Click OR Middle-Click on BoomBot triggers Screen Snip
        if (event.button() == Qt.MouseButton.MiddleButton or 
           (event.button() == Qt.MouseButton.LeftButton and event.modifiers() == Qt.KeyboardModifier.ShiftModifier)):
            if self.parent_orb:
                self.parent_orb.start_snip()
            return

        if event.button() == Qt.MouseButton.LeftButton: 
            self.drag_pos = event.globalPosition().toPoint()
            self.is_dragging = True
            self.vy = 0.0
            self.is_airborne = False
            self.speak("Put me down!!")
            self.sfx_panic.play()
            self.update()
        elif event.button() == Qt.MouseButton.RightButton:
            is_running = self.parent_orb.is_pomo_running if self.parent_orb else False
            is_pristine = (self.parent_orb.pomo_time_left == self.parent_orb.total_pomo_time) if self.parent_orb else True
            
            if not is_running and is_pristine:
                self.current_prop_idx = (self.current_prop_idx + 1) % len(self.idle_props)
                self.speak("*Equipped*")
                self.sfx_pet.play()
                self.update()

    def mouseMoveEvent(self, event):
        if event.buttons() == Qt.MouseButton.LeftButton:
            delta = event.globalPosition().toPoint() - self.drag_pos
            self.move(self.pos() + delta)
            self.drag_pos = event.globalPosition().toPoint()
            
            if self.bubble.isVisible():
                bx = self.x() + (self.width() // 2) - (self.bubble.width() // 2)
                by = self.y() - self.bubble.height() + 5
                self.bubble.move(bx, by)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.is_dragging = False
            if self.y() < self.ground_y - 10:
                self.is_airborne = True
                self.speak("Waaaaah!!")
            else:
                self.speak("Phew... UwU")
            self.update()

    def draw_bot_particle(self, painter, p):
        import math
        painter.setBrush(QBrush(p['color']))
        if p['type'] == 'line':
            pen = QPen(p['color'])
            pen.setWidth(2)
            painter.setPen(pen)
            painter.drawLine(int(p['x']), int(p['y']), int(p['x'] + p['sx']*2), int(p['y'] + p['len']))
        else:
            painter.setPen(Qt.PenStyle.NoPen)
            sway = math.sin(p.get('angle', 0)) * 10 if p.get('sway') else 0
            if p['type'] == 'glow':
                glow = QColor(p['color'])
                glow.setAlpha(40)
                painter.setBrush(QBrush(glow))
                painter.drawEllipse(int(p['x'] + sway - 2), int(p['y'] - 2), p['size'] + 4, p['size'] + 4)
                painter.setBrush(QBrush(p['color']))
            painter.drawEllipse(int(p['x'] + sway), int(p['y']), p['size'], p['size'])

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        
        is_running = self.parent_orb.is_pomo_running if self.parent_orb else False
        is_pristine = (self.parent_orb.pomo_time_left == self.parent_orb.total_pomo_time) if self.parent_orb else True
        
        # --- LAYER 1: BACKGROUND AURA & PARTICLES ---
        if self.is_focusing and is_running:
            if self.current_season == "MONSOON": aura_glow = QColor(174, 194, 224, 40)
            elif self.current_season == "AUTUMN": aura_glow = QColor(235, 140, 52, 40)
            elif self.current_season == "WINTER": aura_glow = QColor(255, 255, 255, 40)
            elif self.current_season == "SPRING": aura_glow = QColor(255, 183, 197, 40)
            elif self.current_season == "SUMMER": aura_glow = QColor(204, 255, 51, 40)
            else: aura_glow = QColor(255, 107, 107, 40)
            
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(aura_glow))
            painter.drawEllipse(10, 30, 100, 100)
            
        for p in self.energy_particles:
            if not p['is_foreground']:
                self.draw_bot_particle(painter, p)
        
        # --- LAYER 2: THE BOT ---
        painter.save()
        painter.translate(15, 40)
        
        # Apply landing squish transform anchored to the bottom of the feet (y=72)
        if self.squish_frames > 0:
            painter.translate(45, 72)
            painter.scale(1.18, 0.82)
            painter.translate(-45, -72)
        
        # Alternating foot steps when strolling in Rest mode
        import math
        if self.walk_dir != 0 and not self.is_airborne:
            left_step = int(max(0, math.sin(self.tick_counter * 0.4) * 5))
            right_step = int(max(0, math.sin(self.tick_counter * 0.4 + math.pi) * 5))
        else:
            left_step, right_step = 0, 0
            
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor(30, 30, 35)))
        painter.drawRoundedRect(15, 54 - left_step, 18, 18, 4, 4)
        painter.drawRoundedRect(57, 54 - right_step, 18, 18, 4, 4)
        
        painter.setBrush(QBrush(QColor(136, 163, 140)))
        painter.drawRoundedRect(9, 12, 72, 48, 12, 12)
        
        # Dynamic Expression and Color Logic
        if self.is_dragging or self.is_airborne:
            expr, base_color, screen_bg = "O_O", QColor(255, 255, 255), QColor(200, 80, 0)
        elif self.squish_frames > 0:
            expr, base_color, screen_bg = ">_<", QColor(255, 183, 197), QColor(10, 10, 15)
        elif self.is_petted:
            expr, base_color, screen_bg = ">w<", QColor(255, 183, 197), QColor(10, 10, 15)
        elif not is_running and not is_pristine and self.pause_ticks > 2000:
            expr, base_color, screen_bg = "zZz", QColor(113, 175, 71), QColor(10, 10, 15)
        elif not self.is_focusing:
            expr = "-w-" if self.blink_counter > 95 else "U_U"
            base_color, screen_bg = QColor(16, 185, 129), QColor(10, 10, 15)
        else:
            expr = "-w-" if self.blink_counter > 95 else "òwó"
            base_color, screen_bg = QColor(255, 107, 107), QColor(10, 10, 15)

        base_color.setAlpha(self.flicker_alpha)
        painter.setBrush(QBrush(screen_bg))
        painter.drawRoundedRect(16, 18, 57, 36, 7, 7)

        font = painter.font()
        font.setFamily("Consolas")
        font.setPointSize(18)
        font.setBold(True)
        painter.setFont(font)
        
        painter.save()
        painter.translate(0, self.bob_y)
        if self.glitch_x != 0:
            painter.setPen(QColor(255, 255, 255, 80))
            painter.drawText(16 + self.glitch_x, 18 + self.glitch_y, 57, 36, Qt.AlignmentFlag.AlignCenter, expr)
        painter.setPen(base_color)
        painter.drawText(16, 18, 57, 36, Qt.AlignmentFlag.AlignCenter, expr)
        painter.restore()
        
        # --- PROPS ---
        painter.save()
        painter.translate(0, self.bob_y) 
        
        if is_running and self.is_focusing:
            active_prop = "KATANA"
        elif not self.is_focusing:
            active_prop = "TEA"
        elif not is_running and not is_pristine and self.pause_ticks > 2000:
            active_prop = "GRASS"
        elif not is_running and is_pristine:
            active_prop = self.idle_props[self.current_prop_idx]
        else:
            active_prop = "KATANA"
            
        painter.setPen(Qt.PenStyle.NoPen)
        px, py = 45, 12
        
        if active_prop == "KATANA":
            from PyQt6.QtCore import QPoint
            from PyQt6.QtGui import QPolygon
            k_px, k_py = 35, 12
            painter.setBrush(QBrush(QColor(200, 200, 205)))
            painter.drawRect(k_px - 10, k_py - 5, 75, 4)
            painter.setBrush(QBrush(QColor(40, 40, 45)))
            painter.drawRect(k_px - 40, k_py - 5, 30, 4)
            painter.setBrush(QBrush(QColor(130, 130, 135)))
            for hx in range(k_px - 36, k_px - 12, 6):
                diamond = QPolygon([
                    QPoint(hx, k_py - 5), QPoint(hx + 2, k_py - 3), QPoint(hx, k_py - 1), QPoint(hx - 2, k_py - 3)
                ])
                painter.drawPolygon(diamond)
            painter.setBrush(QBrush(QColor(218, 165, 32)))
            painter.drawRect(k_px - 12, k_py - 9, 3, 12)
            painter.drawRect(k_px - 42, k_py - 5, 2, 4)
            
        elif active_prop == "TEA":
            cup_x, cup_y = px - 10, py - 10
            import math
            steam_y = (self.tick_counter % 60) * 0.3
            steam_alpha = max(0, 200 - int((steam_y / 18.0) * 200))
            painter.setPen(QPen(QColor(255, 255, 255, steam_alpha), 1.5, Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            steam_offset = math.sin(self.tick_counter * 0.1) * 3
            painter.drawArc(int(cup_x + 6 + steam_offset), int(cup_y - 5 - steam_y), 8, 10, 90 * 16, 180 * 16)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(QColor(240, 235, 225)))
            painter.drawRoundedRect(cup_x, cup_y, 20, 14, 3, 3)
            painter.setBrush(QBrush(QColor(40, 20, 10)))
            painter.drawEllipse(cup_x + 2, cup_y - 2, 16, 4)
            
        elif active_prop == "GRASS":
            painter.setBrush(QBrush(QColor(101, 67, 33)))
            painter.drawRect(px - 10, py - 18, 20, 18)
            painter.setBrush(QBrush(QColor(113, 175, 71))) 
            painter.drawRect(px - 10, py - 18, 20, 6)
            painter.drawRect(px - 10, py - 12, 4, 3) 
            painter.drawRect(px + 4, py - 12, 5, 4)
            
        painter.restore() 
        painter.restore() 

        # --- LAYER 3: FOREGROUND PARTICLES ---
        for p in self.energy_particles:
            if p['is_foreground']:
                self.draw_bot_particle(painter, p)

class GlobalHotkeyFilter(QAbstractNativeEventFilter):
    WM_HOTKEY = 0x0312
    MOD_ALT = 0x0001
    MOD_CONTROL = 0x0002
    MOD_NOREPEAT = 0x4000
    VK_Z = 0x5A
    VK_X = 0x58

    def __init__(self, parent_orb):
        super().__init__()
        self.parent_orb = parent_orb
        self.user32 = ctypes.windll.user32
        self.registered_ids = []

        # ID 1: Ctrl + Alt + Z -> Stash Snip
        if self.user32.RegisterHotKey(None, 1, self.MOD_CONTROL | self.MOD_ALT | self.MOD_NOREPEAT, self.VK_Z):
            self.registered_ids.append(1)
        # ID 2: Ctrl + Alt + X -> Open Stash Gallery
        if self.user32.RegisterHotKey(None, 2, self.MOD_CONTROL | self.MOD_ALT | self.MOD_NOREPEAT, self.VK_X):
            self.registered_ids.append(2)

    def unregister_all(self):
        for hk_id in self.registered_ids:
            self.user32.UnregisterHotKey(None, hk_id)
        self.registered_ids.clear()

    def nativeEventFilter(self, eventType, message):
        if eventType in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
            msg = ctypes.wintypes.MSG.from_address(int(message))
            if msg.message == self.WM_HOTKEY:
                if msg.wParam == 1:
                    QTimer.singleShot(0, self.parent_orb.start_stash_snip)
                    return True, 0
                elif msg.wParam == 2:
                    QTimer.singleShot(0, self.parent_orb.open_stash_gallery)
                    return True, 0
        return False, 0

class ReorderableListWidget(QListWidget):
    def __init__(self, on_reorder=None):
        super().__init__()
        self.on_reorder = on_reorder
        self.setViewMode(QListWidget.ViewMode.IconMode)
        self.setIconSize(QSize(150, 105))
        self.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.setMovement(QListWidget.Movement.Snap)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.setSpacing(8)

    def dropEvent(self, event):
        if event.source() != self:
            super().dropEvent(event)
            return

        src_item = self.currentItem()
        if not src_item:
            return
        src_row = self.row(src_item)

        dst_item = self.itemAt(event.position().toPoint())
        dst_row = self.row(dst_item) if dst_item else self.count() - 1

        if src_row != dst_row:
            item = self.takeItem(src_row)
            self.insertItem(dst_row, item)
            self.setCurrentItem(item)

        # Prevent Qt from auto-deleting the moved item, then snap the grid
        event.setDropAction(Qt.DropAction.IgnoreAction)
        event.accept()
        self.doItemsLayout()

        if self.on_reorder:
            self.on_reorder()

class StashGallery(QWidget):
    def __init__(self, parent_orb):
        super().__init__()
        self.parent_orb = parent_orb
        self.setWindowTitle("Lofi Hun — Stash Gallery")
        self.resize(680, 480)
        self.setWindowIcon(get_app_icon())
        self.setWindowFlags(self.windowFlags() | Qt.WindowType.WindowStaysOnTopHint)
        self.setStyleSheet("""
            QWidget { background-color: #141419; color: #e2e8f0; font-family: 'Consolas'; }
            QListWidget {
                background-color: #1b1b24; border: 2px solid #2e2e3d; border-radius: 8px; padding: 8px;
            }
            QListWidget::item {
                background-color: #242430; border: 1px solid #3a3a4d; border-radius: 6px; padding: 6px; margin: 4px;
            }
            QListWidget::item:selected {
                border: 2px solid #ffb347; background-color: #2d2d3d;
            }
            QPushButton {
                background-color: #2a2a35; color: #a9b1d6; border: 2px solid #444;
                border-radius: 8px; padding: 7px 14px; font-weight: bold; font-size: 11px;
            }
            QPushButton:hover { border-color: #ffb347; color: #ffb347; }
            QComboBox {
                background-color: #2a2a35; color: #ffb347; border: 2px solid #444;
                border-radius: 6px; padding: 5px 10px; font-weight: bold;
            }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        # Header Row
        top_row = QHBoxLayout()
        self.header_lbl = QLabel("STASH GALLERY (0)")
        self.header_lbl.setStyleSheet("color: #ffb347; font-size: 14px; font-weight: bold; letter-spacing: 2px;")
        top_row.addWidget(self.header_lbl)
        top_row.addStretch()

        layout_lbl = QLabel("Layout:")
        layout_lbl.setStyleSheet("color: #a9b1d6; font-size: 11px;")
        top_row.addWidget(layout_lbl)

        self.layout_combo = QComboBox()
        self.layout_combo.addItems(["One image per page", "Compact sheet"])
        top_row.addWidget(self.layout_combo)
        layout.addLayout(top_row)

        hint_lbl = QLabel("Drag thumbnails to reorder  •  Uncheck to skip  •  Press Delete to remove")
        hint_lbl.setStyleSheet("color: #7c859e; font-size: 10px;")
        layout.addWidget(hint_lbl)

        # Drag-and-Drop Thumbnail Grid
        # Drag-and-Drop Thumbnail Grid
        self.list_widget = ReorderableListWidget(on_reorder=self.update_order_labels)
        layout.addWidget(self.list_widget)

        # Action Buttons
        btn_row = QHBoxLayout()
        self.remove_btn = QPushButton("REMOVE SELECTED")
        self.remove_btn.clicked.connect(self.remove_selected)

        self.clear_btn = QPushButton("CLEAR STASH")
        self.clear_btn.setStyleSheet(self.clear_btn.styleSheet() + "QPushButton:hover { border-color: #ff6b6b; color: #ff6b6b; }")
        self.clear_btn.clicked.connect(self.clear_stash)

        self.pdf_btn = QPushButton("EXPORT PDF")
        self.pdf_btn.setStyleSheet("background-color: #1e3a2f; color: #10b981; border: 2px solid #10b981; border-radius: 8px; padding: 7px 14px; font-weight: bold;")
        self.pdf_btn.clicked.connect(self.export_pdf)

        self.docx_btn = QPushButton("EXPORT DOCX")
        self.docx_btn.setStyleSheet("background-color: #1e2d4a; color: #60a5fa; border: 2px solid #60a5fa; border-radius: 8px; padding: 7px 14px; font-weight: bold;")
        self.docx_btn.clicked.connect(self.export_docx)

        btn_row.addWidget(self.remove_btn)
        btn_row.addWidget(self.clear_btn)
        btn_row.addStretch()
        btn_row.addWidget(self.pdf_btn)
        btn_row.addWidget(self.docx_btn)
        layout.addLayout(btn_row)

    def refresh_gallery(self):
        # Preserve current order & check states for already-loaded items
        existing_paths = set()
        for i in range(self.list_widget.count() - 1, -1, -1):
            item = self.list_widget.item(i)
            path = item.data(Qt.ItemDataRole.UserRole)
            if not os.path.exists(path):
                self.list_widget.takeItem(i)
            else:
                existing_paths.add(path)

        files = sorted(
            f for f in os.listdir(self.parent_orb.stash_dir)
            if f.lower().endswith(".png")
        )
        for fname in files:
            fpath = os.path.join(self.parent_orb.stash_dir, fname)
            if fpath in existing_paths:
                continue
            pix = QPixmap(fpath).scaled(
                150, 105,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation
            )
            item = QListWidgetItem(QIcon(pix), fname.replace("stash_", "").replace(".png", ""))
            item.setData(Qt.ItemDataRole.UserRole, fpath)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked)
            self.list_widget.addItem(item)

        self.update_order_labels()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Delete:
            self.remove_selected()
        elif event.key() == Qt.Key.Key_Escape:
            self.hide()

    def remove_selected(self):
        for item in self.list_widget.selectedItems():
            fpath = item.data(Qt.ItemDataRole.UserRole)
            if os.path.exists(fpath):
                try:
                    os.remove(fpath)
                except OSError:
                    pass
            self.list_widget.takeItem(self.list_widget.row(item))
        self.update_order_labels()

    def clear_stash(self):
        if self.list_widget.count() == 0:
            return
        reply = QMessageBox.question(
            self, "Clear Stash", "Delete all stashed screenshots?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        if reply == QMessageBox.StandardButton.Yes:
            for f in os.listdir(self.parent_orb.stash_dir):
                if f.lower().endswith(".png"):
                    try:
                        os.remove(os.path.join(self.parent_orb.stash_dir, f))
                    except OSError:
                        pass
            self.list_widget.clear()
            self.header_lbl.setText("STASH GALLERY (0)")

    def get_checked_paths(self):
        paths = []
        for i in range(self.list_widget.count()):
            item = self.list_widget.item(i)
            if item.checkState() == Qt.CheckState.Checked:
                path = item.data(Qt.ItemDataRole.UserRole)
                if os.path.exists(path):
                    paths.append(path)
        return paths

    def export_pdf(self):
        paths = self.get_checked_paths()
        if not paths:
            QMessageBox.information(self, "Nothing Selected", "Check at least one image to export.")
            return

        out_path, _ = QFileDialog.getSaveFileName(self, "Save Stash as PDF", "study_stash.pdf", "PDF Files (*.pdf)")
        if not out_path:
            return

        writer = QPdfWriter(out_path)
        writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
        writer.setResolution(150)
        writer.setPageMargins(QMarginsF(12, 12, 12, 12), QPageLayout.Unit.Millimeter)

        painter = QPainter(writer)
        page_w = writer.width()
        page_h = writer.height()
        compact = (self.layout_combo.currentText() == "Compact sheet")

        cursor_y = 0
        gap = 30

        for idx, img_path in enumerate(paths):
            img = QImage(img_path)
            if img.isNull():
                continue

            # Never upscale tiny snips; only scale down if larger than page bounds
            scale = min(1.0, page_w / img.width(), page_h / img.height())
            draw_w = int(img.width() * scale)
            draw_h = int(img.height() * scale)

            if not compact:
                if idx > 0:
                    writer.newPage()
                x = (page_w - draw_w) // 2
                y = (page_h - draw_h) // 2
                painter.drawImage(QRect(x, y, draw_w, draw_h), img)
            else:
                if cursor_y > 0 and (cursor_y + draw_h > page_h):
                    writer.newPage()
                    cursor_y = 0
                x = (page_w - draw_w) // 2
                painter.drawImage(QRect(x, cursor_y, draw_w, draw_h), img)
                cursor_y += draw_h + gap

        painter.end()
        self.parent_orb.bot.speak("PDF Ready! òwó")
        QMessageBox.information(self, "Export Complete", f"Saved PDF to:\n{out_path}")

    def export_docx(self):
        try:
            from docx import Document
            from docx.shared import Inches
        except ImportError:
            QMessageBox.warning(
                self, "Missing Library",
                "DOCX export requires python-docx.\nRun this in your terminal:\n\npip install python-docx"
            )
            return

        paths = self.get_checked_paths()
        if not paths:
            QMessageBox.information(self, "Nothing Selected", "Check at least one image to export.")
            return

        out_path, _ = QFileDialog.getSaveFileName(self, "Save Stash as DOCX", "study_stash.docx", "Word Documents (*.docx)")
        if not out_path:
            return

        doc = Document()
        compact = (self.layout_combo.currentText() == "Compact sheet")
        max_width_in = 6.5

        for idx, img_path in enumerate(paths):
            img = QImage(img_path)
            if img.isNull():
                continue

            # Keep small snips at native size (assuming ~96 DPI), cap wide ones at 6.5 inches
            width_in = min(img.width() / 96.0, max_width_in)
            doc.add_picture(img_path, width=Inches(width_in))

            if not compact and idx < len(paths) - 1:
                doc.add_page_break()

        doc.save(out_path)
        self.parent_orb.bot.speak("DOCX Ready! òwó")
        QMessageBox.information(self, "Export Complete", f"Saved DOCX to:\n{out_path}")
    
    def update_order_labels(self):
        for i in range(self.list_widget.count()):
            item = self.list_widget.item(i)
            fname = os.path.basename(item.data(Qt.ItemDataRole.UserRole))
            short_ts = fname.replace("stash_", "").replace(".png", "")[-10:]
            item.setText(f"#{i + 1}  {short_ts}")
        self.header_lbl.setText(f"STASH GALLERY ({self.list_widget.count()})")

class _RpcRequestThread(QThread):
    finished_payload = pyqtSignal(dict)

    def __init__(self, url: str, api_key: str, payload: dict, parent=None):
        super().__init__(parent)
        self.url = url
        self.api_key = api_key
        self.payload = payload

    def run(self):
        body = json.dumps(self.payload).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "apikey": self.api_key,
            "Authorization": f"Bearer {self.api_key}",
        }
        req = urllib.request.Request(self.url, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=8) as resp:
                raw = resp.read().decode("utf-8")
                parsed = json.loads(raw) if raw else {}
                if isinstance(parsed, dict):
                    self.finished_payload.emit(parsed)
                else:
                    self.finished_payload.emit({"ok": True, "data": parsed})
        except urllib.error.HTTPError as e:
            err_body = ""
            try:
                err_body = e.read().decode("utf-8")
            except Exception:
                pass
            self.finished_payload.emit({"ok": False, "error": f"HTTP {e.code}: {err_body or e.reason}"})
        except Exception as e:
            self.finished_payload.emit({"ok": False, "error": str(e)})


class FriendSyncClient(QObject):
    boards_updated = pyqtSignal(dict, list)   # boards_dict, rejected_rooms_list
    join_result = pyqtSignal(bool, str, str)  # ok, room_code, message
    sync_error = pyqtSignal(str)

    def __init__(self, base_dir: str, parent=None):
        super().__init__(parent)
        self.config_path = os.path.join(base_dir, "sync_config.json")
        self._active_threads = []
        self.config = self.load_config()

    def load_config(self) -> dict:
        default_cfg = {
            "enabled": False,
            "supabase_url": "",
            "supabase_anon_key": "",
            "username": "",
            "rooms": [],
        }
        if not os.path.exists(self.config_path):
            return default_cfg
        try:
            with open(self.config_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict):
                return default_cfg
            merged = dict(default_cfg)
            merged.update(data)
            if not isinstance(merged.get("rooms"), list):
                merged["rooms"] = []
            return merged
        except Exception:
            return default_cfg

    def save_config(self):
        with open(self.config_path, "w", encoding="utf-8") as f:
            json.dump(self.config, f, indent=2)

    def is_configured(self) -> bool:
        url = (self.config.get("supabase_url") or "").strip().rstrip("/")
        key = (self.config.get("supabase_anon_key") or "").strip()
        user = (self.config.get("username") or "").strip()
        return bool(self.config.get("enabled") and url and key and user)

    def _rpc_url(self, fn_name: str) -> str:
        base = (self.config.get("supabase_url") or "").strip().rstrip("/")
        return f"{base}/rest/v1/rpc/{fn_name}"

    def _start_thread(self, fn_name: str, payload: dict, slot):
        key = (self.config.get("supabase_anon_key") or "").strip()
        worker = _RpcRequestThread(self._rpc_url(fn_name), key, payload, self)
        self._active_threads.append(worker)

        def _cleanup_and_forward(result: dict):
            if worker in self._active_threads:
                self._active_threads.remove(worker)
            worker.deleteLater()
            slot(result)

        worker.finished_payload.connect(_cleanup_and_forward)
        worker.start()

    def join_or_create_room(self, room_code: str, password: str, username: str,
                            logical_date_str: str, today_mins: int, total_mins: int, status: str):
        clean_code = (room_code or "").strip().upper()
        clean_user = (username or "").strip()
        if not (self.config.get("supabase_url") or "").strip() or not (self.config.get("supabase_anon_key") or "").strip():
            self.join_result.emit(False, clean_code, "Missing supabase_url or supabase_anon_key in sync_config.json.")
            return
        if not clean_code or not clean_user or not password:
            self.join_result.emit(False, clean_code, "Username, room code, and password are required.")
            return

        self.config["username"] = clean_user
        self.config["enabled"] = True

        payload = {
            "p_room_code": clean_code,
            "p_password": password,
            "p_username": clean_user,
            "p_logical_date": logical_date_str,
            "p_today_mins": int(today_mins),
            "p_total_mins": int(total_mins),
            "p_status": status,
        }

        def _on_joined(res: dict):
            if res.get("ok"):
                rooms = [r for r in self.config.get("rooms", []) if (r.get("code") or "").upper() != clean_code]
                rooms.append({"code": clean_code, "password": password})
                self.config["rooms"] = rooms
                self.save_config()
                self.join_result.emit(True, clean_code, f"Joined room {clean_code}.")
            else:
                self.join_result.emit(False, clean_code, res.get("error") or "Could not join room.")

        self._start_thread("join_or_create_room", payload, _on_joined)

    def sync_all_rooms(self, logical_date_str: str, today_mins: int, total_mins: int, status: str):
        if not self.is_configured():
            return
        rooms = self.config.get("rooms", [])
        if not rooms:
            self.boards_updated.emit({}, [])
            return

        payload = {
            "p_rooms": rooms,
            "p_username": self.config["username"].strip(),
            "p_logical_date": logical_date_str,
            "p_today_mins": int(today_mins),
            "p_total_mins": int(total_mins),
            "p_status": status,
        }

        def _on_synced(res: dict):
            if res.get("ok"):
                boards = res.get("boards") or {}
                rejected = res.get("rejected_rooms") or []
                self.boards_updated.emit(boards, rejected)
            else:
                self.sync_error.emit(res.get("error") or "Sync failed.")

        self._start_thread("sync_and_get_boards", payload, _on_synced)

class RoomManagerDialog(QDialog):
    rooms_changed = pyqtSignal()

    def __init__(self, orb, parent=None):
        super().__init__(parent)
        self.setWindowIcon(get_app_icon())
        self.orb = orb
        self.sync_client = orb.friend_sync
        self.setWindowTitle("Lofi Hun — Study Rooms")
        self.setMinimumWidth(400)
        self.setWindowFlags(self.windowFlags() | Qt.WindowType.WindowStaysOnTopHint)
        self.setStyleSheet("""
            QDialog {
                background-color: #141419;
                color: #e2e8f0;
                font-family: 'Consolas';
            }
            QLabel {
                color: #a9b1d6;
                font-size: 11px;
                font-weight: bold;
            }
            QLineEdit {
                background-color: #1b1b24;
                color: #ffb347;
                border: 2px solid #2e2e3d;
                border-radius: 8px;
                padding: 7px 10px;
                font-family: 'Consolas';
                font-size: 12px;
            }
            QLineEdit:focus {
                border: 2px solid #ffb347;
            }
            QListWidget {
                background-color: #1b1b24;
                border: 2px solid #2e2e3d;
                border-radius: 8px;
                padding: 6px;
                color: #e2e8f0;
                font-size: 12px;
            }
            QListWidget::item {
                background-color: #242430;
                border: 1px solid #343446;
                border-radius: 6px;
                padding: 8px 10px;
                margin: 3px 0px;
            }
            QListWidget::item:selected {
                border: 2px solid #ffb347;
                color: #ffb347;
                background-color: #2a2a38;
            }
            QPushButton {
                background-color: #2a2a35;
                color: #a9b1d6;
                border: 2px solid #444;
                border-radius: 8px;
                padding: 8px 14px;
                font-family: 'Consolas';
                font-weight: bold;
                font-size: 11px;
            }
            QPushButton:hover {
                border-color: #ffb347;
                color: #ffb347;
            }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(12)

        header = QLabel("STUDY ROOMS & SQUADS")
        header.setStyleSheet("color: #ffb347; font-size: 14px; font-weight: bold; letter-spacing: 2px;")
        layout.addWidget(header)

        form = QFormLayout()
        form.setSpacing(8)
        self.username_input = QLineEdit(self.sync_client.config.get("username", ""))
        self.username_input.setPlaceholderText("Your display name")

        self.room_code_input = QLineEdit()
        self.room_code_input.setPlaceholderText("e.g. ROOM_A or HOSTEL_SQUAD")

        self.password_input = QLineEdit()
        self.password_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.password_input.setPlaceholderText("Room password (creates if new)")

        form.addRow("USERNAME", self.username_input)
        form.addRow("ROOM CODE", self.room_code_input)
        form.addRow("PASSWORD", self.password_input)
        layout.addLayout(form)

        self.join_btn = QPushButton("JOIN / CREATE ROOM")
        self.join_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.join_btn.setStyleSheet("""
            QPushButton {
                background-color: #1e3a2f;
                color: #10b981;
                border: 2px solid #10b981;
                border-radius: 8px;
                padding: 8px 14px;
                font-weight: bold;
                font-size: 11px;
            }
            QPushButton:hover {
                background-color: #25493b;
                color: #34d399;
                border-color: #34d399;
            }
        """)
        self.join_btn.clicked.connect(self._on_join_clicked)
        layout.addWidget(self.join_btn)

        self.status_label = QLabel("")
        self.status_label.setWordWrap(True)
        self.status_label.setStyleSheet("color: #88a38c; font-size: 11px; font-weight: normal;")
        layout.addWidget(self.status_label)

        joined_lbl = QLabel("JOINED ROOMS")
        joined_lbl.setStyleSheet("color: #a9b1d6; font-size: 11px; letter-spacing: 1px; margin-top: 4px;")
        layout.addWidget(joined_lbl)

        self.rooms_list = QListWidget()
        layout.addWidget(self.rooms_list)

        remove_row = QHBoxLayout()
        self.remove_btn = QPushButton("LEAVE SELECTED")
        self.remove_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.remove_btn.setStyleSheet("""
            QPushButton {
                background-color: #2a2a35;
                color: #a9b1d6;
                border: 2px solid #444;
                border-radius: 8px;
                padding: 7px 14px;
                font-weight: bold;
                font-size: 11px;
            }
            QPushButton:hover {
                border-color: #ff6b6b;
                color: #ff6b6b;
            }
        """)
        self.remove_btn.clicked.connect(self._on_remove_clicked)
        remove_row.addStretch()
        remove_row.addWidget(self.remove_btn)
        layout.addLayout(remove_row)

        self.sync_client.join_result.connect(self._on_join_result)
        self._refresh_rooms_list()

    def _refresh_rooms_list(self):
        self.rooms_list.clear()
        for r in self.sync_client.config.get("rooms", []):
            code = (r.get("code") or "").strip().upper()
            if code:
                self.rooms_list.addItem(f"✦  {code}")

    def _on_join_clicked(self):
        code = self.room_code_input.text().strip().upper()
        pwd = self.password_input.text()
        user = self.username_input.text().strip()

        self.join_btn.setEnabled(False)
        self.status_label.setStyleSheet("color: #ffb347; font-size: 11px;")
        self.status_label.setText("Verifying room credentials...")

        logical_date = self.orb.get_current_logical_date()
        self.sync_client.join_or_create_room(
            room_code=code,
            password=pwd,
            username=user,
            logical_date_str=logical_date.strftime("%Y-%m-%d"),
            today_mins=self.orb.get_minutes_for_date(logical_date),
            total_mins=self.orb.get_total_focus_minutes(),
            status=self.orb.get_current_study_status(),
        )

    def _on_join_result(self, ok: bool, room_code: str, message: str):
        self.join_btn.setEnabled(True)
        color = "#10b981" if ok else "#ff6b6b"
        self.status_label.setStyleSheet(f"color: {color}; font-size: 11px;")
        self.status_label.setText(message)
        if ok:
            self.room_code_input.clear()
            self.password_input.clear()
            self._refresh_rooms_list()
            self.rooms_changed.emit()
            self.orb.trigger_friend_sync()

    def _on_remove_clicked(self):
        item = self.rooms_list.currentItem()
        if not item:
            return
        target_code = item.text().replace("✦", "").strip().upper()
        remaining = [
            r for r in self.sync_client.config.get("rooms", [])
            if (r.get("code") or "").strip().upper() != target_code
        ]
        self.sync_client.config["rooms"] = remaining
        self.sync_client.save_config()
        self._refresh_rooms_list()
        self.status_label.setStyleSheet("color: #a9b1d6; font-size: 11px;")
        self.status_label.setText(f"Left {target_code} locally.")
        self.rooms_changed.emit()


class FriendLeaderboardDialog(QDialog):
    def __init__(self, orb, parent=None):
        super().__init__(parent)
        self.setWindowIcon(get_app_icon())  
        self.orb = orb
        self.sync_client = orb.friend_sync
        self.latest_boards = {}

        self.setWindowTitle("Lofi Hun — Squad Leaderboard")
        self.setMinimumSize(460, 490)
        self.setWindowFlags(self.windowFlags() | Qt.WindowType.WindowStaysOnTopHint)
        self.setStyleSheet("""
            QDialog {
                background-color: #141419;
                color: #e2e8f0;
                font-family: 'Consolas';
            }
            QComboBox {
                background-color: #242430;
                color: #ffb347;
                border: 2px solid #3a3a4d;
                border-radius: 8px;
                padding: 6px 12px;
                font-family: 'Consolas';
                font-weight: bold;
                font-size: 12px;
            }
            QComboBox:hover {
                border-color: #ffb347;
            }
            QComboBox QAbstractItemView {
                background-color: #1b1b24;
                color: #ffb347;
                selection-background-color: #2d2d3d;
                border: 1px solid #3a3a4d;
            }
            QPushButton {
                background-color: #2a2a35;
                color: #a9b1d6;
                border: 2px solid #444;
                border-radius: 8px;
                padding: 6px 12px;
                font-family: 'Consolas';
                font-weight: bold;
                font-size: 11px;
            }
            QPushButton:hover {
                border-color: #ffb347;
                color: #ffb347;
            }
            QScrollArea {
                background-color: #1b1b24;
                border: 2px solid #2e2e3d;
                border-radius: 10px;
            }
            QWidget#BoardContainer {
                background-color: #1b1b24;
            }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        # Header + Controls
        title_row = QHBoxLayout()
        title_lbl = QLabel("✦ SQUAD LEADERBOARD")
        title_lbl.setStyleSheet("color: #ffb347; font-size: 14px; font-weight: bold; letter-spacing: 2px;")
        title_row.addWidget(title_lbl)
        title_row.addStretch()

        self.summary_pill = QLabel("0 ACTIVE")
        self.summary_pill.setStyleSheet("""
            background-color: #1e2923;
            color: #88a38c;
            border: 1px solid #354a3c;
            border-radius: 10px;
            padding: 3px 10px;
            font-size: 10px;
            font-weight: bold;
            letter-spacing: 1px;
        """)
        title_row.addWidget(self.summary_pill)
        layout.addLayout(title_row)

        top_bar = QHBoxLayout()
        top_bar.setSpacing(8)
        room_tag = QLabel("ROOM")
        room_tag.setStyleSheet("color: #7c859e; font-size: 11px; font-weight: bold; letter-spacing: 1px;")
        top_bar.addWidget(room_tag)

        self.room_combo = QComboBox()
        self.room_combo.currentTextChanged.connect(self._render_selected_room)
        top_bar.addWidget(self.room_combo, 1)

        self.sync_now_btn = QPushButton("↻ SYNC")
        self.sync_now_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.sync_now_btn.setStyleSheet("""
            QPushButton {
                background-color: #1e3a2f;
                color: #10b981;
                border: 2px solid #10b981;
                border-radius: 8px;
                padding: 6px 12px;
                font-weight: bold;
                font-size: 11px;
            }
            QPushButton:hover {
                background-color: #25493b;
                color: #34d399;
                border-color: #34d399;
            }
        """)
        self.sync_now_btn.clicked.connect(self._on_sync_now)
        top_bar.addWidget(self.sync_now_btn)

        self.manage_btn = QPushButton("⚙ ROOMS")
        self.manage_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.manage_btn.clicked.connect(self.orb.open_room_manager)
        top_bar.addWidget(self.manage_btn)
        layout.addLayout(top_bar)

        self.info_label = QLabel("Waiting for sync...")
        self.info_label.setWordWrap(True)
        self.info_label.setStyleSheet("color: #7c859e; font-size: 10px;")
        layout.addWidget(self.info_label)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.board_container = QWidget()
        self.board_container.setObjectName("BoardContainer")
        self.board_layout = QVBoxLayout(self.board_container)
        self.board_layout.setContentsMargins(10, 10, 10, 10)
        self.board_layout.setSpacing(8)
        self.board_layout.addStretch()
        scroll.setWidget(self.board_container)
        layout.addWidget(scroll, 1)

        self.sync_client.boards_updated.connect(self.update_boards)
        self.sync_client.sync_error.connect(self._on_sync_error)

        self.refresh_room_dropdown()

    def refresh_room_dropdown(self):
        current = self.room_combo.currentText()
        codes = [
            (r.get("code") or "").strip().upper()
            for r in self.sync_client.config.get("rooms", [])
            if (r.get("code") or "").strip()
        ]
        self.room_combo.blockSignals(True)
        self.room_combo.clear()
        self.room_combo.addItems(codes)
        if current and current in codes:
            self.room_combo.setCurrentText(current)
        self.room_combo.blockSignals(False)
        self._render_selected_room(self.room_combo.currentText())

    def _on_sync_now(self):
        self.info_label.setStyleSheet("color: #ffb347; font-size: 10px;")
        self.info_label.setText("Syncing with Supabase...")
        self.orb.trigger_friend_sync()

    def _on_sync_error(self, err: str):
        self.info_label.setStyleSheet("color: #ff6b6b; font-size: 10px;")
        self.info_label.setText(f"Sync issue: {err}")

    def update_boards(self, boards: dict, rejected_rooms: list):
        self.latest_boards = boards or {}
        self.refresh_room_dropdown()
        if rejected_rooms:
            self.info_label.setStyleSheet("color: #ff6b6b; font-size: 10px;")
            self.info_label.setText(f"Password rejected for: {', '.join(rejected_rooms)}")
        else:
            stamp = QTime.currentTime().toString("HH:mm:ss")
            self.info_label.setStyleSheet("color: #88a38c; font-size: 10px;")
            self.info_label.setText(f"Synced across joined rooms  •  Last updated {stamp}")

    def _clear_board_rows(self):
        while self.board_layout.count() > 1:
            item = self.board_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    @staticmethod
    def _fmt_mins(mins: int) -> str:
        mins = max(0, int(mins))
        if mins < 60:
            return f"{mins}m"
        hrs, rem = divmod(mins, 60)
        return f"{hrs}h {rem:02d}m" if rem else f"{hrs}h"

    def _build_member_card(self, rank: int, member: dict, max_today: int, my_username: str) -> QFrame:
        name = member.get("username", "Unknown")
        today_m = int(member.get("today_mins", 0))
        total_m = int(member.get("total_mins", 0))
        status = (member.get("status") or "IDLE").upper()
        online = bool(member.get("online", False))
        is_me = (name.strip().lower() == my_username.strip().lower())
        is_focusing_now = (status == "FOCUS")
        live_tag = "  •  LIVE" if (is_me and self.orb.is_pomo_running and self.orb.is_focus_mode) else ""

        card = QFrame()
        border_col = "#ff6b6b" if is_focusing_now else ("#ffb347" if is_me else "#323244")
        bg_col = "#2b2028" if is_focusing_now else ("#282836" if is_me else "#22222e")
        card.setStyleSheet(f"""
            QFrame {{
                background-color: {bg_col};
                border: 1.5px solid {border_col};
                border-radius: 10px;
            }}
        """)

        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(12, 10, 12, 10)
        card_layout.setSpacing(6)

        top_row = QHBoxLayout()
        top_row.setSpacing(8)

        # Rank medal / number
        rank_colors = {1: "#ffb347", 2: "#cbd5e1", 3: "#d97706"}
        rank_col = rank_colors.get(rank, "#7c859e")
        rank_lbl = QLabel(f"#{rank}")
        rank_lbl.setStyleSheet(f"color: {rank_col}; font-size: 14px; font-weight: bold; border: none; background: transparent;")
        top_row.addWidget(rank_lbl)

        # Online presence dot
        dot_col = "#10b981" if online else "#52586b"
        dot_lbl = QLabel("●" if online else "○")
        dot_lbl.setStyleSheet(f"color: {dot_col}; font-size: 11px; border: none; background: transparent;")
        top_row.addWidget(dot_lbl)

        # Username (+ YOU tag)
        display_name = f"{name} (YOU){live_tag}" if is_me else f"{name}{live_tag}"
        name_lbl = QLabel(display_name)
        name_lbl.setStyleSheet("color: #f1f5f9; font-size: 13px; font-weight: bold; border: none; background: transparent;")
        top_row.addWidget(name_lbl)

        top_row.addStretch()

        # Status badge pill
        status_styles = {
            "FOCUS": ("#ff6b6b", "#381c22", "#6e2b36"),
            "REST":  ("#10b981", "#163329", "#245947"),
            "IDLE":  ("#94a3b8", "#252734", "#3b3f52"),
        }
        fg, bg, bd = status_styles.get(status, status_styles["IDLE"])
        status_pill = QLabel(status)
        status_pill.setStyleSheet(f"""
            color: {fg};
            background-color: {bg};
            border: 1px solid {bd};
            border-radius: 6px;
            padding: 2px 8px;
            font-size: 10px;
            font-weight: bold;
            letter-spacing: 1px;
        """)
        top_row.addWidget(status_pill)
        card_layout.addLayout(top_row)

        # Stats row (Today vs All-Time)
        stats_row = QHBoxLayout()
        today_lbl = QLabel(f"TODAY: {self._fmt_mins(today_m)}")
        today_lbl.setStyleSheet("color: #ffb347; font-size: 12px; font-weight: bold; border: none; background: transparent;")
        stats_row.addWidget(today_lbl)

        stats_row.addStretch()

        lotuses = total_m // 100
        lotus_txt = f"  •  🪷 {lotuses}" if lotuses > 0 else ""
        total_lbl = QLabel(f"ALL-TIME: {self._fmt_mins(total_m)}{lotus_txt}")
        total_lbl.setStyleSheet("color: #88a38c; font-size: 11px; border: none; background: transparent;")
        stats_row.addWidget(total_lbl)
        card_layout.addLayout(stats_row)

        # Relative daily progress bar
        bar = QProgressBar()
        bar.setTextVisible(False)
        bar.setFixedHeight(5)
        bar.setRange(0, max(100, max_today))
        bar.setValue(min(max(100, max_today), today_m))
        chunk_col = "#ff6b6b" if status == "FOCUS" else ("#10b981" if today_m >= 100 else "#ffb347")
        bar.setStyleSheet(f"""
            QProgressBar {{
                background-color: #16161e;
                border: none;
                border-radius: 2px;
            }}
            QProgressBar::chunk {{
                background-color: {chunk_col};
                border-radius: 2px;
            }}
        """)
        card_layout.addWidget(bar)

        return card

    def _render_selected_room(self, room_code: str):
        self._clear_board_rows()
        code = (room_code or "").strip().upper()
        if not code:
            self.summary_pill.setText("NO ROOMS")
            empty = QLabel("No rooms joined yet.\nClick '⚙ ROOMS' above to join or create a study squad.")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setStyleSheet("color: #7c859e; font-size: 12px; padding: 36px 12px;")
            self.board_layout.insertWidget(0, empty)
            return

        members = self.latest_boards.get(code, [])
        if not members:
            self.summary_pill.setText("0 MEMBERS")
            empty = QLabel(f"No members loaded for {code} yet.\nHit '↻ SYNC' to pull the latest board.")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setStyleSheet("color: #7c859e; font-size: 12px; padding: 36px 12px;")
            self.board_layout.insertWidget(0, empty)
            return

        online_count = sum(1 for m in members if m.get("online"))
        focus_count = sum(1 for m in members if (m.get("status") or "").upper() == "FOCUS")
        self.summary_pill.setText(f"{online_count}/{len(members)} ONLINE  •  {focus_count} FOCUSING")

        max_today = max((int(m.get("today_mins", 0)) for m in members), default=100)
        my_username = (self.sync_client.config.get("username") or "").strip()

        for idx, m in enumerate(members, start=1):
            card = self._build_member_card(idx, m, max_today, my_username)
            self.board_layout.insertWidget(self.board_layout.count() - 1, card)

if __name__ == '__main__':
    app = QApplication(sys.argv)
    app_icon = get_app_icon()
    if not app_icon.isNull():
        app.setWindowIcon(app_icon)
    widget = LofiOrb()
    hotkey_filter = GlobalHotkeyFilter(widget)
    widget.hotkey_filter = hotkey_filter
    app.installNativeEventFilter(hotkey_filter)
    widget.show()
    sys.exit(app.exec())