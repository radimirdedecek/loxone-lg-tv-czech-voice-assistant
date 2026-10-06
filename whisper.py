import numpy as np
import time
import asyncio
import threading
import re
import random
import io
import os
import wave
from google.cloud import speech
from faster_whisper import WhisperModel
from unidecode import unidecode
from thefuzz import fuzz
from util import get_config, speak_and_wait, play, tea_timer, beep_start, beep_end, send_udp_payload, initialize_var, create_pvrecorder
from lg_tv import send_lg_cmd
from wiim_amp import send_wiim_cmd
from loxone import async_send_lox_cmd, is_voice_control_allowed, get_temperature

# --- CONFIG ---
WHISPER_MODEL_SIZE = "small"  # Options: 'tiny', 'base', 'small' , "medium" (small is great for Czech)
commands = {
    # LOXONE shading
    "zavři žaluzie v kuchyni": ("lox", ("z.kuchyn", "down")),
    "zavři žaluzie v obýváku": ("lox", ("z.obyvak", "down")),
    "zavři žaluzie na terasu": ("lox", ("z.terasa", "down")),
    "zavři žaluzie": ("lox", ("z.kuchyn z.obyvak z.terasa", "down")),
    "žaluzie v kuchyni nahoru": ("lox", ("z.kuchyn", "up")),
    "žaluzie v obýváku nahoru": ("lox", ("z.obyvak", "up")),
    "žaluzie na terasu nahoru": ("lox", ("z.terasa", "up")),
    "žaluzie nahoru": ("lox", ("z.kuchyn z.obyvak z.terasa", "up")),
    "otevři žaluzie v kuchyni": ("lox", ("z.kuchyn", "down shade")),
    "otevři žaluzie v obýváku": ("lox", ("z.obyvak", "down shade")),
    "otevři žaluzie na terasu": ("lox", ("z.terasa", "down shade")),
    "otevři žaluzie": ("lox", ("z.kuchyn z.obyvak z.terasa", "down shade")),
    # LOXONE lights
    "rozsviť světlo": ("lox", ("sv.obyvak", "2")),
    "rozsviť střední světlo": ("lox", ("sv.obyvak", "2")),
    "rozsviť světlo naplno": ("lox", ("sv.obyvak", "on")),
    "rozsviť světlo na maximum": ("lox", ("sv.obyvak", "on")),
    "zhasni světlo": ("lox", ("sv.obyvak", "off")),
    "rozsviť noční světlo": ("lox", ("sv.obyvak", "3")),
    "ztlum světlo": ("lox", ("sv.obyvak", "3")),
    "rozsviť nad stolem": ("lox", ("sv.obyvak", "AI2/on")),
    "zhasni nad stolem": ("lox", ("sv.obyvak", "AI2/off")),
    "rozsviť v kuchyni": ("lox", ("sv.obyvak", "AI5/on")),
    "zhasni v kuchyni": ("lox", ("sv.obyvak", "AI1/off AI5/off AI7/off AI8/off")),
    "rozsviť v obýváku": ("lox", ("sv.obyvak", "AI3/on")),
    "zhasni v obýváku": ("lox", ("sv.obyvak", "AI3/off")),
    "zhasni lampičku": ("lox", ("zasuvka.obyvak", "off on")),
    # LOXONE gate
    "zavři bránu": ("lox", ("brana", "pulse")),
    "otevři bránu": ("lox", ("brana", "pulse")),
    # LOXONE temperature
    "jak je venku": ("lox", ("venku.u.studny.teplota", "temperature")),
    "jak je na půdě": ("lox", ("puda.rozvadec.teplota", "temperature")),
    "jak je v ložnici": ("lox", ("loznice.tepl.", "temperature")),
    # LG TV Commands
    "zapni televizi": ("lg", "on"),
    "vypni televizi": ("lg", "off"),
    "zapni zvuk": ("lg", "mute off"),
    "vypni zvuk": ("lg", "mute on"),
    "hlasitěji": ("lg", "+"),
    "zesil televizi.": ("lg", "+"),
    "potišeji": ("lg", "-"),
    "ztlum televizi.": ("lg", "-"),
    "přepni na jedničku": ("lg", "1"),
    "přepni na trojku": ("lg", "3"),
    "přepni nahoru": ("lg", "up"),
    "přepni dolů": ("lg", "down"),
    # WIIM AMP PLAYER Commands
    "zapni hudbu": ("wiim", "1"),
    "zapni přehrávač": ("wiim", 1),
    "vypni hudbu": ("wiim", "stop"),
    "vypni přehrávač": ("wiim", "stop"),
    # OTHER Commands
    "prečti příkazy": ("cmd", "prikazy"),
    "prečti seznam": ("cmd", "prikazy"),
    "nastav pět minut": ("cmd", "5minut"),
    "nastav tři minuty": ("cmd", "3minuty"),
    "ale nic": ("cmd", "test"),
    "vypni mikrofon": ("cmd", "mikrofon"),
    "kdo je tady nejkrásnější": ("cmd", "beautiful"),
}
# Default public fallback messages for GitHub
FUNNY_MESSAGES = [
    "nejkrásnější široko daleko je sluníčko",
    "nejkrásnější na světě je přece Python code!"
]

