# ==============================================================================
#                      StyleTTS 2 Voice Synthesis Server
# ==============================================================================
# This script runs a standalone Flask web server that acts as the "voice" for
# the AI system. It exposes a '/tts' endpoint that receives text and uses the
# StyleTTS 2 model to generate high-quality speech audio from a cloned voice.
# ==============================================================================

import os
import sys
import io
import random
import configparser
import threading

from flask import Flask, request, jsonify, Response
from flask_cors import CORS
import soundfile as sf
import numpy as np
import torch
import phonemizer
import sounddevice as sd

# --- Core StyleTTS2 Imports ---
import styletts2importable
from txtsplit import txtsplit

# --- Load Configuration from settings.ini ---
config = configparser.ConfigParser()
config_file = "settings.ini"
if not os.path.exists(config_file):
    sys.exit(
        f"FATAL ERROR: Configuration file '{config_file}' not found. This script cannot run without it."
    )
config.read(config_file)

# --- Configuration Loading with Error Handling ---
try:
    DIFFUSION_STEPS = config.getint("TTS", "diffusion_steps")
    EMBEDDING_SCALE = config.getfloat("TTS", "embedding_scale")
    ALPHA = config.getfloat("TTS", "alpha")
    BETA = config.getfloat("TTS", "beta")
    SAMPLE_RATE = config.getint("TTS", "sample_rate")
    SEED = config.getint("TTS", "seed")
    REFERENCE_VOICE = config.get("TTS", "reference_voice")
    SERVER_HOST = config.get("Server", "host")
    SERVER_PORT = config.getint("Server", "port")
    SERVER_DEBUG = config.getboolean("Server", "debug")
except (configparser.NoSectionError, configparser.NoOptionError) as e:
    sys.exit(
        f"FATAL ERROR: A required setting is missing in '{config_file}'. Details: {e}"
    )

# --- Load Autoplay & Audio Device from mcp_settings.ini ---
MCP_SETTINGS_FILE = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "mcp_settings.ini"
)
AUTOPLAY_ENABLED = False
AUTOPLAY_DEVICE_NAME = None

if os.path.exists(MCP_SETTINGS_FILE):
    mcp_config = configparser.ConfigParser()
    mcp_config.read(MCP_SETTINGS_FILE)
    try:
        AUTOPLAY_ENABLED = mcp_config.getboolean("StyleTTS", "autoplay", fallback=False)
    except (configparser.NoSectionError, configparser.NoOptionError):
        AUTOPLAY_ENABLED = False
    try:
        device_str = mcp_config.get("Audio", "selected_output", fallback="None")
        if device_str and device_str.lower() != "none" and "]" in device_str:
            AUTOPLAY_DEVICE_NAME = device_str.split("] ", 1)[1]
    except (configparser.NoSectionError, configparser.NoOptionError):
        pass
    print(f"STYLETTS AUTOPLAY: {'Enabled' if AUTOPLAY_ENABLED else 'Disabled'}")
    if AUTOPLAY_ENABLED and AUTOPLAY_DEVICE_NAME:
        print(f"STYLETTS AUTOPLAY: Output device -> '{AUTOPLAY_DEVICE_NAME}'")


# --- Helper Function for Reproducibility ---
def set_seed(seed):
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)
    np.random.seed(seed)
    random.seed(seed)
    torch.backends.cudnn.deterministic = True
    torch.backends.cudnn.benchmark = False


