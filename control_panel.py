import tkinter as tk
from tkinter import ttk
from collections import deque
import sounddevice as sd
import numpy as np
import queue
import threading
import time
import math
import os
import configparser
import cv2
from PIL import Image, ImageTk
import traceback
import subprocess
from tkinter import messagebox
import sys
import pygame
import requests

# --- Configuration ---
MIN_DB = -60.0
MAX_DB = 0.0
SMOOTHING_FACTOR = 0.85
PEAK_HOLD_DURATION = 1.5
TEST_TONE_FREQUENCY = 440
INI_FILE_PATH = "mcp_settings.ini"
DROPDOWN_SECTION = "MCP"
DROPDOWN_KEY = "llm_choice"

# --- UPDATED: Added 'lm_studio' to the options list ---
DROPDOWN_OPTIONS = [
    "gemini",
    "ollama",
    "ollama_vision",
    "minitron",
    "lm_studio",
    "ollama_cloud",
]
# -----------------------------------------------------

SENSITIVE_KEYS = ["api_key", "session_id"]


class AudioApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Master Control Panel")
        self.geometry("1400x880")

        pygame.mixer.init()

        self.config = configparser.ConfigParser(interpolation=None)
        self.ini_entries = {}
        self.sensitive_values = {}
        self.input_audio_queue = queue.Queue()
        self.output_audio_queue = queue.Queue()
        self.video_frame_queue = queue.Queue()

        self.currently_playing_path = None
        self.is_paused = False
        self.song_length_seconds = 0
        self.autoplay_var = tk.BooleanVar(value=True)
        self.autodelete_var = tk.BooleanVar(value=False)
        self.styletts_autoplay_var = tk.BooleanVar(value=False)

        self.max_queue_length = 20
        self.max_queue_var = tk.StringVar(value=str(self.max_queue_length))
        self.autoplay_queue = deque(maxlen=self.max_queue_length)

        self.background_song_path = None
        self.background_song_is_paused = False
        self.is_starting_new_song = False
        self.background_resume_time = 0.0

        self.max_duration_var = tk.StringVar(
            value="10"
        )  # Variable for song duration UI

        self.input_stream = None
        self.output_stream = None
        self.is_testing_output = False
        self.output_start_idx = 0
        self.input_smoothed_db = MIN_DB
        self.input_peak_db = MIN_DB
        self.input_peak_hold_time = 0
        self.output_smoothed_db = MIN_DB
        self.output_peak_db = MIN_DB
        self.output_peak_hold_time = 0
        self.vision_thread = None
        self.stop_vision_thread = False

        self.music_downloader_enabled_var = tk.BooleanVar(value=True)

        self.create_widgets()
        self.populate_device_lists()
        self.populate_camera_list()
        self.reload_ini_ui()
        self.process_audio_queues()
        self.process_video_queue()
        self.update_song_progress()
        self.check_for_autoplay()

        self.protocol("WM_DELETE_WINDOW", self.on_closing)

    def create_widgets(self):
        notebook = ttk.Notebook(self)
        notebook.pack(fill="both", expand=True, padx=10, pady=10)

        audio_ini_tab = ttk.Frame(notebook)
        notebook.add(audio_ini_tab, text="Audio & General Settings")

        vision_tab = ttk.Frame(notebook)
        notebook.add(vision_tab, text="Vision Settings")

        neurosync_tab = ttk.Frame(notebook)
        notebook.add(neurosync_tab, text="Neurosync Settings")

        music_requests_tab = ttk.Frame(notebook)
        notebook.add(music_requests_tab, text="Music Requests")

        extras_tab = ttk.Frame(notebook)
        notebook.add(extras_tab, text="Extras")

        main_paned_window = tk.PanedWindow(
            audio_ini_tab, orient=tk.HORIZONTAL, sashrelief=tk.RAISED, bd=2
        )
        main_paned_window.pack(fill="both", expand=True)
        left_panel = ttk.Frame(main_paned_window)
        right_panel = ttk.Frame(main_paned_window)
        main_paned_window.add(left_panel, width=450, minsize=400)
        main_paned_window.add(right_panel, minsize=500)
        input_frame = ttk.LabelFrame(
            left_panel, text="Microphone Input (AI Hearing)", padding=(10, 5)
        )
        input_frame.pack(fill="x", expand=False)
        output_frame = ttk.LabelFrame(
            left_panel, text="Audio Output (AI Speech)", padding=(10, 5)
        )
        output_frame.pack(pady=10, fill="x", expand=False)

        self.setup_input_widgets(input_frame)
        self.setup_output_widgets(output_frame)
        self.setup_ini_widgets(right_panel)
        self.setup_vision_widgets(vision_tab)
        self.setup_neurosync_widgets(neurosync_tab)
        self.setup_music_requests_widgets(music_requests_tab)
        self.setup_extras_widgets(extras_tab)

    def setup_music_requests_widgets(self, parent_frame):
        downloader_frame = ttk.LabelFrame(
            parent_frame, text="Song Requests", padding=10
        )
        downloader_frame.pack(fill="x", padx=10, pady=10)

        warning_text = "(Use at your own risk, this can break the TOS for your site)"
        warning_label = ttk.Label(downloader_frame, text=warning_text, foreground="red")
        warning_label.grid(
            row=0, column=0, columnspan=2, padx=5, pady=(0, 10), sticky="w"
        )

        top_right_controls_frame = ttk.Frame(downloader_frame)
        top_right_controls_frame.grid(row=0, column=2, sticky="e")

        save_music_settings_button = ttk.Button(
            top_right_controls_frame,
            text="Enable New Settings",
            command=self.save_ini_file,
        )
        save_music_settings_button.pack(side="left", padx=(0, 10))

        ttk.Label(top_right_controls_frame, text="Max Duration (min):").pack(
            side="left", padx=(10, 2)
        )
        duration_spinbox = ttk.Spinbox(
            top_right_controls_frame,
            from_=1,
            to=60,
            textvariable=self.max_duration_var,
            width=5,
        )
        duration_spinbox.pack(side="left")

        enable_check = ttk.Checkbutton(
            top_right_controls_frame,
            text="Enable Music Request System",
            variable=self.music_downloader_enabled_var,
        )
        enable_check.pack(side="left", padx=10)

        ttk.Label(downloader_frame, text="Song Title:").grid(
            row=1, column=0, padx=5, pady=5, sticky="w"
        )
        self.song_title_entry = ttk.Entry(downloader_frame, width=40)
        self.song_title_entry.grid(row=1, column=1, padx=5, pady=5, sticky="ew")

        ttk.Label(downloader_frame, text="Artist:").grid(
            row=2, column=0, padx=5, pady=5, sticky="w"
        )
        self.artist_entry = ttk.Entry(downloader_frame, width=40)
        self.artist_entry.grid(row=2, column=1, padx=5, pady=5, sticky="ew")

        downloader_frame.grid_columnconfigure(1, weight=1)

        self.download_button = ttk.Button(
            downloader_frame,
            text="Find and Download MP3",
            command=self.start_music_download,
        )
        self.download_button.grid(
            row=1, column=2, rowspan=2, padx=10, pady=5, sticky="nsew"
        )

        player_frame = ttk.LabelFrame(parent_frame, text="Music Player", padding=10)
        player_frame.pack(fill="x", padx=10, pady=(0, 10))

        ttk.Label(player_frame, text="Select Song:").grid(
            row=0, column=0, padx=5, pady=5, sticky="w"
        )
        self.song_combobox = ttk.Combobox(player_frame, state="readonly", width=50)
        self.song_combobox.grid(
            row=0, column=1, columnspan=2, padx=5, pady=5, sticky="ew"
        )
        refresh_button = ttk.Button(
            player_frame, text="Refresh List", command=self.populate_song_list
        )
        refresh_button.grid(row=0, column=3, padx=5, pady=5)

        controls_frame = ttk.Frame(player_frame)
        controls_frame.grid(row=1, column=0, columnspan=4, pady=5)
        self.play_button = ttk.Button(
            controls_frame, text="Play", command=self.play_song
        )
        self.play_button.pack(side="left", padx=5)
        self.pause_button = ttk.Button(
            controls_frame, text="Pause", command=self.pause_song
        )
        self.pause_button.pack(side="left", padx=5)
        self.stop_button = ttk.Button(
            controls_frame, text="Stop", command=self.stop_song
        )
        self.stop_button.pack(side="left", padx=5)
        autoplay_check = ttk.Checkbutton(
            controls_frame, text="Autoplay after download", variable=self.autoplay_var
        )
        autoplay_check.pack(side="left", padx=10)
        autodelete_check = ttk.Checkbutton(
            controls_frame, text="Delete after playing", variable=self.autodelete_var
        )
        autodelete_check.pack(side="left", padx=5)
        ttk.Label(controls_frame, text="Max Queue Size:").pack(
            side="left", padx=(15, 5)
        )
        queue_spinbox = ttk.Spinbox(
            controls_frame, from_=1, to=100, textvariable=self.max_queue_var, width=5
        )
        queue_spinbox.pack(side="left")

        self.now_playing_label = ttk.Label(player_frame, text="Now Playing: None")
        self.now_playing_label.grid(
            row=2, column=0, columnspan=4, sticky="w", padx=5, pady=(5, 0)
        )
        self.time_label = ttk.Label(player_frame, text="Time Remaining: --:--")
        self.time_label.grid(row=3, column=0, columnspan=4, sticky="w", padx=5)

        ttk.Label(player_frame, text="Background Song:").grid(
            row=4, column=0, padx=5, pady=(10, 5), sticky="w"
        )
        self.background_song_combobox = ttk.Combobox(
            player_frame, state="readonly", width=50
        )
        self.background_song_combobox.grid(
            row=4, column=1, columnspan=2, padx=5, pady=(10, 5), sticky="ew"
        )

        bg_controls_frame = ttk.Frame(player_frame)
        bg_controls_frame.grid(row=4, column=3, padx=5, pady=(10, 5), sticky="w")

        bg_refresh_button = ttk.Button(
            bg_controls_frame,
            text="Refresh",
            command=self.populate_background_song_list,
        )
        bg_refresh_button.pack(side="left", padx=5)
        set_bg_button = ttk.Button(
            bg_controls_frame, text="Set", command=self.set_as_background_song
        )
        set_bg_button.pack(side="left")
        stop_bg_button = ttk.Button(
            bg_controls_frame, text="Stop BG", command=self.stop_background_song
        )
        stop_bg_button.pack(side="left", padx=5)

        player_frame.grid_columnconfigure(1, weight=1)

        log_frame = ttk.LabelFrame(parent_frame, text="Download Log", padding=10)
        log_frame.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        self.download_log = tk.Text(
            log_frame, height=10, state="disabled", bg="#f0f0f0"
        )
        self.download_log.pack(fill="both", expand=True)

        self.populate_song_list()
        self.populate_background_song_list()

    def populate_background_song_list(self):
        bg_dir = "background_songs"
        if not os.path.isdir(bg_dir):
            try:
                os.makedirs(bg_dir)
            except OSError:
                pass

        self.background_song_combobox.set("")
        self.background_song_combobox["values"] = []

        songs = sorted([f for f in os.listdir(bg_dir) if f.endswith(".mp3")])

        self.background_song_combobox["values"] = songs

        if songs:
            self.background_song_combobox.current(0)
        else:
            self.background_song_combobox.set("No background songs found")

    def set_as_background_song(self):
        selected_song = self.background_song_combobox.get()
        if not selected_song or "No background songs found" in selected_song:
            messagebox.showwarning(
                "No Song Selected",
                "Please select a song from the background music list to set.",
            )
            return

        self.background_song_path = os.path.join("background_songs", selected_song)
        if not os.path.exists(self.background_song_path):
            messagebox.showerror(
                "File Not Found", f"The song '{selected_song}' could not be found."
            )
            self.background_song_path = None
            return

        print(f"PLAYER: Set '{selected_song}' as the background track.")

        if not pygame.mixer.music.get_busy():
            self.background_song_is_paused = False
            pygame.mixer.music.load(self.background_song_path)
            pygame.mixer.music.play(loops=-1)
            self.currently_playing_path = self.background_song_path
            self.now_playing_label.config(
                text=f"Background: {os.path.basename(self.background_song_path)}"
            )
            self.time_label.config(text="Time Remaining: ∞ (Looping)")
            self.is_starting_new_song = True

    def start_music_download(self):
        song = self.song_title_entry.get().strip()
        artist = self.artist_entry.get().strip()
        if not song and not artist:
            messagebox.showwarning(
                "Empty Search", "Please enter at least a song title or an artist."
            )
            return

        query = " ".join(filter(None, [song, artist]))
        MCP_HOST = self.config.get("MCP", "host", fallback="127.0.0.1")
        MCP_PORT = self.config.get("MCP", "port", fallback="5000")
        api_url = f"http://{MCP_HOST}:{MCP_PORT}/add_to_download_queue"

        log_message = (
            f"Sending request to download: '{query}' to {api_url}\n" + "-" * 50 + "\n"
        )
        self.download_log.config(state="normal")
        self.download_log.delete("1.0", tk.END)
        self.download_log.insert(tk.END, log_message)
        self.download_log.see(tk.END)
        self.download_log.config(state="disabled")
        self.download_button.config(state="disabled")

        threading.Thread(
            target=self.send_download_request, args=(api_url, query), daemon=True
        ).start()

    def send_download_request(self, url, query):
        try:
            payload = {"query": query}
            response = requests.post(url, json=payload, timeout=10)
            log_update = (
                "Successfully added to the download queue.\n"
                if response.status_code == 200
                else f"Error: Server responded with status {response.status_code}\nResponse: {response.text}\n"
            )
        except requests.exceptions.RequestException as e:
            log_update = f"!!! CRITICAL ERROR: Could not connect to the MCP API.\nMake sure the Flask server is running on {url}\nError details: {e}\n"
        finally:
            self.after(0, self.update_log_and_button, log_update)

    def update_log_and_button(self, log_message):
        self.download_log.config(state="normal")
        self.download_log.insert(tk.END, log_message)
        self.download_log.see(tk.END)
        self.download_log.config(state="disabled")
        self.download_button.config(state="normal")

    def populate_song_list(self):
        requests_dir = "requests"
        if not os.path.isdir(requests_dir):
            try:
                os.makedirs(requests_dir)
            except OSError:
                pass

        self.song_combobox.set("")
        self.song_combobox["values"] = []

        songs = sorted([f for f in os.listdir(requests_dir) if f.endswith(".mp3")])

        self.song_combobox["values"] = songs

        if songs:
            self.song_combobox.current(0)
        else:
            self.song_combobox.set("No songs found")

    def play_song(self):
        selected_song = self.song_combobox.get()
        if not selected_song or "No songs found" in selected_song:
            return

        song_path = os.path.join("requests", selected_song)
        if not os.path.exists(song_path):
            messagebox.showerror(
                "File Not Found", f"The song '{selected_song}' could not be found."
            )
            self.populate_song_list()
            return

        if self.is_paused and song_path == self.currently_playing_path:
            pygame.mixer.music.unpause()
            self.is_paused = False
            self.play_button.config(text="Play")
        else:
            try:
                pygame.mixer.music.load(song_path)
                pygame.mixer.music.play()
                self.currently_playing_path = song_path
                self.is_paused = False
                sound = pygame.mixer.Sound(song_path)
                self.song_length_seconds = sound.get_length()
                self.now_playing_label.config(text=f"Now Playing: {selected_song}")
            except pygame.error as e:
                messagebox.showerror("Player Error", f"Could not play song: {e}")

    def pause_song(self):
        if pygame.mixer.music.get_busy() and not self.is_paused:
            pygame.mixer.music.pause()
            self.is_paused = True
            self.play_button.config(text="Unpause")

    def stop_song(self):
        self.background_song_is_paused = False
        self.background_resume_time = 0.0
        pygame.mixer.music.stop()
        self.currently_playing_path = None
        self.is_paused = False
        self.now_playing_label.config(text="Now Playing: None")
        self.time_label.config(text="Time Remaining: --:--")
        self.play_button.config(text="Play")

    def stop_background_song(self):
        print("PLAYER: Stop background music command received.")
        if (
            pygame.mixer.music.get_busy()
            and self.currently_playing_path == self.background_song_path
        ):
            self.stop_song()
        self.background_song_path = None
        self.background_song_is_paused = False
        self.background_resume_time = 0.0
        self.background_song_combobox.set("No background songs found")

    def _format_time(self, seconds):
        if seconds < 0:
            seconds = 0
        minutes, sec = divmod(int(seconds), 60)
        return f"{minutes:02d}:{sec:02d}"

    def update_song_progress(self):
        is_currently_busy = pygame.mixer.music.get_busy()

        if self.is_starting_new_song:
            if is_currently_busy:
                print("PLAYER: Lock released. New song is confirmed playing.")
                self.is_starting_new_song = False
            self.after(500, self.update_song_progress)
            return

        if self.autoplay_queue and self.autoplay_var.get():
            if (
                not is_currently_busy
                or self.currently_playing_path == self.background_song_path
            ):
                if is_currently_busy:
                    print("PLAYER: Pausing background music for a request.")
                    self.background_resume_time = pygame.mixer.music.get_pos() / 1000.0
                    pygame.mixer.music.stop()
                    self.background_song_is_paused = True

                next_song = self.autoplay_queue.popleft()
                print(
                    f"QUEUE: Playing next song: '{next_song}'. ({len(self.autoplay_queue)} remaining)."
                )
                if next_song in self.song_combobox["values"]:
                    self.song_combobox.set(next_song)
                    self.play_song()
                    self.is_starting_new_song = True
                else:
                    print(f"QUEUE ERROR: Song '{next_song}' not found. Skipping.")

        elif is_currently_busy and not self.is_paused:
            if self.currently_playing_path != self.background_song_path:
                current_pos_ms = pygame.mixer.music.get_pos()
                time_left = self.song_length_seconds - (current_pos_ms / 1000.0)
                self.time_label.config(
                    text=f"Time Remaining: {self._format_time(time_left)}"
                )
            else:
                self.time_label.config(text="Time Remaining: ∞ (Looping)")

        elif not is_currently_busy and self.currently_playing_path is not None:
            if self.currently_playing_path != self.background_song_path:
                print(
                    f"PLAYER: Request song finished - {os.path.basename(self.currently_playing_path or '')}"
                )
                song_path_to_delete = self.currently_playing_path
                self.currently_playing_path = None
                self.now_playing_label.config(text="Now Playing: None")
                self.time_label.config(text="Time Remaining: --:--")
                if self.autodelete_var.get() and song_path_to_delete:
                    try:
                        os.remove(song_path_to_delete)
                        print(
                            f"AUTODELETE: Deleted '{os.path.basename(song_path_to_delete)}'"
                        )
                        self.populate_song_list()
                    except Exception as e:
                        print(f"AUTODELETE ERROR: {e}")
            elif self.currently_playing_path == self.background_song_path:
                self.currently_playing_path = None

        elif not is_currently_busy and self.background_song_path:
            if self.background_song_is_paused:
                print(
                    f"PLAYER: Resuming background music from {self.background_resume_time:.2f} seconds."
                )
                pygame.mixer.music.load(self.background_song_path)
                pygame.mixer.music.play(loops=-1, start=self.background_resume_time)
                self.background_song_is_paused = False
                self.currently_playing_path = self.background_song_path
            else:
                print("PLAYER: Starting background music from beginning.")
                pygame.mixer.music.load(self.background_song_path)
                pygame.mixer.music.play(loops=-1)
                self.currently_playing_path = self.background_song_path
                self.background_resume_time = 0.0

            self.now_playing_label.config(
                text=f"Background: {os.path.basename(self.background_song_path)}"
            )
            self.is_starting_new_song = True

        self.after(500, self.update_song_progress)

    def check_for_autoplay(self):
        autoplay_file = "autoplay.txt"
        if os.path.exists(autoplay_file):
            try:
                with open(autoplay_file, "r", encoding="utf-8") as f:
                    song_filename = f.readline().strip()
                os.remove(autoplay_file)
                if song_filename:
                    self.populate_song_list()
                    self.autoplay_queue.append(song_filename)
                    print(
                        f"QUEUE: Added '{song_filename}'. ({len(self.autoplay_queue)} song(s) waiting)."
                    )
            except Exception as e:
                print(f"AUTOPLAY ERROR: Could not process autoplay file: {e}")
                if os.path.exists(autoplay_file):
                    os.remove(autoplay_file)
        self.after(1000, self.check_for_autoplay)

    def on_closing(self):
        pygame.mixer.quit()
        self.stop_vision_thread = True
        self.is_testing_output = False
        if self.input_stream:
            self.input_stream.close()
        if self.output_stream:
            self.output_stream.close()
        self.destroy()

    def setup_neurosync_widgets(self, parent_frame):
        def create_scrollable_frame(parent, text_label):
            ini_frame = ttk.LabelFrame(parent, text=text_label)
            ini_frame.pack(fill="both", expand=True, padx=5, pady=5)
            canvas = tk.Canvas(ini_frame)
            scrollbar = ttk.Scrollbar(
                ini_frame, orient="vertical", command=canvas.yview
            )
            scrollable_frame = ttk.Frame(canvas)
            canvas_window = canvas.create_window(
                (0, 0), window=scrollable_frame, anchor="nw"
            )
            canvas.bind(
                "<Configure>", lambda e: canvas.itemconfig(canvas_window, width=e.width)
            )
            scrollable_frame.bind(
                "<Configure>",
                lambda e: canvas.configure(scrollregion=canvas.bbox("all")),
            )
            canvas.configure(yscrollcommand=scrollbar.set)
            canvas.pack(side="left", fill="both", expand=True, padx=5, pady=5)
            scrollbar.pack(side="right", fill="y")
            return scrollable_frame

        neurosync_paned_window = tk.PanedWindow(
            parent_frame, orient=tk.HORIZONTAL, sashrelief=tk.RAISED, bd=2
        )
        neurosync_paned_window.pack(fill="both", expand=True)
        left_pane = ttk.Frame(neurosync_paned_window)
        neurosync_paned_window.add(left_pane, width=500, minsize=400)
        self.neurosync_api_scrollable_frame = create_scrollable_frame(
            left_pane, "Neurosync Local API"
        )
        right_pane = ttk.Frame(neurosync_paned_window)
        neurosync_paned_window.add(right_pane)
        self.neurosync_main_scrollable_frame = create_scrollable_frame(
            right_pane, "Neurosync & Watcher"
        )

    def setup_vision_widgets(self, parent_frame):
        vision_paned_window = tk.PanedWindow(
            parent_frame, orient=tk.VERTICAL, sashrelief=tk.RAISED, bd=2
        )
        vision_paned_window.pack(fill="both", expand=True, padx=5, pady=5)
        preview_frame = ttk.LabelFrame(
            vision_paned_window, text="Camera Preview", padding=10
        )
        vision_paned_window.add(preview_frame, height=480)
        self.video_label = tk.Label(
            preview_frame, bg="black", text="Preview will appear here", fg="white"
        )
        self.video_label.pack(fill="both", expand=True)
        vision_settings_frame = ttk.Frame(vision_paned_window, padding=(10, 10))
        vision_paned_window.add(vision_settings_frame)
        controls_frame = ttk.Frame(vision_settings_frame)
        controls_frame.pack(fill="x", pady=5, anchor="n")
        ttk.Label(controls_frame, text="Available Cameras:").pack(
            side="left", padx=(0, 10)
        )
        self.camera_combobox = ttk.Combobox(controls_frame, state="readonly", width=10)
        self.camera_combobox.pack(side="left", padx=10)
        start_btn = ttk.Button(
            controls_frame, text="Start Preview", command=self.start_camera_preview
        )
        start_btn.pack(side="left", padx=10)
        stop_btn = ttk.Button(
            controls_frame, text="Stop Preview", command=self.stop_camera_preview
        )
        stop_btn.pack(side="left", padx=10)
        saved_device_frame = ttk.Frame(vision_settings_frame)
        saved_device_frame.pack(fill="x", pady=5, anchor="n")
        ttk.Label(saved_device_frame, text="Saved Camera Index:").pack(side="left")
        self.saved_camera_device_var = tk.StringVar(value="None")
        ttk.Entry(
            saved_device_frame,
            textvariable=self.saved_camera_device_var,
            state="readonly",
        ).pack(side="left", fill="x", expand=True, padx=10)
        vlm_frame = ttk.LabelFrame(
            vision_settings_frame, text="Vision Language Model Settings", padding=10
        )
        vlm_frame.pack(fill="x", expand=True, pady=(10, 0), anchor="n")
        ttk.Label(vlm_frame, text="SmolVLM Model ID:").pack(side="left", padx=(0, 10))
        self.smol_vlm_entry = ttk.Entry(vlm_frame)
        self.smol_vlm_entry.pack(side="left", fill="x", expand=True)
        self.vision_ini_container = ttk.Frame(vision_settings_frame)
        self.vision_ini_container.pack(fill="both", expand=True, pady=10, anchor="n")

    def setup_ini_widgets(self, parent_frame):
        ini_frame = ttk.LabelFrame(parent_frame, text="mcp_settings.ini (General)")
        ini_frame.pack(fill="both", expand=True)
        ini_frame.bind("<Enter>", self._bind_mousewheel_for_right_pane)
        ini_frame.bind("<Leave>", self._unbind_mousewheel_for_right_pane)
        self.ini_canvas = tk.Canvas(ini_frame)
        scrollbar = ttk.Scrollbar(
            ini_frame, orient="vertical", command=self.ini_canvas.yview
        )
        self.scrollable_frame = ttk.Frame(self.ini_canvas)
        self.canvas_window = self.ini_canvas.create_window(
            (0, 0), window=self.scrollable_frame, anchor="nw"
        )
        self.ini_canvas.bind("<Configure>", self._on_canvas_configure)
        self.scrollable_frame.bind(
            "<Configure>",
            lambda e: self.ini_canvas.configure(
                scrollregion=self.ini_canvas.bbox("all")
            ),
        )
        self.ini_canvas.configure(yscrollcommand=scrollbar.set)
        self.ini_canvas.pack(side="left", fill="both", expand=True, padx=5, pady=5)
        scrollbar.pack(side="right", fill="y")
        button_frame = ttk.Frame(parent_frame)
        button_frame.pack(fill="x", pady=(5, 0))
        save_button = ttk.Button(
            button_frame, text="Save All Settings", command=self.save_ini_file
        )
        save_button.pack(side="left", expand=True, fill="x", padx=5)
        run_neurosync_button = ttk.Button(
            button_frame,
            text="1. Neurosync Local API",
            command=self.run_neurosync_api_script,
        )
        run_neurosync_button.pack(side="left", expand=True, fill="x", padx=5)
        run_watcher_button = ttk.Button(
            button_frame,
            text="2. Neurosync Watcher To Face",
            command=self.run_watcher_to_face_script,
        )
        run_watcher_button.pack(side="left", expand=True, fill="x", padx=5)
        run_script_button = ttk.Button(
            button_frame, text="3. MCP", command=self.run_main_script
        )
        run_script_button.pack(side="left", expand=True, fill="x", padx=5)
        run_styletts2_button = ttk.Button(
            button_frame, text="4a. StyleTTS2", command=self.run_styletts2_script
        )
        run_styletts2_button.pack(side="left", expand=True, fill="x", padx=5)

        # New LuxTTS Button
        run_luxtts_button = ttk.Button(
            button_frame, text="4b. LuxTTS", command=self.run_luxtts_script
        )
        run_luxtts_button.pack(side="left", expand=True, fill="x", padx=5)

        run_vision_button = ttk.Button(
            button_frame, text="5. Vision", command=self.run_vision_script
        )
        run_vision_button.pack(side="left", expand=True, fill="x", padx=5)
        reload_button = ttk.Button(
            button_frame, text="Reload All Settings", command=self.reload_ini_ui
        )
        reload_button.pack(side="left", expand=True, fill="x", padx=5)

    def setup_extras_widgets(self, parent_frame):
        """Layout for the Extras tab."""
        container = ttk.Frame(parent_frame, padding=20)
        container.pack(fill="both", expand=True)

        header = ttk.Label(
            container, text="Extra Tools & Utilities", font=("Helvetica", 14, "bold")
        )
        header.pack(pady=(0, 20))

        # --- EXTRAS BUTTON SECTION ---
        scripts_frame = ttk.LabelFrame(container, text="Custom Scripts", padding=10)
        scripts_frame.pack(fill="x", pady=5)

        # BUTTON 1: Runs your custom script
        run_extra_btn = ttk.Button(
            scripts_frame,
            text="Run Custom Extra Script",
            command=lambda: self._run_start_script("extra_script.bat"),
        )
        run_extra_btn.pack(side="left", padx=5)

        # BUTTON: Chat Logger
        run_chat_logger_btn = ttk.Button(
            scripts_frame,
            text="Chat Logger & Transcription",
            command=lambda: self._run_start_script("start_top5.bat"),
        )
        run_chat_logger_btn.pack(side="left", padx=5)

        # BUTTON 2: Opens the scripts folder so you can see what's inside
        open_scripts_btn = ttk.Button(
            scripts_frame,
            text="Open Start Scripts Folder",
            command=lambda: os.startfile(os.path.join(os.getcwd(), "start_scripts")),
        )
        open_scripts_btn.pack(side="left", padx=5)

        # --- SYSTEM INFO SECTION ---
        info_frame = ttk.LabelFrame(container, text="System Info", padding=10)
        info_frame.pack(fill="x", pady=15)

        ttk.Label(info_frame, text=f"Python Version: {sys.version.split()[0]}").pack(
            anchor="w"
        )
        ttk.Label(info_frame, text=f"Working Directory: {os.getcwd()}").pack(anchor="w")

        # --- FOLDER SHORTCUTS ---
        folder_frame = ttk.LabelFrame(
            container, text="Quick Access Folders", padding=10
        )
        folder_frame.pack(fill="x", pady=5)

        def open_folder(folder_name):
            path = os.path.join(os.getcwd(), folder_name)
            if not os.path.exists(path):
                try:
                    os.makedirs(path)
                except OSError:
                    pass
            os.startfile(path)

        btn_req = ttk.Button(
            folder_frame,
            text="Open Requests Folder",
            command=lambda: open_folder("requests"),
        )
        btn_req.pack(side="left", padx=5)

        btn_bg = ttk.Button(
            folder_frame,
            text="Open Background Songs Folder",
            command=lambda: open_folder("background_songs"),
        )
        btn_bg.pack(side="left", padx=5)

        # --- DEBUG SECTION ---
        log_frame = ttk.LabelFrame(container, text="Debug Tools", padding=10)
        log_frame.pack(fill="both", expand=True, pady=10)

        def clear_log():
            self.download_log.config(state="normal")
            self.download_log.delete("1.0", tk.END)
            self.download_log.config(state="disabled")

        clear_btn = ttk.Button(
            log_frame, text="Clear Music Download Log", command=clear_log
        )
        clear_btn.pack(anchor="nw")

    def run_neurosync_api_script(self):
        self._run_start_script("start_neurosync_localapi.bat")

    def run_watcher_to_face_script(self):
        self._run_start_script("start_neurosync_watcher_to_face.bat")

    def run_main_script(self):
        self._run_start_script("start_mcp.bat")

    def run_styletts2_script(self):
        self._run_start_script("Start_StyleTTS2.bat")

    def run_luxtts_script(self):
        self._run_start_script("start_luxtts.bat")

    def run_vision_script(self):
        self._run_start_script("start_vision.bat")

    def _run_start_script(self, bat_file_name):
        script_path = os.path.join(
            os.path.dirname(__file__), "start_scripts", bat_file_name
        )
        try:
            if os.path.exists(script_path):
                subprocess.Popen(
                    script_path, creationflags=subprocess.CREATE_NEW_CONSOLE
                )
            else:
                messagebox.showerror(
                    "Error",
                    f"File not found:\n{script_path}\n\nPlease make sure the file exists in the 'start_scripts' folder.",
                )
        except Exception as e:
            messagebox.showerror("Error", f"Could not launch script:\n{e}")

    def _on_right_pane_mousewheel(self, event):
        if event.num == 5 or event.delta < 0:
            self.ini_canvas.yview_scroll(1, "units")
        if event.num == 4 or event.delta > 0:
            self.ini_canvas.yview_scroll(-1, "units")

    def _bind_mousewheel_for_right_pane(self, event):
        self.bind_all("<MouseWheel>", self._on_right_pane_mousewheel)

    def _unbind_mousewheel_for_right_pane(self, event):
        self.unbind_all("<MouseWheel>")

    def _on_canvas_configure(self, event):
        self.ini_canvas.itemconfig(self.canvas_window, width=event.width)

    def _read_ini_safely(self):
        try:
            self.config.read(INI_FILE_PATH, encoding="utf-8")
            return True
        except FileNotFoundError:
            return False

    def reload_ini_ui(self):
        if not self._read_ini_safely():
            return

        if self.config.has_section("MusicDownloader"):
            downloader_enabled = self.config.getboolean(
                "MusicDownloader", "enabled", fallback=True
            )
            self.music_downloader_enabled_var.set(downloader_enabled)

            queue_length_str = self.config.get(
                "MusicDownloader", "max_queue_length", fallback="20"
            )
            try:
                self.max_queue_length = int(queue_length_str)
            except ValueError:
                self.max_queue_length = 20

            duration_seconds_str = self.config.get(
                "MusicDownloader", "max_download_duration_seconds", fallback="600"
            )
            try:
                duration_minutes = int(duration_seconds_str) // 60
                self.max_duration_var.set(str(duration_minutes))
            except ValueError:
                self.max_duration_var.set("10")
        else:
            self.music_downloader_enabled_var.set(True)
            self.max_queue_length = 20
            self.max_duration_var.set("10")

        self.max_queue_var.set(str(self.max_queue_length))
        self.autoplay_queue = deque(self.autoplay_queue, maxlen=self.max_queue_length)
        print(f"PLAYER: Autoplay queue size set to {self.max_queue_length}")

        for container in [
            self.scrollable_frame,
            self.vision_ini_container,
            self.neurosync_api_scrollable_frame,
            self.neurosync_main_scrollable_frame,
        ]:
            for widget in container.winfo_children():
                widget.destroy()
        self.ini_entries.clear()
        self.sensitive_values.clear()

        # Updated mapping to include StyleTTS
        section_container_map = {
            "VisionService": self.vision_ini_container,
            "NeurosyncLocalAPI": self.neurosync_api_scrollable_frame,
            "Neurosync": self.neurosync_main_scrollable_frame,
            "Watcher": self.neurosync_main_scrollable_frame,
            "LiveLink": self.neurosync_main_scrollable_frame,
            "LuxTTS": self.scrollable_frame,
            "StyleTTS": self.scrollable_frame,
        }

        default_container = self.scrollable_frame
        for section in self.config.sections():
            if section == "Audio":
                continue
            parent_container = section_container_map.get(section, default_container)
            if not parent_container:
                continue
            self.ini_entries[section] = {}
            section_frame = ttk.LabelFrame(parent_container, text=section, padding=10)

            for key, value in self.config.items(section):
                if section == "VisionService" and key in (
                    "camera_index",
                    "smol_vlm_model_id",
                ):
                    continue

                row_frame = ttk.Frame(section_frame)
                row_frame.pack(fill="x", pady=2, padx=2)
                ttk.Label(row_frame, text=f"{key}:", width=20).pack(
                    side="left", anchor="n", pady=2
                )

                widget = None

                # --- CUSTOM SLIDER FOR STYLETTS VOLUME BOOST ---
                if section == "StyleTTS" and key == "volume_boost":
                    slider_frame = ttk.Frame(row_frame)
                    slider_frame.pack(side="left", fill="x", expand=True)

                    try:
                        current_val = float(value)
                    except ValueError:
                        current_val = 1.0

                    # Use a DoubleVar so .get() works easily
                    vol_var = tk.DoubleVar(value=current_val)

                    # Label to show the numeric value next to the slider
                    val_label = ttk.Label(slider_frame, text=f"{current_val:.1f}")
                    val_label.pack(side="right", padx=(5, 0))

                    def update_label(v, label=val_label):
                        label.config(text=f"{float(v):.1f}")

                    scale = ttk.Scale(
                        slider_frame,
                        from_=0.0,
                        to=5.0,
                        variable=vol_var,
                        command=update_label,
                    )
                    scale.pack(side="left", fill="x", expand=True)

                    # Store the VARIABLE, not the widget, so .get() returns the float
                    widget = vol_var

                # --- CHECKBOX FOR STYLETTS AUTOPLAY ---
                elif section == "StyleTTS" and key == "autoplay":
                    autoplay_var = tk.BooleanVar(value=value.lower() == "true")
                    cb = ttk.Checkbutton(row_frame, variable=autoplay_var)
                    cb.pack(side="left", padx=5)
                    widget = autoplay_var
                    self.styletts_autoplay_var = autoplay_var

                # --- SENSITIVE DATA HANDLING ---
                elif key in SENSITIVE_KEYS:
                    widget_frame = ttk.Frame(row_frame)
                    widget_frame.pack(side="left", fill="x", expand=True)
                    widget = ttk.Entry(widget_frame, show="*")
                    widget.insert(0, value)
                    widget.pack(side="left", fill="x", expand=True)
                    self.sensitive_values[widget] = value
                    toggle_button = ttk.Button(widget_frame, text="Show", width=5)
                    toggle_button.config(
                        command=lambda w=widget,
                        b=toggle_button: self.toggle_sensitive_field(w, b)
                    )
                    toggle_button.pack(side="left", padx=(5, 0))

                # --- DROPDOWNS ---
                elif section == DROPDOWN_SECTION and key == DROPDOWN_KEY:
                    widget = ttk.Combobox(
                        row_frame, values=DROPDOWN_OPTIONS, state="readonly"
                    )
                    if value in DROPDOWN_OPTIONS:
                        widget.set(value)
                    widget.pack(side="left", fill="x", expand=True)

                # --- STANDARD TEXT ENTRIES ---
                else:
                    widget = ttk.Entry(row_frame)
                    widget.insert(0, value)
                    widget.pack(side="left", fill="x", expand=True)

                if widget:
                    self.ini_entries[section][key] = widget

            if section_frame.winfo_children():
                section_frame.pack(fill="x", expand=False, padx=5, pady=5)

        if self.config.has_section("Audio"):
            self.selected_input_device_var.set(
                self.config.get("Audio", "selected_input", fallback="None")
            )
            self.selected_output_device_var.set(
                self.config.get("Audio", "selected_output", fallback="None")
            )
        if self.config.has_section("VisionService"):
            saved_index = self.config.get(
                "VisionService", "camera_index", fallback="None"
            )
            self.saved_camera_device_var.set(saved_index)
            if (
                hasattr(self, "camera_combobox")
                and saved_index in self.camera_combobox["values"]
            ):
                self.camera_combobox.set(saved_index)
            vlm_model_id = self.config.get(
                "VisionService",
                "smol_vlm_model_id",
                fallback="HuggingFaceTB/SmolVLM-500M-Instruct",
            )
            if hasattr(self, "smol_vlm_entry"):
                self.smol_vlm_entry.delete(0, tk.END)
                self.smol_vlm_entry.insert(0, vlm_model_id)

    def _send_runtime_update(self, key, value):
        try:
            MCP_HOST = self.config.get("MCP", "host", fallback="127.0.0.1")
            MCP_PORT = self.config.get("MCP", "port", fallback="5000")
            api_url = f"http://{MCP_HOST}:{MCP_PORT}/update_runtime_setting"
            payload = {"key": key, "value": value}
            requests.post(api_url, json=payload, timeout=3)
            print(f"CONTROL PANEL: Sent live update for '{key}' to MCP.")
        except Exception:
            pass

    def save_ini_file(self):
        music_downloader_enabled_state = self.music_downloader_enabled_var.get()

        for section, keys in self.ini_entries.items():
            for key, widget in keys.items():
                value = ""

                # FIX: Check if it's a DoubleVar (Slider) or BooleanVar (Checkbox) first.
                # DoubleVar is unhashable, so we cannot check 'if widget in self.sensitive_values'
                if isinstance(widget, tk.DoubleVar):
                    value = widget.get()
                elif isinstance(widget, tk.BooleanVar):
                    value = str(widget.get()).lower()

                # If it's a standard UI widget (Entry, Combobox)
                else:
                    if widget in self.sensitive_values:
                        value = self.sensitive_values[widget]
                    else:
                        value = widget.get()

                # Save to config (must convert to string)
                self.config.set(section, key, str(value))

        self.config.set("Audio", "selected_input", self.selected_input_device_var.get())
        self.config.set(
            "Audio", "selected_output", self.selected_output_device_var.get()
        )
        if hasattr(self, "camera_combobox"):
            self.config.set(
                "VisionService", "camera_index", self.camera_combobox.get() or "None"
            )
        if hasattr(self, "smol_vlm_entry"):
            self.config.set(
                "VisionService", "smol_vlm_model_id", self.smol_vlm_entry.get()
            )

        if not self.config.has_section("MusicDownloader"):
            self.config.add_section("MusicDownloader")

        self.config.set(
            "MusicDownloader", "enabled", str(music_downloader_enabled_state).lower()
        )

        duration_seconds_to_send = None
        try:
            duration_minutes = int(self.max_duration_var.get())
            duration_seconds = duration_minutes * 60
            self.config.set(
                "MusicDownloader",
                "max_download_duration_seconds",
                str(duration_seconds),
            )
            duration_seconds_to_send = duration_seconds
        except ValueError:
            pass

        try:
            self.config.set(
                "MusicDownloader", "max_queue_length", self.max_queue_var.get()
            )
        except Exception:
            pass

        try:
            with open(INI_FILE_PATH, "w", encoding="utf-8") as configfile:
                self.config.write(configfile)
            print("Settings successfully saved to mcp_settings.ini!")
        except Exception as e:
            messagebox.showerror("Save Error", f"Could not save settings to file:\n{e}")
            return

        threading.Thread(
            target=self._send_runtime_update,
            args=("music_downloader_enabled", music_downloader_enabled_state),
            daemon=True,
        ).start()
        if duration_seconds_to_send is not None:
            threading.Thread(
                target=self._send_runtime_update,
                args=("max_download_duration_seconds", duration_seconds_to_send),
                daemon=True,
            ).start()

    def toggle_sensitive_field(self, entry_widget, button_widget):
        if button_widget.cget("text") == "Show":
            entry_widget.config(show="")
            entry_widget.delete(0, tk.END)
            entry_widget.insert(0, self.sensitive_values.get(entry_widget, ""))
            button_widget.config(text="Hide")
        else:
            self.sensitive_values[entry_widget] = entry_widget.get()
            entry_widget.config(show="*")
            button_widget.config(text="Show")

    def populate_camera_list(self):
        available_cameras = []
        for i in range(10):
            cap = cv2.VideoCapture(i, cv2.CAP_DSHOW)
            if cap is not None and cap.isOpened():
                available_cameras.append(str(i))
                cap.release()
        self.camera_combobox["values"] = available_cameras

    def start_camera_preview(self):
        if self.vision_thread and self.vision_thread.is_alive():
            return
        cam_index_str = self.camera_combobox.get()
        if not cam_index_str:
            return
        self.stop_vision_thread = False
        self.vision_thread = threading.Thread(
            target=self._video_capture_loop, args=(int(cam_index_str),), daemon=True
        )
        self.vision_thread.start()

    def stop_camera_preview(self):
        self.stop_vision_thread = True
        self.video_label.config(image="", text="Preview stopped")
        self.video_label.image = None

    def _video_capture_loop(self, camera_index):
        cap = cv2.VideoCapture(camera_index, cv2.CAP_DSHOW)
        if not cap.isOpened():
            self.video_frame_queue.put(f"Failed to open camera {camera_index}")
            return
        while not self.stop_vision_thread:
            ret, frame = cap.read()
            if not ret:
                continue
            try:
                self.video_frame_queue.put_nowait(
                    Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
                )
            except queue.Full:
                pass
        cap.release()

    def process_video_queue(self):
        try:
            item = self.video_frame_queue.get_nowait()
            if isinstance(item, str):
                self.video_label.config(image="", text=item, fg="red")
                self.video_label.image = None
            else:
                label_w, label_h = (
                    self.video_label.winfo_width(),
                    self.video_label.winfo_height(),
                )
                if label_w > 1 and label_h > 1:
                    item.thumbnail((label_w, label_h), Image.Resampling.LANCZOS)
                    photo_image = ImageTk.PhotoImage(image=item)
                    self.video_label.config(image=photo_image, text="")
                    self.video_label.image = photo_image
        except queue.Empty:
            pass
        self.after(30, self.process_video_queue)

    def populate_device_lists(self):
        try:
            devices = sd.query_devices()
            self.input_listbox.delete(0, tk.END)
            self.output_listbox.delete(0, tk.END)
            for i, d in enumerate(devices):
                if d["max_input_channels"] > 0:
                    self.input_listbox.insert(tk.END, f"[{i}] {d['name']}")
                if d["max_output_channels"] > 0:
                    self.output_listbox.insert(tk.END, f"[{i}] {d['name']}")
        except Exception as e:
            print(f"Error querying devices: {e}")

    def setup_input_widgets(self, parent_frame):
        device_frame = ttk.Frame(parent_frame)
        device_frame.pack(pady=5, fill="x")
        ttk.Label(device_frame, text="Selected Input Device:").pack(side="left")
        self.selected_input_device_var = tk.StringVar(value="None")
        ttk.Entry(
            device_frame, textvariable=self.selected_input_device_var, state="readonly"
        ).pack(side="left", fill="x", expand=True, padx=5)
        list_frame = ttk.Frame(parent_frame)
        list_frame.pack(pady=5, fill="both", expand=True)
        ttk.Label(list_frame, text="Mic device list (Double-click to select):").pack(
            anchor="w"
        )
        self.input_listbox = tk.Listbox(list_frame, exportselection=False)
        self.input_listbox.pack(side="left", fill="both", expand=True)
        self.input_listbox.bind("<Double-Button-1>", self.on_input_device_select)
        ttk.Label(parent_frame, text="Input VU Meter:").pack(anchor="w", pady=(5, 0))
        self.input_vu_meter_canvas = tk.Canvas(
            parent_frame, height=30, bg="lightgrey", relief="sunken"
        )
        self.input_vu_meter_canvas.pack(pady=5, fill="x")

    def setup_output_widgets(self, parent_frame):
        device_frame = ttk.Frame(parent_frame)
        device_frame.pack(pady=5, fill="x")
        ttk.Label(device_frame, text="Selected Output Device:").pack(side="left")
        self.selected_output_device_var = tk.StringVar(value="None")
        ttk.Entry(
            device_frame, textvariable=self.selected_output_device_var, state="readonly"
        ).pack(side="left", fill="x", expand=True, padx=5)
        list_frame = ttk.Frame(parent_frame)
        list_frame.pack(pady=5, fill="both", expand=True)
        ttk.Label(list_frame, text="Output device list (Double-click to select):").pack(
            anchor="w"
        )
        self.output_listbox = tk.Listbox(list_frame, exportselection=False)
        self.output_listbox.pack(side="left", fill="both", expand=True)
        self.output_listbox.bind("<Double-Button-1>", self.on_output_device_select)
        self.test_output_button = ttk.Button(
            list_frame, text="Test", command=self.toggle_output_test, width=10
        )
        self.test_output_button.pack(side="left", padx=5, anchor="n")
        ttk.Label(parent_frame, text="Output Test VU Meter:").pack(
            anchor="w", pady=(5, 0)
        )
        self.output_vu_meter_canvas = tk.Canvas(
            parent_frame, height=30, bg="lightgrey", relief="sunken"
        )
        self.output_vu_meter_canvas.pack(pady=5, fill="x")

    def on_input_device_select(self, event):
        sel = self.input_listbox.curselection()
        if not sel:
            return
        self.selected_input_device_var.set(self.input_listbox.get(sel[0]))
        self.start_input_stream(int(self.input_listbox.get(sel[0]).split("]")[0][1:]))

    def on_output_device_select(self, event):
        sel = self.output_listbox.curselection()
        if not sel:
            return
        self.selected_output_device_var.set(self.output_listbox.get(sel[0]))

    def toggle_output_test(self):
        if self.is_testing_output:
            self.stop_output_test()
        else:
            sel_text = self.selected_output_device_var.get()
            if sel_text == "None" or "[" not in sel_text:
                return
            self.start_output_test(int(sel_text.split("]")[0][1:]))

    def start_input_stream(self, device_id):
        if self.input_stream:
            self.input_stream.close()
        try:
            samplerate = sd.query_devices(device_id, "input")["default_samplerate"]
            self.input_stream = sd.InputStream(
                device=device_id,
                channels=1,
                samplerate=samplerate,
                callback=self.input_audio_callback,
            )
            self.input_stream.start()
        except Exception as e:
            print(f"Error starting input stream: {e}")

    def input_audio_callback(self, indata, frames, time, status):
        rms = np.sqrt(np.mean(indata**2))
        current_db = 20 * math.log10(rms) if rms > 0 else MIN_DB
        self.input_audio_queue.put(current_db)

    def start_output_test(self, device_id):
        self.is_testing_output = True
        self.test_output_button.config(text="Stop")
        try:
            samplerate = sd.query_devices(device_id, "output")["default_samplerate"]
            self.output_stream = sd.OutputStream(
                device=device_id,
                channels=1,
                samplerate=samplerate,
                callback=self.output_audio_callback,
            )
            self.output_stream.start()
        except Exception as e:
            self.stop_output_test()

    def stop_output_test(self):
        if self.output_stream:
            self.output_stream.close()
        self.output_stream = None
        self.is_testing_output = False
        self.test_output_button.config(text="Test")
        self.output_smoothed_db = MIN_DB
        self.output_peak_db = MIN_DB

    def output_audio_callback(self, outdata, frames, time, status):
        t = (self.output_start_idx + np.arange(frames)) / self.output_stream.samplerate
        outdata[:] = 0.5 * np.sin(2 * np.pi * TEST_TONE_FREQUENCY * t).reshape(-1, 1)
        self.output_start_idx += frames
        rms = np.sqrt(np.mean(outdata[:] ** 2))
        current_db = 20 * math.log10(rms) if rms > 0 else MIN_DB
        self.output_audio_queue.put(current_db)

    def process_audio_queues(self):
        try:
            while not self.input_audio_queue.empty():
                current_db = self.input_audio_queue.get_nowait()
                self.input_smoothed_db = (SMOOTHING_FACTOR * self.input_smoothed_db) + (
                    (1 - SMOOTHING_FACTOR) * current_db
                )
                if self.input_smoothed_db > self.input_peak_db:
                    self.input_peak_db, self.input_peak_hold_time = (
                        self.input_smoothed_db,
                        time.time(),
                    )
        except queue.Empty:
            pass
        if time.time() - self.input_peak_hold_time > PEAK_HOLD_DURATION:
            self.input_peak_db = max(self.input_smoothed_db, self.input_peak_db - 2)

        try:
            while not self.output_audio_queue.empty():
                current_db = self.output_audio_queue.get_nowait()
                self.output_smoothed_db = (
                    SMOOTHING_FACTOR * self.output_smoothed_db
                ) + ((1 - SMOOTHING_FACTOR) * current_db)
                if self.output_smoothed_db > self.output_peak_db:
                    self.output_peak_db, self.output_peak_hold_time = (
                        self.output_smoothed_db,
                        time.time(),
                    )
        except queue.Empty:
            pass

        if self.is_testing_output:
            if time.time() - self.output_peak_hold_time > PEAK_HOLD_DURATION:
                self.output_peak_db = max(
                    self.output_smoothed_db, self.output_peak_db - 2
                )
        else:
            self.output_smoothed_db = max(MIN_DB, self.output_smoothed_db - 3)
            self.output_peak_db = max(self.output_smoothed_db, self.output_peak_db - 3)

        self.update_vu_meter_canvas(
            self.input_vu_meter_canvas, self.input_smoothed_db, self.input_peak_db
        )
        self.update_vu_meter_canvas(
            self.output_vu_meter_canvas, self.output_smoothed_db, self.output_peak_db
        )
        self.after(50, self.process_audio_queues)

    def update_vu_meter_canvas(self, canvas, smoothed_db, peak_db):
        width, height = canvas.winfo_width(), canvas.winfo_height()
        if width <= 1:
            return
        canvas.delete("all")
        bar_len = int(
            ((max(MIN_DB, min(smoothed_db, MAX_DB)) - MIN_DB) / (MAX_DB - MIN_DB))
            * width
        )
        green_w, yellow_w = int(width * 0.7), int(width * 0.9)
        if bar_len > 0:
            canvas.create_rectangle(
                0, 0, min(bar_len, green_w), height, fill="#4CAF50", width=0
            )
        if bar_len > green_w:
            canvas.create_rectangle(
                green_w, 0, min(bar_len, yellow_w), height, fill="#FFC107", width=0
            )
        if bar_len > yellow_w:
            canvas.create_rectangle(
                yellow_w, 0, bar_len, height, fill="#F44336", width=0
            )
        peak_pos = int(
            ((max(MIN_DB, min(peak_db, MAX_DB)) - MIN_DB) / (MAX_DB - MIN_DB)) * width
        )
        if peak_pos > 1:
            canvas.create_line(peak_pos, 0, peak_pos, height, fill="black", width=2)
        canvas.create_text(
            width - 10, height / 2, text=f"{smoothed_db:.2f} dB", anchor="e"
        )


if __name__ == "__main__":
    app = AudioApp()
    app.mainloop()