# Override with local private messages if custom_config.py exists
try:
    from custom_config import FUNNY_MESSAGES, PRIVATE_COMMANDS
    commands.update(PRIVATE_COMMANDS)
except ImportError:
    pass

print("Loading Whisper Czech Brain... (Please wait, downloading if first time)")
whisper_model = WhisperModel(WHISPER_MODEL_SIZE, device="cpu", compute_type="int8", cpu_threads=8)


def generate_initial_prompt(commands_dict):
    """Automatically extracts all unique words from the commands dictionary keys

    to create a biased context prompt for Faster-Whisper.
    """
    unique_words = set()

    # Loop through every voice command phrase (the keys of your dictionary)
    for phrase in commands_dict.keys():
        # Remove anything that isn't a letter or a space, and turn to lowercase
        cleaned_phrase = re.sub(r"[^\w\s]", "", phrase.lower())
        # Split the phrase into individual words
        words = cleaned_phrase.split()
        # Add them to our unique word set
        unique_words.update(words)

    # Join the words with commas into a single string for Whisper
    return ", ".join(sorted(list(unique_words)))


AUTOMATED_PROMPT = generate_initial_prompt(commands)


def run_command(command_tuple):
    cfg = get_config()
    server_port = int(cfg.get("SERVER_UDP_PORT"))
    if not command_tuple or not isinstance(command_tuple, tuple):
        print(f"❌ ERROR: command is not a valid tuple")
        return None
    system_type, cmd_data = command_tuple
    if system_type == "lg":
        print(f"CALLING LG TV API: {cmd_data}")
        return send_lg_cmd(cmd_data)
    elif system_type == "lox":
        if not cmd_data or not isinstance(cmd_data, tuple):
            print(f"❌ ERROR: loxone cmd_data is not a valid tuple")
            return None
        targets, actions = cmd_data
        print(f"CALLING LOXONE API: {targets}/{actions}")
        if actions == "temperature":
            get_temperature(targets)
        else:
            threading.Thread(target=lambda: asyncio.run(async_send_lox_cmd(targets, actions)), daemon=True).start()
        return "OK"
    if system_type == "wiim":
        print(f"CALLING WIIM AMP PLAYER API: {cmd_data}")
        return send_wiim_cmd(cmd_data)
    elif system_type == "cmd":
        print(f"CALLING OTHER Commands: {cmd_data}")
        if cmd_data == "prikazy":
            for txt in commands:
                play(txt)
                time.sleep(3)
        elif cmd_data[1:6] == "minut":
            min = int(cmd_data[0])
            if min > 0:
                threading.Thread(target=lambda: tea_timer(min, cmd_data[1:]), daemon=True).start()
            else:
                speak_and_wait("error", True)
        elif cmd_data == "mikrofon":
            send_udp_payload("disable_mic", "127.0.0.1", server_port)
            return "mic_disabled"
        elif cmd_data == "beautiful":
            play(random.choice(FUNNY_MESSAGES))
        elif cmd_data == "test":
            time.sleep(1)
            pass
        else:
            speak_and_wait("error", True)
        return "OK"
    print(f"❌ ERROR: command system '{system_type}' not recognized")
    return None