# --- Autoplay Function ---
def autoplay_audio(filepath):
    try:
        data, sr = sf.read(filepath)
        print(f"STYLETTS AUTOPLAY: Playing '{os.path.basename(filepath)}'...")
        if AUTOPLAY_DEVICE_NAME:
            devices = sd.query_devices()
            match = next(
                (
                    d
                    for d in devices
                    if d["name"] == AUTOPLAY_DEVICE_NAME
                    and d["max_output_channels"] > 0
                ),
                None,
            )
            if match:
                sd.play(data, sr, device=match["index"])
            else:
                print(
                    f"STYLETTS AUTOPLAY: Device '{AUTOPLAY_DEVICE_NAME}' not found, using default."
                )
                sd.play(data, sr)
        else:
            sd.play(data, sr)
        sd.wait()
        print("STYLETTS AUTOPLAY: Playback finished.")
    except Exception as e:
        print(f"STYLETTS AUTOPLAY ERROR: {e}")


# --- Flask App Initialization ---
app = Flask(__name__)
CORS(app)

# --- StyleTTS 2 Phonemizer Initialization ---
print("Initializing StyleTTS 2 phonemizer with stress...")
global_phonemizer = phonemizer.backend.EspeakBackend(
    language="en-us", preserve_punctuation=True, with_stress=True
)
print("Phonemizer initialized.")

# --- Global variable for our pre-computed voice style ---
global_target_style = None


# --- Initialization Function for StyleTTS 2 ---
def initialize_styletts2(reference_voice_path):
    global global_target_style
    print("--- Initializing StyleTTS 2 ---")
    try:
        if not os.path.exists(reference_voice_path):
            raise FileNotFoundError(
                f"Reference voice file not found at '{reference_voice_path}'"
            )

        print(f"Computing StyleTTS 2 voice style from '{reference_voice_path}'...")
        global_target_style = styletts2importable.compute_style(reference_voice_path)
        print("StyleTTS 2 instance initialized successfully.")
    except Exception as e:
        print(f"FATAL ERROR: Failed to initialize StyleTTS 2: {e}")
        sys.exit(1)


# --- The TTS API Endpoint ---
@app.route("/tts", methods=["POST", "PUT"])
def tts_endpoint():
    set_seed(SEED)
    print("\n--- New TTS Request Received ---")

    data = request.get_json()
    if not data:
        return jsonify({"error": "Request must be JSON"}), 400

    text_to_speak = data.get("chatmessage")

    if not text_to_speak:
        return jsonify({"error": "Missing 'chatmessage' field in JSON payload"}), 400

    print(f"Synthesizing: '{text_to_speak[:100]}...'")

    try:
        texts = txtsplit(text_to_speak)
        audios = [
            styletts2importable.inference(
                t,
                global_target_style,
                alpha=ALPHA,
                beta=BETA,
                diffusion_steps=DIFFUSION_STEPS,
                embedding_scale=EMBEDDING_SCALE,
            )
            for t in texts
        ]
        full_audio = np.concatenate(audios)
        print("Synthesis complete.")

        script_dir = os.path.dirname(os.path.abspath(__file__))
        output_filepath = os.path.join(script_dir, "server_output.wav")

        sf.write(output_filepath, full_audio, SAMPLE_RATE)
        print(f"Saved StyleTTS 2 audio to: {output_filepath}")

        if AUTOPLAY_ENABLED:
            threading.Thread(
                target=autoplay_audio, args=(output_filepath,), daemon=True
            ).start()

        buffer = io.BytesIO()
        sf.write(buffer, full_audio, SAMPLE_RATE, format="WAV")
        buffer.seek(0)
        return Response(buffer, mimetype="audio/wav")

    except Exception as e:
        print(f"Error during synthesis: {e}")
        import traceback

        traceback.print_exc()
        return jsonify({"error": "Internal server error during audio generation"}), 500


# --- Main Function to Start the Server ---
if __name__ == "__main__":
    initialize_styletts2(reference_voice_path=REFERENCE_VOICE)

    print(f"\n--- Starting StyleTTS 2 Server on http://{SERVER_HOST}:{SERVER_PORT} ---")
    print(f" -> Endpoint: /tts (expects JSON {{'chatmessage': '...'}})")

    app.run(host=SERVER_HOST, port=SERVER_PORT, debug=SERVER_DEBUG)