def process_smart_home_intent(raw_text):
    text = unidecode(raw_text.lower())
    collapsed_spoken = text.replace(" ", "")
    print(f"Processing Raw Text ...")
    print(f"          raw_text: {raw_text}")
    print(f"collapsed raw_text: {collapsed_spoken}")
    if len(collapsed_spoken) < 5:
        return ["❌ Speech too short", None]
    best_match = None
    highest_score = 0
    for target_phrase, command_tuple in commands.items():
        # Collapse the target phrase too
        clean_target = unidecode(target_phrase.lower())
        collapsed_target = clean_target.replace(" ", "")

        # 1. Flexible Length Guard (Character count instead of word count)
        # Allow +/- 20% difference in total character length
        len_diff = abs(len(collapsed_spoken) - len(collapsed_target))
        if len_diff > 5:  # If the character count is way off, skip
            continue

        # 2. Compare the collapsed strings
        # This solves the "zeluz je" vs "žaluzie" problem
        score = fuzz.ratio(collapsed_spoken, collapsed_target)

        if score > highest_score:
            highest_score = score
            best_match = (target_phrase, command_tuple, collapsed_target)

    if highest_score > 78:
        phrase, command_tuple, collapsed_target = best_match
        print(f"  collapsed target: {collapsed_target}")
        print(f"MATCH FOUND ({highest_score:3}%): {phrase} -> {command_tuple}")
        return [f"🚀 ACTION: {phrase}", command_tuple]
    return ["❌ Command not Recognised", None]


def record_command(recorder, duration=3):
    """Records audio for a fixed duration after the wake word"""
    print(f"Listening to command for {duration}s...")
    frames = []
    for _ in range(0, int(16000 / 1280 * duration)):
        frames.extend(recorder.read())
    # temp_file = "command.wav"                               write to temp_file replaced
    # with wave.open(temp_file, "wb") as wf:
    #     wf.setnchannels(1)
    #     wf.setsampwidth(2)  # 16-bit
    #     wf.setframerate(16000)
    #     # wf.writeframes(np.array(frames, dtype=np.int16).tobytes())
    #     wf.writeframes(struct.pack("<" + str(len(frames)) + "h", *frames))
    # return temp_file
    audio_array = np.array(frames, dtype=np.int16)
    return audio_array

# new online voice cmd recognition
# Converts int16 numpy array to in-memory WAV bytes and sends to GCP Speech-to-Text.
# Returns transcribed string on success, or None on failure/offline.

os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = "serviceAccountKey.json"
# print(GOOGLE_APPLICATION_CREDENTIALS)
def transcribe_google_cloud(audio_data_int16):  
    try:
        # Guard against empty audio buffers
        if audio_data_int16 is None or len(audio_data_int16) == 0:
            print("⚠️ [Google Cloud STT]: Empty audio buffer received.")
            return None
        # Convert numpy array into in-memory WAV file bytes
        byte_io = io.BytesIO()
        with wave.open(byte_io, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)  # 16-bit PCM
            wf.setframerate(16000)
            wf.writeframes(audio_data_int16.tobytes())
        wav_bytes = byte_io.getvalue()
        client = speech.SpeechClient()
        audio = speech.RecognitionAudio(content=wav_bytes)
           
        config = speech.RecognitionConfig(
            encoding=speech.RecognitionConfig.AudioEncoding.LINEAR16,
            sample_rate_hertz=16000,
            language_code="cs-CZ",
            enable_automatic_punctuation=False,    # Disabled for faster short-clip parsing
        )
        # Call Google API with 3.0s timeout
        response = client.recognize(config=config, audio=audio, timeout=3.0)
        
        for result in response.results:
            if result.alternatives:
                transcript = result.alternatives[0].transcript.strip()
                if transcript:
                    print(f"☁️ [Google Cloud STT]: '{transcript}'")
                    return transcript
        print("☁️ [Google Cloud STT]: Audio processed, but no words were recognized.")

    except Exception as e:
        print(f"⚠️ Google Cloud STT unavailable or failed: {e}")
        # Print detailed traceback for quick debugging:
        import traceback
        traceback.print_exc()
    return None


# Verifies candidate wake-word audio using local Faster-Whisper.
def verify_alexa_local(audio_buffer_int16) -> bool:
    cfg = get_config()
    FUZZY_SCORE = int(cfg.get("FUZZY_SCORE"))
    try:
        audio_data_float32 = audio_buffer_int16.astype(np.float32) / 32768.0
        # print(f"🔍 [Local Verification Input]: {audio_data_float32}")
        segments, _ = whisper_model.transcribe(
                    audio_data_float32,
                    language="cs",
                    beam_size=1,
                    best_of=1,
                    temperature=0,
                    repetition_penalty=1.2, # Stop Whisper from repeating words infinitely
                    vad_filter=False,       # CRITICAL: Keep False for short 1.5s wake-word snippets!
                    initial_prompt="Alexa, Aleksa, Aleks"  # Biases Faster-Whisper toward phonetic wake words
                )
        transcript = "".join([s.text for s in segments]).strip()
        if not transcript:
            print("🔍 [Local Stage Verification]: Empty transcript / Silence (rejected)")
            return False
        clean_text = unidecode(transcript.lower()).strip()
        words = clean_text.split()
        if len(words) > 5:
            print(f"🔍 [Local Stage Verification]: Hallucination detected ({len(words)} words) -> Rejected")
            return False
        # valid_roots = ["alex", "aleks", "alecs", "alek", "alec", "olex", "oleks", "lexa", "leksa", "lexi"]
        valid_roots = ["alexa", "aleksa", "aleks", "alecs", "alex", "alec"]
        root_matched = any(w in valid_roots for w in words) or any(any(root in w for root in valid_roots) for w in words)
        fuzzy_score = max(fuzz.ratio("alexa", clean_text), fuzz.ratio("aleksa", clean_text))
        is_confirmed = root_matched or (fuzzy_score >= FUZZY_SCORE)
        print(f"🔍 [Local Stage Verification]: Spoken: '{transcript}' | Clean: '{clean_text}' | Roots Matched: {root_matched} | Fuzzy: {fuzzy_score}% -> Confirmed: {is_confirmed}")
        return is_confirmed
    except Exception as err:
        print(f"⚠️ Local Verification error: {err}")
        return False

def whisper(use_cloud: bool | None = None):
    if not is_voice_control_allowed():
        return
    speak_and_wait("co_chces", True)
    recorder = create_pvrecorder(frame_length=1280) # openWakeWord uses 1280 (80ms)
    try:
        beep_start()
        print("Whisper Ready! Now recording...")
        recorder.start()

        # audio_file = record_command(recorder, duration=3)
        audio_data_int16 = record_command(recorder, duration=3.7)               # new ✅ Passed directly as a RAM object
        recorder.stop()  # Stop recording so CPU can focus on transcribing
        beep_end()
        print("Transcribing...")
        # 🌐 FORK STEP 1: Try Online Google Cloud STT First
        full_text = ""
        if use_cloud: full_text = transcribe_google_cloud(audio_data_int16)
        if not full_text:
            print("🏠 [Local Whisper]: Transcribing locally...")
            audio_data_float32 = audio_data_int16.astype(np.float32) / 32768.0
            segments, info = whisper_model.transcribe(
                # audio_file,
                audio_data_float32,    # new ✅ Passed directly as a RAM object!
                language="cs",
                beam_size=1,           # 1 - fast, 5 - Better accuracy for "Zavři"
                best_of=1,             # NEW PARAM: Don't waste CPU evaluating multiple variations
                temperature=0,         # NEW PARAM: Force direct deterministic text generation
                # vad_parameters=dict(min_silence_duration_ms=300),  # NEW PARAM: Cut trailing silence fast
                vad_filter=True,       # Removes silence before processing
                word_timestamps=True,  # Faster if you don't need timing
                initial_prompt=AUTOMATED_PROMPT
                # initial_prompt="zavři, otevři, žaluzie, dolů, nahoru, rozsviť, zhasni, světlo, ztlum, zapni, vypni, naplno, maximum, střední, noční, obýváku, kuchyni, terasu, nad, stolem, lampičku, televizi, zvuk, bránu, hlasitěji, potišeji, prečti, seznam, nastav, tři, pět, minut, ale, nic",
            )
            # beep_end()
            # segments, _ = whisper.transcribe(audio_file, language="cs")
            full_text = "".join([s.text for s in segments])
        print(f"🎙️ Final Recognized Text: '{full_text}'")
        # 3. Process
        # print("Processing...")
        msg_text, cmd_tuple = process_smart_home_intent(full_text)
        # beep_end()
        if cmd_tuple is None:
            print("❌ Nerozumím")
            speak_and_wait("nerozumim", False)
        else:
            # print(f"🟢 Matched: {cmd_tuple} -> {cmd_tuple}")
            speak_and_wait("jasne", False)
            status = run_command(cmd_tuple)
            # time.sleep(2) 
            if status is None:
                speak_and_wait("error", True)
            elif status == "OK":
                speak_and_wait("hotovo", True)
    except Exception as e:
        print(f"❌ Critical failure during command processing: {e}")
        speak_and_wait("error", True)
    finally:
        # This code ALWAYS runs, even if the transcription crashes completely!
        recorder.delete()


if __name__ == "__main__":
    # --- TEST ---
    initialize_var()
    # [target_phrase, cmd] = process_smart_home_intent("avri branu")
    # [target_phrase, cmd] = process_smart_home_intent("Zauři šeluzie")
    # run_command(("cmd", "5minut"))
    # run_command(command_tuple)
    # "otevři žaluzie v kuchyni": ("lox", ("z.kuchyn", "down shade")),
    run_command(("lox", ("z.kuchyn", "down shade")))
   

