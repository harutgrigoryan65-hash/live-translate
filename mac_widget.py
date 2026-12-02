import asyncio
import json
import os
import platform
import queue
import re
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog
from tkinter import font as tkfont
from tkinter import messagebox
from tkinter import simpledialog
from tkinter import ttk

import os
import sys
import locale

os.environ["PYTHONIOENCODING"] = "utf-8"
os.environ["PYTHONUTF8"] = "1"
os.environ["LC_ALL"] = "en_US.UTF-8"
os.environ["LANG"] = "en_US.UTF-8"

try:
    locale.setlocale(locale.LC_ALL, "en_US.UTF-8")
except Exception:
    try:
        locale.setlocale(locale.LC_ALL, "")
    except Exception:
        pass

if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
def custom_report_callback_exception(self, exc, val, tb):
    import traceback
    err_msg = "".join(traceback.format_exception(exc, val, tb))
    log_path = os.path.join(os.path.dirname(__file__), "error_log.txt")
    try:
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(f"\n--- Exception at {time.strftime('%Y-%m-%d %H:%M:%S')} ---\n")
            f.write(err_msg)
    except Exception:
        pass
    try:
        messagebox.showerror("Error", str(val))
    except Exception:
        pass

tk.Tk.report_callback_exception = custom_report_callback_exception


from answerer import generate_answer, generate_standup_summary, looks_like_question, translate_texts
from knowledge_base import (
    DEFAULT_EMBEDDING_MODEL,
    add_text_file,
    clear_knowledge,
    create_profile,
    current_profile,
    find_prepared_answer,
    knowledge_stats,
    list_profiles,
    load_knowledge,
    prepared_fallback,
    prepared_is_confident,
    save_answer_translations,
    untranslated_answers,
    rebuild_embeddings,
    retrieve_context,
    set_profile,
)
from translator import (
    capture_and_translate,
    format_duration,
    get_audio_duration_seconds,
    list_audio_apps,
    list_audio_windows,
    list_input_devices,
    list_system_audio_devices,
    transcribe_audio_file,
)


BG = "#111111"
SURFACE = "#1b1b1b"
SURFACE_ALT = "#242424"
TEXT = "#f5f2ea"
MUTED = "#aaa59a"
LINE = "#34312b"
EN = "#6bb7ff"
RU = "#7bd88f"
WARN = "#ffca66"
ERROR = "#ff6b6b"
MIN_WIDTH = 1120
MIN_HEIGHT = 620
TURN_FINALIZE_MS = 1400
SETTINGS_PATH = os.path.join(os.path.dirname(__file__), "settings.json")
IS_MACOS = platform.system() == "Darwin"
IS_WINDOWS = platform.system() == "Windows"
LANGUAGES = {
    "en": {"short": "EN", "name": "English", "speech": "English speech", "translation": "English translation"},
    "ru": {"short": "RU", "name": "Русский", "speech": "Русская речь", "translation": "Русский перевод"},
    "hy": {"short": "HY", "name": "Հայերեն", "speech": "Հայերեն speech", "translation": "Հայերեն перевод"},
    "es": {"short": "ES", "name": "Español", "speech": "Spanish speech", "translation": "Spanish translation"},
    "de": {"short": "DE", "name": "Deutsch", "speech": "German speech", "translation": "German translation"},
    "fr": {"short": "FR", "name": "Français", "speech": "French speech", "translation": "French translation"},
    "it": {"short": "IT", "name": "Italiano", "speech": "Italian speech", "translation": "Italian translation"},
    "pt": {"short": "PT", "name": "Português", "speech": "Portuguese speech", "translation": "Portuguese translation"},
    "tr": {"short": "TR", "name": "Türkçe", "speech": "Turkish speech", "translation": "Turkish translation"},
}
DEFAULT_SETTINGS = {
    "api_key": "",
    "model": "gemini-3.5-live-translate-preview",
    "target_language_code": "ru",
    "echo_target_language": False,
    "answer_enabled": False,
    "answer_model": "gemini-2.5-flash",
    "answer_language": "ru",
    "answer_prompt": (
        "Answer naturally and confidently. Keep it concise. "
        "For interview questions, use first person and give a practical example when possible."
    ),
    "rag_enabled": True,
    "embedding_model": DEFAULT_EMBEDDING_MODEL,
    "rag_min_similarity": 0.42,
    "rag_top_k": 5,
    "transcript_mode": "interview",
    "keywords": "Hars, Retail UW, Botanica",
    "keyword_alert_enabled": True,
    # prepared = say the matching prepared answer word for word; generate = the AI writes an answer
    "answer_mode": "generate",
    "knowledge_profile": "default",
    "prepared_min_similarity": 0.80,
    # первый готовый ответ должен быть ближе второго хотя бы на столько, иначе вопрос не опознан
    "prepared_min_gap": 0.004,
    # под ответом показывать русский перевод
    "answer_ru": True,
    # масштаб текста в чате
    "font_scale": 1.0,
    # окно поверх остальных: по умолчанию выключено, чтобы не закрывать Teams и браузер
    "always_on_top": False,
    "last_audio_dir": "",
}

STANDUP_PROMPT_TEMPLATE = (
    "You are my personal AI assistant during a Daily Standup meeting.\n"
    "My current status for today:\n"
    "- Yesterday: [What I completed yesterday...]\n"
    "- Today: [What I plan to work on today...]\n"
    "- Blockers: [None / List any blockers...]\n\n"
    "When a question or update is requested during the meeting, answer naturally, confidently, and concisely "
    "from my perspective (first person 'I') using the status provided above. Keep answers to 1-3 short sentences."
)


def load_local_env():
    env_path = os.path.join(os.path.dirname(__file__), ".env")
    if not os.path.exists(env_path):
        return
    with open(env_path, "r", encoding="utf-8") as env_file:
        for line in env_file:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value


def load_settings():
    settings = DEFAULT_SETTINGS.copy()
    if os.path.exists(SETTINGS_PATH):
        try:
            with open(SETTINGS_PATH, "r", encoding="utf-8") as settings_file:
                saved = json.load(settings_file)
            if isinstance(saved, dict):
                settings.update({key: saved.get(key, value) for key, value in settings.items()})
        except (OSError, json.JSONDecodeError):
            pass
    if not settings["api_key"]:
        settings["api_key"] = os.getenv("GOOGLE_API_KEY", "")
    return settings


def save_settings(settings):
    with open(SETTINGS_PATH, "w", encoding="utf-8") as settings_file:
        json.dump(settings, settings_file, indent=2, ensure_ascii=False)


def merge_text(old, new):
    old = old.strip()
    new = new.strip()
    if not old:
        return new
    if not new or new in old:
        return old
    if old in new:
        return new
    return f"{old} {new}"


SENTENCE_RE = re.compile(r"[^.?!…]+(?:[.?!…]+[\"')\]]*|$)")


def sentence_spans(text):
    """Фразы реплики с позициями в тексте: (начало, конец, фраза)."""
    spans = []
    for match in SENTENCE_RE.finditer(text or ""):
        part = match.group()
        stripped = part.strip()
        if stripped:
            start = match.start() + len(part) - len(part.lstrip())
            spans.append((start, start + len(stripped), stripped))
    return spans


def split_sentences(text):
    return [sentence for _, _, sentence in sentence_spans(text)]


def word_count(text):
    return len(re.findall(r"\w+", text or ""))


def map_sentence_index(index, count_from, count_to):
    """Фраза перевода -> фраза оригинала с тем же местом в реплике."""
    if count_to <= 0:
        return 0
    if count_from <= 1:
        return count_to - 1 if count_to else 0
    return min(count_to - 1, round(index * (count_to - 1) / (count_from - 1)))


def language_info(code):
    code = (code or "").lower()
    return LANGUAGES.get(
        code,
        {
            "short": code.upper() or "??",
            "name": code or "Unknown",
            "speech": f"{code.upper()} speech" if code else "Speech",
            "translation": f"{code.upper()} translation" if code else "Translation",
        },
    )


class FlatButton(tk.Frame):
    def __init__(
        self,
        parent,
        text,
        command,
        bg=SURFACE_ALT,
        fg=TEXT,
        active_bg=LINE,
        disabled_bg="#2c2c2c",
        disabled_fg="#77736b",
        font=("SF Pro Text", 12, "bold"),
        padx=14,
        pady=8,
    ):
        super().__init__(parent, bg=bg, highlightthickness=1, highlightbackground=LINE)
        self.command = command
        self.normal_bg = bg
        self.normal_fg = fg
        self.active_bg = active_bg
        self.disabled_bg = disabled_bg
        self.disabled_fg = disabled_fg
        self.state = "normal"
        self.label = tk.Label(
            self,
            text=text,
            bg=bg,
            fg=fg,
            font=font,
            padx=padx,
            pady=pady,
        )
        self.label.pack(fill="both", expand=True)
        for widget in (self, self.label):
            widget.bind("<Button-1>", self._click)
            widget.bind("<Enter>", self._enter)
            widget.bind("<Leave>", self._leave)

    def _click(self, _event):
        if self.state != "disabled" and self.command:
            self.command()

    def _enter(self, _event):
        if self.state != "disabled":
            self._set_colors(self.active_bg, self.normal_fg)

    def _leave(self, _event):
        if self.state != "disabled":
            self._set_colors(self.normal_bg, self.normal_fg)

    def _set_colors(self, bg, fg):
        super().configure(bg=bg)
        self.label.configure(bg=bg, fg=fg)

    def configure(self, cnf=None, **kwargs):
        if cnf:
            kwargs.update(cnf)
        if "state" in kwargs:
            self.state = kwargs.pop("state")
            if self.state == "disabled":
                self._set_colors(self.disabled_bg, self.disabled_fg)
            else:
                self._set_colors(self.normal_bg, self.normal_fg)
        if "text" in kwargs:
            self.label.configure(text=kwargs.pop("text"))
        if kwargs:
            super().configure(**kwargs)

    config = configure

    def restyle(self, bg, fg, active_bg):
        self.normal_bg, self.normal_fg, self.active_bg = bg, fg, active_bg
        if self.state != "disabled":
            self._set_colors(bg, fg)


def _paste_clipboard(widget):
    """Insert the clipboard at the cursor, replacing the selection. Works for Text and Entry."""
    try:
        text = widget.clipboard_get()
    except tk.TclError:
        return "break"
    try:
        widget.delete("sel.first", "sel.last")
    except tk.TclError:
        pass
    widget.insert("insert", text)
    if isinstance(widget, tk.Text):
        widget.see("insert")
    return "break"


def _select_all(widget):
    if isinstance(widget, tk.Text):
        widget.tag_add("sel", "1.0", "end-1c")
        widget.mark_set("insert", "end-1c")
    else:
        widget.select_range(0, "end")
        widget.icursor("end")
    return "break"


def _virtual(name):
    def action(widget):
        widget.event_generate(name)
        return "break"
    return action


# Tk on macOS matches Cmd shortcuts by the typed letter, so with the Russian layout
# Cmd+V arrives as Cmd+"м" and nothing is pasted. Bind the same physical keys by their Cyrillic letters.
CYRILLIC_EDIT_KEYS = {
    "Cyrillic_em": _paste_clipboard,      # V
    "Cyrillic_es": _virtual("<<Copy>>"),  # C
    "Cyrillic_che": _virtual("<<Cut>>"),  # X
    "Cyrillic_ef": _select_all,           # A
    "Cyrillic_ya": _virtual("<<Undo>>"),  # Z
}


def install_edit_shortcuts(root):
    for widget_class in ("Text", "Entry"):
        for keysym, action in CYRILLIC_EDIT_KEYS.items():
            for name in (keysym, "Cyrillic_" + keysym.split("_", 1)[1].upper()):
                try:
                    root.bind_class(widget_class, f"<Command-{name}>", lambda event, act=action: act(event.widget))
                except tk.TclError:
                    pass


def setup_text_copy_menu(text_widget, editable=False):
    menu = tk.Menu(text_widget, tearoff=0)
    if editable:
        menu.add_command(label="Вырезать (Cut)", command=lambda: text_widget.event_generate("<<Cut>>"))
    menu.add_command(label="Копировать (Copy)", command=lambda: text_widget.event_generate("<<Copy>>"))
    if editable:
        menu.add_command(label="Вставить (Paste)", command=lambda: _paste_clipboard(text_widget))
    menu.add_command(label="Выделить всё (Select All)", command=lambda: _select_all(text_widget))

    def show_popup(event):
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    text_widget.bind("<Button-2>", show_popup)
    text_widget.bind("<Button-3>", show_popup)
    text_widget.bind("<Control-Button-1>", show_popup)


# базовые размеры шрифтов чата; масштаб (Cmd+= / Cmd+-) умножает их
ROW_FONT_SIZES = {"time": (10, "normal"), "badge": (10, "bold"), "label": (11, "normal"),
                  "text": (16, "normal"), "answer": (14, "normal")}
ROW_FONTS = {}


def row_font(name):
    if name in ROW_FONTS:
        return ROW_FONTS[name]
    size, weight = ROW_FONT_SIZES[name]
    return ("SF Pro Text", size, weight) if weight != "normal" else ("SF Pro Text", size)


class TranscriptRow:
    def __init__(self, parent, timestamp, source_info, target_info, english="", russian="", app=None):
        self.app = app
        self.frame = tk.Frame(parent, bg=BG)
        self.frame.grid_columnconfigure(0, weight=1, uniform="columns")
        self.frame.grid_columnconfigure(1, weight=1, uniform="columns")

        self.english = english
        self.russian = russian
        self.answer = ""
        self.answer_after_id = None
        self.answer_requested_text = ""
        self.finalize_after_id = None
        self.finalized = False
        self.timestamp = timestamp
        self.created_at = time.monotonic()
        # ответы по фразам: [(фраза, текст)], "" = ответ на всю реплику
        self.answer_parts = []
        self.part_questions = {}
        self.asked = set()
        self.question_check_id = None

        self.en_box = self._make_cell(
            0,
            source_info["short"],
            source_info["speech"],
            EN,
            block_name=source_info["short"],
            get_text_fn=lambda: self.english,
        )
        self.ru_box = self._make_cell(
            1,
            target_info["short"],
            target_info["translation"],
            RU,
            block_name=target_info["short"],
            get_text_fn=lambda: self.russian,
        )
        self.answer_outer, self.answer_box = self._make_answer_cell(
            get_text_fn=lambda: self.answer,
        )
        self.time_label = tk.Label(
            self.frame,
            text=f"{timestamp} - Live",
            bg=BG,
            fg=WARN,
            font=row_font("time"),
            anchor="e",
        )
        self.time_label.grid(row=2, column=0, columnspan=2, sticky="ew", padx=8, pady=(2, 10))
        self.set_english(english)
        self.set_russian(russian)
        self.set_answer("")

    def _make_cell(self, column, short_label, full_label, color, block_name, get_text_fn):
        outer = tk.Frame(self.frame, bg=SURFACE, highlightbackground=LINE, highlightthickness=1)
        outer.grid(row=0, column=column, sticky="nsew", padx=8, pady=(6, 0))
        outer.grid_columnconfigure(0, weight=1)

        top = tk.Frame(outer, bg=SURFACE)
        top.grid(row=0, column=0, sticky="ew", padx=12, pady=(10, 4))

        badge = tk.Label(
            top,
            text=short_label,
            bg=color,
            fg="#101010",
            font=row_font("badge"),
            padx=7,
            pady=2,
        )
        badge.pack(side="left")

        title = tk.Label(
            top,
            text=full_label,
            bg=SURFACE,
            fg=MUTED,
            font=row_font("label"),
            padx=8,
        )
        title.pack(side="left")

        text = tk.Text(
            outer,
            bg=SURFACE,
            fg=TEXT,
            font=row_font("text"),
            wrap="word",
            relief="flat",
            borderwidth=0,
            highlightthickness=0,
            padx=12,
            pady=10,
            width=1,
            height=1,
            insertwidth=0,
            takefocus=0,
            selectbackground=SURFACE,
            inactiveselectbackground=SURFACE,
            selectforeground=TEXT,
        )
        text.tag_configure("picked", background="#24496b")
        text.configure(state="disabled")
        text.grid(row=1, column=0, sticky="nsew")
        text.bind("<Configure>", lambda _event, widget=text: self._fit_text(widget))
        kind = "en" if column == 0 else "ru"
        text.bind("<Double-Button-1>", lambda event, widget=text: self._on_double_click(widget, event, kind))

        self._setup_copy_handler(outer, get_text_fn, block_name)
        return text

    def _fit_text(self, widget):
        """Высота по числу строк на экране: ячейка растёт с текстом и не прокручивается сама."""
        if widget.winfo_width() <= 20:
            return
        try:
            count = widget.count("1.0", "end-1c", "update", "displaylines")
        except tk.TclError:
            return
        if isinstance(count, tuple):
            count = count[0]
        lines = (count or 0) + 1
        if int(widget.cget("height")) != lines:
            widget.configure(height=lines)

    def _set_text(self, widget, text):
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.insert("1.0", text)
        widget.configure(state="disabled")
        self._fit_text(widget)

    def _pick(self, widget, span):
        widget.tag_remove("picked", "1.0", "end")
        widget.tag_add("picked", f"1.0+{span[0]}c", f"1.0+{span[1]}c")

    def _on_double_click(self, widget, event, kind):
        """Двойной клик по фразе: ответ именно на неё, даже посреди длинной речи."""
        text = self.english if kind == "en" else self.russian
        spans = sentence_spans(text)
        if not spans or not self.app:
            return "break"
        offset = len(widget.get("1.0", widget.index(f"@{event.x},{event.y}")))
        index = next((i for i, span in enumerate(spans) if offset <= span[1]), len(spans) - 1)
        self._pick(widget, spans[index])
        sentence = spans[index][2]
        if kind == "ru":
            english_spans = sentence_spans(self.english)
            if english_spans:
                mapped = map_sentence_index(index, len(spans), len(english_spans))
                self._pick(self.en_box, english_spans[mapped])
                sentence = english_spans[mapped][2]
        self.app.answer_piece(self, sentence, forced=True)
        return "break"

    def _make_answer_cell(self, get_text_fn):
        outer = tk.Frame(self.frame, bg="#181818", highlightbackground=LINE, highlightthickness=1)
        outer.grid(row=1, column=0, columnspan=2, sticky="ew", padx=8, pady=(8, 0))
        outer.grid_columnconfigure(0, weight=1)

        top = tk.Frame(outer, bg="#181818")
        top.grid(row=0, column=0, sticky="ew", padx=12, pady=(10, 0))

        badge = tk.Label(
            top,
            text="AI",
            bg=WARN,
            fg="#101010",
            font=row_font("badge"),
            padx=7,
            pady=2,
        )
        badge.pack(side="left")

        title = tk.Label(
            top,
            text="Answer",
            bg="#181818",
            fg=MUTED,
            font=row_font("label"),
            padx=8,
        )
        title.pack(side="left")

        text = tk.Label(
            outer,
            text="",
            bg="#181818",
            fg=TEXT,
            font=row_font("answer"),
            justify="left",
            anchor="nw",
            wraplength=720,
            padx=12,
            pady=10,
        )
        text.grid(row=1, column=0, sticky="ew")

        self._setup_copy_handler(outer, get_text_fn, "AI Answer")
        return outer, text

    def _setup_copy_handler(self, container, get_text_fn, block_name):
        def copy_action(event=None):
            content = get_text_fn().strip()
            if content and content != "...":
                container.clipboard_clear()
                container.clipboard_append(content)

                orig_border = container.cget("highlightbackground")
                orig_thick = container.cget("highlightthickness")
                container.configure(highlightbackground=RU, highlightthickness=2)
                container.after(350, lambda: self._reset_border(container, orig_border, orig_thick))

                if self.app and hasattr(self.app, "set_status"):
                    # коротко: длинный текст в статусе обрезается с обеих сторон
                    self.app.set_status(f"Copied {block_name}", RU)

        def bind_all(w):
            try:
                w.configure(cursor="hand2")
            except Exception:
                pass
            w.bind("<Button-1>", copy_action)
            for child in w.winfo_children():
                bind_all(child)

        bind_all(container)

    def _reset_border(self, container, orig_border, orig_thick):
        try:
            if container.winfo_exists():
                container.configure(highlightbackground=orig_border, highlightthickness=orig_thick)
        except Exception:
            pass

    def set_english(self, text):
        self.english = text
        self._set_text(self.en_box, text or "...")

    def set_russian(self, text):
        self.russian = text
        self._set_text(self.ru_box, text or "...")

    def set_answer_part(self, key, text):
        """Ответ на одну фразу; несколько ответов в карточке идут по порядку, каждый под своим вопросом."""
        for index, (part_key, _) in enumerate(self.answer_parts):
            if part_key == key:
                self.answer_parts[index] = (key, text)
                break
        else:
            self.answer_parts.append((key, text))
        whole = self.english.strip()
        if len(self.answer_parts) == 1 and (not key or key == whole):
            self.set_answer(text)
            return
        self.set_answer("\n\n".join(
            f"❓ {part_key}\n{part_text}" if part_key and part_key != whole else part_text
            for part_key, part_text in self.answer_parts
        ))

    def set_answer(self, text):
        self.answer = text
        if text:
            self.answer_box.configure(text=text)
            if not self.answer_outer.winfo_ismapped():
                self.answer_outer.grid()
        else:
            self.answer_box.configure(text="")
            self.answer_outer.grid_remove()

    def highlight_mention(self):
        self.time_label.configure(text=f"🔔 {self.timestamp} - MENTION DETECTED", fg=WARN)
        try:
            self.en_box.master.configure(highlightbackground=WARN, highlightthickness=2)
            self.ru_box.master.configure(highlightbackground=WARN, highlightthickness=2)
        except Exception:
            pass

    def set_finalized(self, finalized):
        self.finalized = finalized
        state = "Final" if finalized else "Live"
        color = MUTED if finalized else WARN
        self.time_label.configure(text=f"{self.timestamp} - {state}", fg=color)

    def set_wraplength(self, width):
        # ячейки EN/RU сами подгоняют высоту по ширине (<Configure>), здесь только карточка ответа
        self.answer_box.configure(wraplength=max(320, width - 72))


def friendly_error(error):
    """Понятный текст вместо сырого ответа Google, когда кончился бесплатный лимит."""
    text = str(error)
    if "RESOURCE_EXHAUSTED" not in text and "429" not in text:
        return text
    found = re.search(r"'model': '([^']+)'", text)
    model = found.group(1) if found else ""
    per_day = "PerDay" in text or "per day" in text
    wait = ""
    found = re.search(r"retry in (?:(\d+)h)?(?:(\d+)m)?(?:([\d.]+)s)?", text)
    if found and any(found.groups()):
        hours, minutes, seconds = (float(x) if x else 0 for x in found.groups())
        if hours or minutes:
            wait = f" Снова заработает через {int(hours)} ч {int(minutes)} мин." if hours else f" Снова заработает через {int(minutes)} мин."
        else:
            wait = f" Снова заработает через {max(1, int(seconds))} сек."
    if "embedding" in model:
        if per_day:
            return "Закончился дневной лимит Google на поиск готовых ответов (1000 запросов в день)." + wait
        return "Поиск готовых ответов упёрся в лимит Google (запросов в минуту). Подожди минуту." + wait
    message = (f"Закончился бесплатный лимит Google Gemini {'на сегодня' if per_day else 'на минуту'}"
               f"{' для модели ' + model if model else ''}.{wait}")
    if model in ("gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-flash-latest"):
        message += "\nЖивой перевод (Start) и готовые ответы работают: у них свои лимиты."
    return message


def translate_missing_answers(api_key, model, batch_size=15):
    """Русский перевод всех готовых ответов профиля, которых ещё нет в базе."""
    answers = untranslated_answers()
    for start in range(0, len(answers), batch_size):
        batch = answers[start:start + batch_size]
        save_answer_translations(dict(zip(batch, translate_texts(api_key, batch, model=model or "gemini-2.5-flash-lite"))))
    return len(answers)


class GemTranslateApp:
    def __init__(self):
        self.root = tk.Tk()
        install_edit_shortcuts(self.root)
        try:
            self.root.tk.call('encoding', 'system', 'utf-8')
        except Exception:
            pass
        self.root.title("Gem Translate")
        self.root.geometry("1180x680")
        self.root.minsize(MIN_WIDTH, MIN_HEIGHT)
        self.root.configure(bg=BG)
        self.root.protocol("WM_DELETE_WINDOW", self.close)

        self.events = queue.Queue()
        self.rows = []
        self.current_row = None
        self.worker = None
        self.stop_flag = threading.Event()
        self.last_level = 0
        self.started_at = None
        self.session_timestamp = None
        self.devices = []
        self.device_values = {}
        self.windows = []
        self.window_values = {}
        self.apps = []
        self.app_values = {}
        self.system_audio_devices = []
        self.system_audio_values = {}
        self.settings = load_settings()
        self.settings_window = None
        self.knowledge_window = None
        self.prompt_window = None
        self.answer_var = tk.BooleanVar(value=bool(self.settings["answer_enabled"]))
        self.rag_var = tk.BooleanVar(value=bool(self.settings["rag_enabled"]))
        self.answer_mode_var = tk.StringVar(value=self.settings.get("answer_mode", "generate"))
        self.settings["knowledge_profile"] = set_profile(self.settings.get("knowledge_profile", "default"))
        self.profile_var = tk.StringVar(value=self.settings["knowledge_profile"])
        self.pin_var = tk.BooleanVar(value=bool(self.settings.get("always_on_top", False)))
        # следить за концом разговора; пролистал вверх - пауза, долистал до конца - снова следим
        self.follow_bottom = True
        self.scroll_height = 0
        for name, (size, weight) in ROW_FONT_SIZES.items():
            ROW_FONTS[name] = tkfont.Font(root=self.root, family="SF Pro Text", size=size, weight=weight)
        self.apply_zoom(float(self.settings.get("font_scale", 1.0)), save=False)
        self.transcript_scroll_active = False
        self.selected_audio_file = ""
        self.selected_audio_duration = None
        self.is_transcribing_file = False
        self.transcribe_lines = 0

        self._build_ui()
        self._build_menubar()
        self.refresh_devices()
        self.root.after(80, self.poll_events)
        self.root.after(400, self.tick)

    def _build_ui(self):
        self.root.grid_columnconfigure(0, weight=1)
        self.root.grid_rowconfigure(1, weight=1)

        toolbar = tk.Frame(self.root, bg=BG)
        toolbar.grid(row=0, column=0, sticky="ew", padx=18, pady=(16, 12))
        toolbar.grid_columnconfigure(0, weight=1)

        top_line = tk.Frame(toolbar, bg=BG)
        top_line.grid(row=0, column=0, sticky="ew")
        top_line.grid_columnconfigure(1, weight=1)

        title_block = tk.Frame(top_line, bg=BG)
        title_block.grid(row=0, column=0, sticky="w")

        tk.Label(
            title_block,
            text="Gem Translate",
            bg=BG,
            fg=TEXT,
            font=("SF Pro Display", 20, "bold"),
        ).pack(anchor="w")
        self.direction_label = tk.Label(
            title_block,
            text="",
            bg=BG,
            fg=MUTED,
            font=("SF Pro Text", 11),
        )
        self.direction_label.pack(anchor="w")
        self.config_label = tk.Label(
            title_block,
            text="",
            bg=BG,
            fg=MUTED,
            font=("SF Pro Text", 10),
        )
        self.config_label.pack(anchor="w")

        self.status_label = tk.Label(
            top_line,
            text="Ready",
            bg=SURFACE_ALT,
            fg=TEXT,
            font=("SF Pro Text", 12, "bold"),
            padx=12,
            pady=7,
        )
        self.status_label.grid(row=0, column=1, padx=(18, 12), sticky="w")

        run_actions = tk.Frame(top_line, bg=BG)
        run_actions.grid(row=0, column=2, sticky="e")

        self.start_button = FlatButton(
            run_actions,
            text="Start",
            command=self.start,
            bg=RU,
            fg="#101010",
            active_bg="#95e9a5",
            disabled_bg="#36533d",
            disabled_fg="#8bbd95",
            padx=22,
        )
        self.start_button.pack(side="left", padx=(0, 8))

        self.stop_button = FlatButton(
            run_actions,
            text="Stop",
            command=self.stop,
            bg=ERROR,
            fg="#101010",
            active_bg="#ff8a8a",
            disabled_bg="#332224",
            disabled_fg="#8b6468",
            padx=22,
        )
        self.stop_button.pack(side="left")
        self.stop_button.configure(state="disabled")

        self.pin_button = tk.Checkbutton(
            run_actions,
            text="On top",
            variable=self.pin_var,
            command=self.apply_topmost,
            bg=BG,
            fg=TEXT,
            selectcolor=SURFACE,
            activebackground=BG,
            activeforeground=TEXT,
            font=("SF Pro Text", 12),
        )
        self.pin_button.pack(side="left", padx=(12, 0))

        # Second row: every tool visible at the minimum window width (the old single row cut off
        # Summary, Prompt and Settings). Left: transcript and setup. Right: how questions are answered.
        tools = tk.Frame(toolbar, bg=BG)
        tools.grid(row=1, column=0, sticky="ew", pady=(12, 0))

        left_tools = tk.Frame(tools, bg=BG)
        left_tools.pack(side="left")

        def tool_button(parent, text, command, gap=6):
            button = FlatButton(
                parent,
                text=text,
                command=command,
                bg=SURFACE_ALT,
                fg=TEXT,
                active_bg=LINE,
                font=("SF Pro Text", 12),
                padx=12,
                pady=6,
            )
            button.pack(side="left", padx=(0, gap))
            return button

        self.clear_button = tool_button(left_tools, "Clear", self.clear)
        self.file_button = tool_button(left_tools, "Audio file", self.open_file_transcribe)
        self.summary_button = tool_button(left_tools, "Summary", self.open_summary_window, gap=18)
        self.knowledge_button = tool_button(left_tools, "Knowledge", self.open_knowledge)
        self.prompt_button = tool_button(left_tools, "Prompt", self.open_prompt)
        self.settings_button = tool_button(left_tools, "Settings", self.open_settings)

        right_tools = tk.Frame(tools, bg=BG)
        right_tools.pack(side="right")

        self.answer_toggle = tk.Checkbutton(
            right_tools,
            text="Answers",
            variable=self.answer_var,
            command=self.toggle_answer_mode,
            bg=BG,
            fg=TEXT,
            selectcolor=SURFACE,
            activebackground=BG,
            activeforeground=TEXT,
            font=("SF Pro Text", 12),
        )
        self.answer_toggle.pack(side="left", padx=(0, 8))

        self.mode_buttons = {}
        for mode, label in (("prepared", "Prepared"), ("generate", "AI")):
            button = FlatButton(
                right_tools,
                text=label,
                command=lambda value=mode: self.set_answer_mode(value),
                font=("SF Pro Text", 12, "bold"),
                padx=12,
                pady=6,
            )
            button.pack(side="left")
            self.mode_buttons[mode] = button

        tk.Label(
            right_tools,
            text="Base",
            bg=BG,
            fg=MUTED,
            font=("SF Pro Text", 11, "bold"),
        ).pack(side="left", padx=(14, 6))
        self.profile_menu = ttk.Combobox(
            right_tools,
            textvariable=self.profile_var,
            state="readonly",
            values=list_profiles(),
            width=16,
        )
        self.profile_menu.pack(side="left", ipady=3)
        self.profile_menu.bind("<<ComboboxSelected>>", lambda _event: self.switch_profile(self.profile_var.get()))
        self.refresh_mode_buttons()

        controls = tk.Frame(toolbar, bg=SURFACE, highlightbackground=LINE, highlightthickness=1)
        controls.grid(row=2, column=0, sticky="ew", pady=(12, 0))
        controls.grid_columnconfigure(3, weight=1)

        tk.Label(
            controls,
            text="Source",
            bg=SURFACE,
            fg=MUTED,
            font=("SF Pro Text", 11, "bold"),
        ).grid(row=0, column=0, sticky="w", padx=(14, 8), pady=10)

        self.source_var = tk.StringVar(value="Microphone")
        self.source_menu = ttk.Combobox(
            controls,
            textvariable=self.source_var,
            state="readonly",
            values=self.available_sources(),
            width=14,
        )
        self.source_menu.grid(row=0, column=1, padx=(0, 14), pady=10, ipady=4, sticky="w")
        self.source_menu.bind("<<ComboboxSelected>>", self.on_source_changed)

        tk.Label(
            controls,
            text="Input",
            bg=SURFACE,
            fg=MUTED,
            font=("SF Pro Text", 11, "bold"),
        ).grid(row=0, column=2, sticky="w", padx=(0, 8), pady=10)

        self.device_var = tk.StringVar()
        self.device_menu = ttk.Combobox(
            controls,
            textvariable=self.device_var,
            state="readonly",
            width=46,
        )
        self.device_menu.grid(row=0, column=3, padx=(0, 10), pady=10, ipady=4, sticky="ew")

        self.refresh_source_button = FlatButton(
            controls,
            text="Refresh",
            command=self.refresh_current_source,
            bg=SURFACE_ALT,
            fg=TEXT,
            active_bg=LINE,
            font=("SF Pro Text", 12),
            padx=10,
        )
        self.refresh_source_button.grid(row=0, column=4, padx=(0, 14), pady=10, sticky="ew")

        body = tk.Frame(self.root, bg=BG)
        body.grid(row=1, column=0, sticky="nsew", padx=18, pady=(0, 14))
        body.grid_columnconfigure(0, weight=1)
        body.grid_rowconfigure(1, weight=1)

        header = tk.Frame(body, bg=SURFACE_ALT, highlightbackground=LINE, highlightthickness=1)
        header.grid(row=0, column=0, sticky="ew")
        header.grid_columnconfigure(0, weight=1, uniform="columns")
        header.grid_columnconfigure(1, weight=1, uniform="columns")

        self.source_badge_label, self.source_header_label = self._header_label(header, 0, "", "", EN)
        self.target_badge_label, self.target_header_label = self._header_label(header, 1, "", "", RU)

        self.canvas = tk.Canvas(body, bg=BG, highlightthickness=0)
        self.scrollbar = ttk.Scrollbar(body, orient="vertical", command=self._on_scrollbar)
        self.rows_frame = tk.Frame(self.canvas, bg=BG)
        self.canvas_window = self.canvas.create_window((0, 0), window=self.rows_frame, anchor="nw")
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.canvas.grid(row=1, column=0, sticky="nsew", pady=(8, 0))
        self.scrollbar.grid(row=1, column=1, sticky="ns", pady=(8, 0))

        self.rows_frame.bind("<Configure>", self._on_rows_configure)
        self.canvas.bind("<Configure>", self._on_canvas_configure)
        for widget in (self.canvas, self.rows_frame):
            widget.bind("<Enter>", self._enable_transcript_scroll)
            widget.bind("<Leave>", self._disable_transcript_scroll)
        self.canvas.bind("<MouseWheel>", self._on_mousewheel)
        self.rows_frame.bind("<MouseWheel>", self._on_mousewheel)
        self.canvas.bind("<Button-4>", self._on_mousewheel)
        self.canvas.bind("<Button-5>", self._on_mousewheel)
        self.rows_frame.bind("<Button-4>", self._on_mousewheel)
        self.rows_frame.bind("<Button-5>", self._on_mousewheel)
        self.root.bind_all("<MouseWheel>", self._on_global_mousewheel)
        self.root.bind_all("<Button-4>", self._on_global_mousewheel)
        self.root.bind_all("<Button-5>", self._on_global_mousewheel)

        footer = tk.Frame(self.root, bg=BG)
        footer.grid(row=2, column=0, sticky="ew", padx=18, pady=(0, 16))
        footer.grid_columnconfigure(1, weight=1)

        self.level_name_label = tk.Label(
            footer,
            text="Mic",
            bg=BG,
            fg=MUTED,
            font=("SF Pro Text", 11, "bold"),
        )
        self.level_name_label.grid(row=0, column=0, sticky="w", padx=(0, 8))

        self.level = ttk.Progressbar(footer, orient="horizontal", mode="determinate", maximum=100)
        self.level.grid(row=0, column=1, sticky="ew")

        self.rag_toggle = tk.Checkbutton(
            footer,
            text="RAG",
            variable=self.rag_var,
            command=self.toggle_rag_mode,
            bg=BG,
            fg=TEXT,
            selectcolor=SURFACE,
            activebackground=BG,
            activeforeground=TEXT,
            font=("SF Pro Text", 12),
        )
        self.rag_toggle.grid(row=0, column=3, sticky="e", padx=(12, 0))

        self.timer_label = tk.Label(
            footer,
            text="00:00",
            bg=BG,
            fg=MUTED,
            font=("SF Mono", 11),
            padx=12,
        )
        self.timer_label.grid(row=0, column=4, sticky="e")

        self.empty_label = tk.Label(
            self.rows_frame,
            text="Нажми Start и говори по-английски. Здесь появятся пары EN/RU.\nДвойной клик по фразе: ответ на неё.",
            bg=BG,
            fg=MUTED,
            font=("SF Pro Text", 16),
            pady=80,
        )
        self.empty_label.pack(fill="x")
        self.bind_transcript_scroll(self.empty_label)

        self.apply_topmost()
        self.update_language_labels()
        self.update_config_label()

    def _header_label(self, parent, column, title, badge_text, color):
        box = tk.Frame(parent, bg=SURFACE_ALT)
        box.grid(row=0, column=column, sticky="ew", padx=12, pady=10)

        badge = tk.Label(
            box,
            text=badge_text,
            bg=color,
            fg="#101010",
            font=("SF Pro Text", 11, "bold"),
            padx=8,
            pady=2,
        )
        badge.pack(side="left")

        title_label = tk.Label(
            box,
            text=title,
            bg=SURFACE_ALT,
            fg=TEXT,
            font=("SF Pro Text", 13, "bold"),
            padx=8,
        )
        title_label.pack(side="left")
        return badge, title_label

    def refresh_devices(self):
        self.devices = list_input_devices()
        values = ["System default microphone"]
        self.device_values = {values[0]: None}
        for device in self.devices:
            default = " default" if device["is_default"] else ""
            value = f"[{device['index']}] {device['name']}{default}"
            values.append(value)
            self.device_values[value] = device["index"]
        self.device_menu.configure(values=values)
        self.device_var.set(values[0])
        self.level_name_label.configure(text="Mic")

    def available_sources(self):
        sources = ["Microphone", "Audio file"]
        if IS_MACOS:
            sources.extend(["Window audio", "App audio"])
        if IS_WINDOWS:
            sources.append("System audio")
        return sources

    def refresh_windows(self):
        self.set_status("Loading windows", WARN)
        try:
            self.windows = list_audio_windows()
        except Exception as exc:
            self.windows = []
            self.window_values = {}
            self.device_menu.configure(values=["No windows available"])
            self.device_var.set("No windows available")
            self.set_status("Window list error", ERROR)
            messagebox.showerror("Window audio", str(exc))
            return

        values = []
        self.window_values = {}
        hidden_apps = {"Dock", "Обои", "Window Server"}
        hidden_app_fragments = ("Open and Save Panel Service", "Заполнить автоматически")
        visible_windows = [
            window for window in self.windows
            if window.get("app")
            and window.get("app") not in hidden_apps
            and not any(fragment in window.get("app") for fragment in hidden_app_fragments)
        ]
        visible_windows.sort(
            key=lambda window: (
                str(window.get("app") or "").lower(),
                1 if (window.get("title") or "") == "(Untitled)" else 0,
                str(window.get("title") or "").lower(),
            )
        )

        for window in visible_windows:
            title = window.get("title") or "(Untitled)"
            app = window.get("app") or "Unknown app"
            value = f"{app} - {title} [{window.get('id')}]"
            values.append(value)
            self.window_values[value] = window.get("id")

        if not values:
            values = ["No capturable windows"]
        self.device_menu.configure(values=values)
        self.device_var.set(values[0])
        self.level_name_label.configure(text="Window")
        self.set_status("Ready", TEXT)

    def refresh_apps(self):
        self.set_status("Loading apps", WARN)
        try:
            self.apps = list_audio_apps()
        except Exception as exc:
            self.apps = []
            self.app_values = {}
            self.device_menu.configure(values=["No apps available"])
            self.device_var.set("No apps available")
            self.set_status("App list error", ERROR)
            messagebox.showerror("App audio", str(exc))
            return

        hidden_apps = {"Dock", "Обои", "Window Server"}
        visible_apps = [
            app for app in self.apps
            if app.get("app") and app.get("app") not in hidden_apps
        ]
        visible_apps.sort(key=lambda app: str(app.get("app") or "").lower())

        values = []
        self.app_values = {}
        for app in visible_apps:
            name = app.get("app") or "Unknown app"
            bundle = app.get("bundleIdentifier") or ""
            value = f"{name} [{app.get('pid')}]"
            if bundle:
                value = f"{name} - {bundle} [{app.get('pid')}]"
            values.append(value)
            self.app_values[value] = app.get("pid")

        if not values:
            values = ["No capturable apps"]
        self.device_menu.configure(values=values)
        self.device_var.set(values[0])
        self.level_name_label.configure(text="App")
        self.set_status("Ready", TEXT)

    def refresh_system_audio(self):
        self.set_status("Loading system audio", WARN)
        try:
            self.system_audio_devices = list_system_audio_devices()
        except Exception as exc:
            self.system_audio_devices = []
            self.system_audio_values = {}
            self.device_menu.configure(values=["No system audio available"])
            self.device_var.set("No system audio available")
            self.set_status("System audio error", ERROR)
            messagebox.showerror("System audio", str(exc))
            return

        values = ["Default system output"]
        self.system_audio_values = {values[0]: None}
        for device in self.system_audio_devices:
            default = " default" if device["is_default"] else ""
            value = f"{device['name']}{default}"
            values.append(value)
            self.system_audio_values[value] = device["id"]
        self.device_menu.configure(values=values)
        self.device_var.set(values[0])
        self.level_name_label.configure(text="System")
        self.set_status("Ready", TEXT)

    def ask_open_file(self, parent=None, **options):
        """Диалог выбора файла: на время диалога окно не держится поверх, иначе диалог прячется под ним."""
        pinned = bool(self.pin_var.get())
        if pinned:
            self.root.attributes("-topmost", False)
        try:
            return filedialog.askopenfilename(parent=parent or self.root, **options)
        finally:
            if pinned:
                self.root.attributes("-topmost", True)

    def browse_audio_file(self):
        start_dir = self.settings.get("last_audio_dir") or ""
        if not start_dir or not os.path.isdir(start_dir):
            start_dir = os.path.expanduser("~/Downloads")
        file_path = self.ask_open_file(
            initialdir=start_dir,
            title="Select Audio File for Transcription",
            filetypes=[
                (
                    "Audio Files",
                    "*.mp3 *.wav *.m4a *.aac *.flac *.ogg *.webm *.opus *.mp4 *.wma *.m4b",
                ),
                ("All Files", "*.*"),
            ],
        )
        if file_path:
            self.remember_setting("last_audio_dir", os.path.dirname(file_path))
            self.selected_audio_file = file_path
            self.selected_audio_duration = get_audio_duration_seconds(file_path)
            self.source_var.set("Audio file")
            self.on_source_changed()
            return file_path
        return None

    def open_file_transcribe(self):
        file_path = self.browse_audio_file()
        if file_path:
            self.start()

    def on_source_changed(self, _event=None):
        if self.source_var.get() == "Audio file":
            self.refresh_source_button.configure(text="Browse...")
            if self.selected_audio_file and os.path.exists(self.selected_audio_file):
                self.device_menu.configure(values=[self.selected_audio_file])
                self.device_var.set(self.selected_audio_file)
                self.level_name_label.configure(
                    text=f"File {format_duration(self.selected_audio_duration)}"
                )
            else:
                self.device_menu.configure(values=["No file selected. Click Browse..."])
                self.device_var.set("No file selected. Click Browse...")
                self.level_name_label.configure(text="File")
            self.level.configure(value=0)
            self.set_status("Ready", TEXT)
        else:
            self.refresh_source_button.configure(text="Refresh")
            self.refresh_current_source()

    def refresh_current_source(self):
        if self.source_var.get() == "Audio file":
            self.browse_audio_file()
        elif self.source_var.get() == "Window audio":
            self.refresh_windows()
        elif self.source_var.get() == "App audio":
            self.refresh_apps()
        elif self.source_var.get() == "System audio":
            self.refresh_system_audio()
        else:
            self.refresh_devices()
            self.set_status("Ready", TEXT)

    def _build_menubar(self):
        """The macOS menu bar: every command in one place, also the ones the toolbar has no room for."""
        menubar = tk.Menu(self.root)

        file_menu = tk.Menu(menubar, tearoff=0)
        file_menu.add_command(label="Start", command=self.start)
        file_menu.add_command(label="Stop", command=self.stop)
        file_menu.add_separator()
        file_menu.add_command(label="Transcribe audio file…", command=self.open_file_transcribe)
        file_menu.add_command(label="Meeting summary…", command=self.open_summary_window)
        file_menu.add_separator()
        file_menu.add_command(label="Clear transcript", command=self.clear)
        menubar.add_cascade(label="File", menu=file_menu)

        answers_menu = tk.Menu(menubar, tearoff=0)
        answers_menu.add_checkbutton(label="Answer questions", variable=self.answer_var, command=self.toggle_answer_mode)
        answers_menu.add_separator()
        answers_menu.add_radiobutton(
            label="Prepared answers, word for word",
            variable=self.answer_mode_var,
            value="prepared",
            command=lambda: self.set_answer_mode("prepared"),
        )
        answers_menu.add_radiobutton(
            label="AI answers, generated",
            variable=self.answer_mode_var,
            value="generate",
            command=lambda: self.set_answer_mode("generate"),
        )
        answers_menu.add_separator()
        answers_menu.add_checkbutton(label="Use knowledge in AI answers (RAG)", variable=self.rag_var, command=self.toggle_rag_mode)
        answers_menu.add_command(label="Answer prompt…", command=self.open_prompt)
        self.answer_ru_var = tk.BooleanVar(value=bool(self.settings.get("answer_ru", True)))
        answers_menu.add_checkbutton(
            label="Перевод ответа на русский",
            variable=self.answer_ru_var,
            command=lambda: self.remember_setting("answer_ru", bool(self.answer_ru_var.get())),
        )
        answers_menu.add_separator()
        answers_menu.add_command(label="Двойной клик по фразе: ответ на неё", state="disabled")
        menubar.add_cascade(label="Answers", menu=answers_menu)

        self.knowledge_menu = tk.Menu(menubar, tearoff=0, postcommand=self._fill_knowledge_menu)
        menubar.add_cascade(label="Knowledge", menu=self.knowledge_menu)
        self._fill_knowledge_menu()

        view_menu = tk.Menu(menubar, tearoff=0)
        view_menu.add_checkbutton(label="Always on top", variable=self.pin_var, command=self.apply_topmost)
        view_menu.add_separator()
        view_menu.add_command(label="Крупнее", accelerator="Command-=", command=lambda: self.zoom(+1))
        view_menu.add_command(label="Мельче", accelerator="Command--", command=lambda: self.zoom(-1))
        view_menu.add_command(label="Обычный размер", accelerator="Command-0", command=lambda: self.zoom(0))
        for sequence, step in (("<Command-equal>", 1), ("<Command-plus>", 1), ("<Command-minus>", -1), ("<Command-0>", 0)):
            self.root.bind_all(sequence, lambda _event, step=step: (self.zoom(step), "break")[1])
        view_menu.add_command(label="Settings…", command=self.open_settings)
        menubar.add_cascade(label="View", menu=view_menu)

        self.root.config(menu=menubar)
        try:
            # Cmd+, in the application menu opens Settings, as in other Mac apps
            self.root.createcommand("tk::mac::ShowPreferences", self.open_settings)
        except tk.TclError:
            pass

    def _fill_knowledge_menu(self):
        menu = self.knowledge_menu
        menu.delete(0, "end")
        menu.add_command(label="Knowledge base…", command=self.open_knowledge)
        menu.add_command(label="New profile…", command=self.new_profile)
        menu.add_separator()
        for name in list_profiles():
            menu.add_radiobutton(
                label=name,
                variable=self.profile_var,
                value=name,
                command=lambda value=name: self.switch_profile(value),
            )

    def set_answer_mode(self, mode):
        self.settings["answer_mode"] = mode
        self.answer_mode_var.set(mode)
        try:
            save_settings(self.settings)
        except OSError as exc:
            messagebox.showerror("Settings", f"Не удалось сохранить режим ответов: {exc}")
        self.refresh_mode_buttons()
        self.update_config_label()
        self.set_status("Prepared answers" if mode == "prepared" else "AI answers", RU)

    def refresh_mode_buttons(self):
        current = self.settings.get("answer_mode", "generate")
        for mode, button in self.mode_buttons.items():
            if mode == current:
                button.restyle(bg=EN, fg="#101010", active_bg="#9ccfff")
            else:
                button.restyle(bg=SURFACE_ALT, fg=TEXT, active_bg=LINE)

    def switch_profile(self, name):
        slug = set_profile(name)
        self.settings["knowledge_profile"] = slug
        self.profile_var.set(slug)
        try:
            save_settings(self.settings)
        except OSError as exc:
            messagebox.showerror("Settings", f"Не удалось сохранить профиль: {exc}")
        self.profile_menu.configure(values=list_profiles())
        self.update_config_label()
        self.set_status(f"Knowledge: {slug}", RU)
        if self.knowledge_window and self.knowledge_window.winfo_exists():
            self.knowledge_window.destroy()
            self.knowledge_window = None
            self.open_knowledge()

    def new_profile(self):
        name = simpledialog.askstring(
            "New knowledge profile",
            "Profile name, for example: Juno session",
            parent=self.knowledge_window if self.knowledge_window and self.knowledge_window.winfo_exists() else self.root,
        )
        if not name or not name.strip():
            return
        self.switch_profile(create_profile(name))

    def remember_setting(self, key, value):
        if self.settings.get(key) == value:
            return
        self.settings[key] = value
        try:
            save_settings(self.settings)
        except Exception:
            pass

    ZOOM_STEPS = (0.6, 0.7, 0.8, 0.9, 1.0, 1.1, 1.25, 1.4, 1.6)

    def zoom(self, step):
        """Масштаб текста в чате: +1 крупнее, -1 мельче, 0 обычный."""
        current = float(self.settings.get("font_scale", 1.0))
        if step == 0:
            scale = 1.0
        else:
            nearest = min(range(len(self.ZOOM_STEPS)), key=lambda i: abs(self.ZOOM_STEPS[i] - current))
            scale = self.ZOOM_STEPS[max(0, min(len(self.ZOOM_STEPS) - 1, nearest + step))]
        self.apply_zoom(scale)
        self.set_status(f"Zoom {round(scale * 100)}%", RU)

    def apply_zoom(self, scale, save=True):
        for name, (size, _weight) in ROW_FONT_SIZES.items():
            ROW_FONTS[name].configure(size=max(7, round(size * scale)))
        if save:
            self.remember_setting("font_scale", scale)
        # ячейки EN/RU пересчитывают высоту под новый шрифт
        for row in getattr(self, "rows", []):
            row._fit_text(row.en_box)
            row._fit_text(row.ru_box)

    def apply_topmost(self):
        pinned = bool(self.pin_var.get())
        self.root.attributes("-topmost", pinned)
        self.remember_setting("always_on_top", pinned)

    def source_language(self):
        return language_info("en")

    def target_language(self):
        return language_info(self.settings["target_language_code"])

    def update_language_labels(self):
        source = self.source_language()
        target = self.target_language()
        self.direction_label.configure(text=f"Live {source['short']} -> {target['short']}")
        self.source_badge_label.configure(text=source["short"])
        self.source_header_label.configure(text=source["speech"])
        self.target_badge_label.configure(text=target["short"])
        self.target_header_label.configure(text=target["translation"])
        self.empty_label.configure(
            text=(
                f"Нажми Start и говори по-{source['name']}. "
                f"Здесь появятся пары {source['short']}/{target['short']}.\n"
                "Двойной клик по фразе: ответ на неё."
            )
        )

    def update_config_label(self):
        model = self.settings["model"] or DEFAULT_SETTINGS["model"]
        target = self.settings["target_language_code"] or DEFAULT_SETTINGS["target_language_code"]
        key_state = "API saved" if self.settings["api_key"] else "API missing"
        if not self.settings["answer_enabled"]:
            answer_state = "answers: off"
        elif self.settings.get("answer_mode") == "prepared":
            answer_state = f"answers: prepared >= {float(self.settings.get('prepared_min_similarity', 0.8)):.2f}"
        else:
            answer_state = f"answers: AI {self.settings['answer_model']}"
        rag_state = (
            f"rag: {self.settings['embedding_model']} >= {float(self.settings['rag_min_similarity']):.2f}"
            if self.settings["rag_enabled"]
            else "rag: off"
        )
        mode_state = f"mode: {self.settings['transcript_mode']}"
        self.config_label.configure(
            text=f"{model} | target: {target} | {mode_state} | {answer_state} | base: {current_profile()} | {rag_state} | {key_state}"
        )

    def toggle_answer_mode(self):
        self.settings["answer_enabled"] = bool(self.answer_var.get())
        try:
            save_settings(self.settings)
        except OSError as exc:
            messagebox.showerror("Settings", f"Не удалось сохранить Answer mode: {exc}")
            self.answer_var.set(not self.answer_var.get())
            self.settings["answer_enabled"] = bool(self.answer_var.get())
            return
        self.update_config_label()
        self.set_status("Answer on" if self.settings["answer_enabled"] else "Answer off", RU)

    def toggle_rag_mode(self):
        self.settings["rag_enabled"] = bool(self.rag_var.get())
        try:
            save_settings(self.settings)
        except OSError as exc:
            messagebox.showerror("Settings", f"Не удалось сохранить RAG mode: {exc}")
            self.rag_var.set(not self.rag_var.get())
            self.settings["rag_enabled"] = bool(self.rag_var.get())
            return
        self.update_config_label()
        self.set_status("RAG on" if self.settings["rag_enabled"] else "RAG off", RU)

    def open_knowledge(self):
        if self.knowledge_window and self.knowledge_window.winfo_exists():
            self.knowledge_window.lift()
            return

        window = tk.Toplevel(self.root)
        self.knowledge_window = window
        window.title("Gem Translate Knowledge")
        window.geometry("820x560")
        window.minsize(740, 500)
        window.configure(bg=BG)
        window.transient(self.root)
        window.grid_columnconfigure(0, weight=1)
        window.grid_rowconfigure(2, weight=1)

        header = tk.Frame(window, bg=BG)
        header.grid(row=0, column=0, sticky="ew", padx=18, pady=(18, 10))
        header.grid_columnconfigure(0, weight=1)

        tk.Label(
            header,
            text=f"Knowledge Base · {current_profile()}",
            bg=BG,
            fg=TEXT,
            font=("SF Pro Display", 20, "bold"),
        ).grid(row=0, column=0, sticky="w")

        stats_label = tk.Label(
            header,
            text="",
            bg=BG,
            fg=MUTED,
            font=("SF Pro Text", 11),
            anchor="w",
        )
        stats_label.grid(row=1, column=0, sticky="ew", pady=(4, 0))

        actions = tk.Frame(header, bg=BG)
        actions.grid(row=2, column=0, sticky="w", pady=(10, 0))

        list_frame = tk.Frame(window, bg=SURFACE, highlightbackground=LINE, highlightthickness=1)
        list_frame.grid(row=1, column=0, sticky="ew", padx=18, pady=(0, 12))
        list_frame.grid_columnconfigure(0, weight=1)

        sources_list = tk.Listbox(
            list_frame,
            bg=SURFACE,
            fg=TEXT,
            selectbackground="#35506a",
            selectforeground=TEXT,
            highlightthickness=0,
            relief="flat",
            height=7,
            font=("SF Pro Text", 12),
        )
        sources_list.grid(row=0, column=0, sticky="ew", padx=10, pady=10)

        preview = tk.Text(
            window,
            bg=SURFACE,
            fg=TEXT,
            insertbackground=TEXT,
            relief="flat",
            wrap="word",
            font=("SF Pro Text", 12),
            padx=12,
            pady=12,
        )
        preview.grid(row=2, column=0, sticky="nsew", padx=18, pady=(0, 18))
        setup_text_copy_menu(preview)

        def selected_source():
            selection = sources_list.curselection()
            if not selection:
                return None
            data = load_knowledge()
            index = selection[0]
            if index >= len(data["sources"]):
                return None
            return data["sources"][index]

        def refresh_view():
            data = load_knowledge()
            stats = knowledge_stats()
            stats_label.configure(
                text=(
                    f"profile: {current_profile()} | {stats['sources']} files | {stats['chunks']} chunks | "
                    f"{stats['embedded_chunks']} embedded | "
                    f"{stats['chars']} chars | {stats['path']}"
                )
            )
            sources_list.delete(0, tk.END)
            for source in data["sources"]:
                sources_list.insert(
                    tk.END,
                    f"{source.get('name')} | {source.get('kind', 'text')} | {source.get('chunks', 0)} chunks | "
                    f"{source.get('added_at')}",
                )
            preview.delete("1.0", tk.END)
            if data["sources"]:
                sources_list.selection_set(tk.END)
                show_source_preview()
            else:
                preview.insert(
                    "1.0",
                    "Добавь .txt/.md файл с опытом, проектами, резюме, портфолио или личной историей.\n\n"
                    "Новые файлы добавляются к существующей базе, не заменяя ее.\n\n"
                    "Готовые ответы: блоки «Question: ...» и «Prepared answer: ...» через пустую строку. "
                    "Каждый блок станет отдельным ответом для режима Prepared.\n\n"
                    "Для другого проекта или звонка создай отдельный профиль: New Profile.",
                )

        def show_source_preview(_event=None):
            source = selected_source()
            preview.delete("1.0", tk.END)
            if not source:
                return
            data = load_knowledge()
            chunks = [
                chunk for chunk in data["chunks"]
                if chunk.get("source_id") == source.get("id")
            ]
            preview.insert(
                "1.0",
                (
                    f"File: {source.get('name')}\n"
                    f"Path: {source.get('path')}\n"
                    f"Added: {source.get('added_at')}\n"
                    f"Chunks: {source.get('chunks', 0)}\n\n"
                    f"Embedding model: {source.get('embedding_model', 'not indexed')}\n\n"
                ),
            )
            for chunk in chunks[:3]:
                preview.insert(tk.END, f"--- Chunk {chunk.get('index', 0) + 1} ---\n")
                preview.insert(tk.END, chunk.get("text", "")[:1400])
                preview.insert(tk.END, "\n\n")

        def add_file():
            if not self.settings["api_key"]:
                messagebox.showerror("Knowledge", "Сначала сохрани Google API key в Settings.")
                return
            path = self.ask_open_file(
                parent=window,
                title="Add knowledge text file",
                filetypes=[
                    ("Text files", "*.txt *.md *.markdown"),
                    ("All files", "*.*"),
                ],
            )
            if not path:
                return
            self.set_status("Embedding file", WARN)
            result = {}
            api_key = self.settings["api_key"]
            embedding_model = self.settings["embedding_model"]

            want_russian = bool(self.settings.get("answer_ru", True))
            answer_model = self.settings["answer_model"]

            def work():
                try:
                    result["source"] = add_text_file(path, api_key=api_key, embedding_model=embedding_model)
                except Exception as exc:
                    result["error"] = exc
                    return
                if want_russian:
                    try:
                        translate_missing_answers(api_key, None)
                    except Exception as exc:
                        result["translation_error"] = exc

            worker = threading.Thread(target=work, daemon=True)
            worker.start()

            # The free Google tier allows 100 embeddings a minute: a long file may wait, the window stays usable
            def finish():
                if worker.is_alive():
                    window.after(300, finish)
                    return
                if "error" in result:
                    self.set_status("Knowledge error", ERROR)
                    messagebox.showerror("Knowledge", f"Не удалось добавить файл: {result['error']}", parent=window)
                    return
                source = result["source"]
                self.set_status("Knowledge added", RU)
                refresh_view()
                messagebox.showinfo(
                    "Knowledge",
                    f"Добавлено в профиль {current_profile()}: {source['name']}\n"
                    f"Тип: {source.get('kind', 'text')}, chunks: {source['chunks']}",
                    parent=window,
                )

            finish()

        def clear_base():
            if not messagebox.askyesno("Knowledge", f"Очистить профиль {current_profile()}?", parent=window):
                return
            clear_knowledge()
            self.set_status("Knowledge cleared", WARN)
            refresh_view()

        def rebuild_base():
            if not self.settings["api_key"]:
                messagebox.showerror("Knowledge", "Сначала сохрани Google API key в Settings.")
                return
            if not messagebox.askyesno(
                "Knowledge",
                f"Пересчитать embeddings для всей базы через {self.settings['embedding_model']}?",
            ):
                return
            try:
                self.set_status("Rebuilding embeddings", WARN)
                rebuild_embeddings(
                    api_key=self.settings["api_key"],
                    embedding_model=self.settings["embedding_model"],
                )
            except Exception as exc:
                messagebox.showerror("Knowledge", f"Не удалось пересчитать embeddings: {exc}")
                return
            self.set_status("Embeddings rebuilt", RU)
            refresh_view()

        FlatButton(
            actions,
            text="New Profile",
            command=self.new_profile,
            bg=SURFACE_ALT,
            fg=TEXT,
            active_bg=LINE,
            padx=14,
        ).pack(side="left", padx=(0, 8))

        FlatButton(
            actions,
            text="Add Text File",
            command=add_file,
            bg=RU,
            fg="#101010",
            active_bg="#95e9a5",
            padx=14,
        ).pack(side="left", padx=(0, 8))

        FlatButton(
            actions,
            text="Rebuild Embeddings",
            command=rebuild_base,
            bg=SURFACE_ALT,
            fg=TEXT,
            active_bg=LINE,
            padx=14,
        ).pack(side="left", padx=(0, 8))

        FlatButton(
            actions,
            text="Clear Base",
            command=clear_base,
            bg=ERROR,
            fg="#101010",
            active_bg="#ff8a8a",
            padx=14,
        ).pack(side="left")

        sources_list.bind("<<ListboxSelect>>", show_source_preview)
        refresh_view()

    def open_summary_window(self):
        if not self.rows:
            messagebox.showinfo("Standup Summary", "Транскрипция пуста. Сначала запустите запись или перевод.")
            return

        window = tk.Toplevel(self.root)
        window.title("Standup / Meeting Summary")
        window.geometry("780x580")
        window.minsize(640, 440)
        window.configure(bg=BG)
        window.transient(self.root)
        window.grid_columnconfigure(0, weight=1)
        window.grid_rowconfigure(1, weight=1)

        header = tk.Frame(window, bg=BG)
        header.grid(row=0, column=0, sticky="ew", padx=18, pady=(18, 10))
        header.grid_columnconfigure(0, weight=1)

        tk.Label(
            header,
            text="Standup / Meeting Summary",
            bg=BG,
            fg=TEXT,
            font=("SF Pro Display", 20, "bold"),
        ).grid(row=0, column=0, sticky="w")

        status_label = tk.Label(
            header,
            text="Generating summary with Gemini AI...",
            bg=BG,
            fg=WARN,
            font=("SF Pro Text", 11),
        )
        status_label.grid(row=1, column=0, sticky="w", pady=(4, 0))

        text_area = tk.Text(
            window,
            bg=SURFACE,
            fg=TEXT,
            insertbackground=TEXT,
            relief="flat",
            wrap="word",
            font=("SF Pro Text", 13),
            padx=12,
            pady=12,
        )
        text_area.grid(row=1, column=0, sticky="nsew", padx=18, pady=(0, 14))
        setup_text_copy_menu(text_area)

        buttons = tk.Frame(window, bg=BG)
        buttons.grid(row=2, column=0, sticky="e", padx=18, pady=(0, 18))

        def copy_summary():
            content = text_area.get("1.0", tk.END).strip()
            if content:
                window.clipboard_clear()
                window.clipboard_append(content)
                status_label.configure(text="Summary copied to clipboard!", fg=RU)

        copy_btn = FlatButton(
            buttons,
            text="Copy Summary",
            command=copy_summary,
            bg=RU,
            fg="#101010",
            active_bg="#95e9a5",
            padx=18,
        )
        copy_btn.pack(side="right")

        lines = []
        for row in self.rows:
            en = row.english.strip()
            ru = row.russian.strip()
            if en or ru:
                lines.append(f"[{row.timestamp}] EN: {en} | RU: {ru}")
        transcript_text = "\n".join(lines)

        def generate_worker():
            try:
                summary = generate_standup_summary(
                    api_key=self.settings["api_key"],
                    model=self.settings["answer_model"],
                    transcript_text=transcript_text,
                    summary_language=self.settings["answer_language"],
                )
                def update_ui():
                    text_area.insert("1.0", summary or "No summary generated.")
                    status_label.configure(text="Summary generated successfully.", fg=RU)
                self.root.after_idle(update_ui)
            except Exception as exc:
                def update_err():
                    text_area.insert("1.0", f"Error generating summary: {exc}")
                    status_label.configure(text="Error generating summary", fg=ERROR)
                self.root.after_idle(update_err)

        threading.Thread(target=generate_worker, daemon=True).start()

    def open_prompt(self):
        if self.prompt_window and self.prompt_window.winfo_exists():
            self.prompt_window.lift()
            return

        window = tk.Toplevel(self.root)
        self.prompt_window = window
        window.title("Gem Translate Answer Prompt")
        window.geometry("760x520")
        window.minsize(660, 460)
        window.configure(bg=BG)
        window.transient(self.root)
        window.grid_columnconfigure(0, weight=1)
        window.grid_rowconfigure(1, weight=1)

        header = tk.Frame(window, bg=BG)
        header.grid(row=0, column=0, sticky="ew", padx=18, pady=(18, 10))
        header.grid_columnconfigure(0, weight=1)

        tk.Label(
            header,
            text="Answer Prompt",
            bg=BG,
            fg=TEXT,
            font=("SF Pro Display", 20, "bold"),
        ).grid(row=0, column=0, sticky="w")

        tk.Label(
            header,
            text="Works for simple answers and RAG answers. RAG context is added separately when enabled.",
            bg=BG,
            fg=MUTED,
            font=("SF Pro Text", 11),
        ).grid(row=1, column=0, sticky="w", pady=(4, 0))

        prompt_text = tk.Text(
            window,
            bg=SURFACE,
            fg=TEXT,
            insertbackground=TEXT,
            relief="flat",
            wrap="word",
            font=("SF Pro Text", 13),
            padx=12,
            pady=12,
        )
        prompt_text.grid(row=1, column=0, sticky="nsew", padx=18, pady=(0, 14))
        prompt_text.insert("1.0", self.settings.get("answer_prompt", DEFAULT_SETTINGS["answer_prompt"]))
        setup_text_copy_menu(prompt_text, editable=True)

        buttons = tk.Frame(window, bg=BG)
        buttons.grid(row=2, column=0, sticky="ew", padx=18, pady=(0, 18))

        left_buttons = tk.Frame(buttons, bg=BG)
        left_buttons.pack(side="left")

        right_buttons = tk.Frame(buttons, bg=BG)
        right_buttons.pack(side="right")

        def reset_prompt():
            prompt_text.delete("1.0", tk.END)
            prompt_text.insert("1.0", DEFAULT_SETTINGS["answer_prompt"])

        def set_standup_prompt():
            prompt_text.delete("1.0", tk.END)
            prompt_text.insert("1.0", STANDUP_PROMPT_TEMPLATE)

        def save_prompt():
            self.settings["answer_prompt"] = prompt_text.get("1.0", tk.END).strip()
            if not self.settings["answer_prompt"]:
                self.settings["answer_prompt"] = DEFAULT_SETTINGS["answer_prompt"]
            try:
                save_settings(self.settings)
            except OSError as exc:
                messagebox.showerror("Prompt", f"Не удалось сохранить prompt: {exc}")
                return
            self.set_status("Prompt saved", RU)
            window.destroy()

        FlatButton(
            left_buttons,
            text="Standup Preset",
            command=set_standup_prompt,
            bg=WARN,
            fg="#101010",
            active_bg="#ffda88",
            padx=14,
        ).pack(side="left", padx=(0, 8))

        FlatButton(
            left_buttons,
            text="Default Preset",
            command=reset_prompt,
            bg=SURFACE_ALT,
            fg=TEXT,
            active_bg=LINE,
            padx=14,
        ).pack(side="left")

        FlatButton(
            right_buttons,
            text="Reset",
            command=reset_prompt,
            bg=SURFACE_ALT,
            fg=TEXT,
            active_bg=LINE,
            padx=16,
        ).pack(side="left", padx=(0, 8))

        FlatButton(
            right_buttons,
            text="Save",
            command=save_prompt,
            bg=RU,
            fg="#101010",
            active_bg="#95e9a5",
            padx=18,
        ).pack(side="left")

    def open_settings(self):
        if self.settings_window and self.settings_window.winfo_exists():
            self.settings_window.lift()
            return

        window = tk.Toplevel(self.root)
        self.settings_window = window
        window.title("Gem Translate Settings")
        window.geometry("760x760")
        window.minsize(700, 720)
        window.configure(bg=BG)
        window.transient(self.root)
        window.grid_columnconfigure(0, weight=1)

        frame = tk.Frame(window, bg=BG)
        frame.grid(row=0, column=0, sticky="nsew", padx=18, pady=18)
        frame.grid_columnconfigure(1, weight=1)

        api_var = tk.StringVar(value=self.settings["api_key"])
        model_var = tk.StringVar(value=self.settings["model"])
        target_var = tk.StringVar(value=self.settings["target_language_code"])
        echo_var = tk.BooleanVar(value=bool(self.settings["echo_target_language"]))
        transcript_mode_var = tk.StringVar(value=self.settings["transcript_mode"])
        answer_enabled_var = tk.BooleanVar(value=bool(self.settings["answer_enabled"]))
        answer_model_var = tk.StringVar(value=self.settings["answer_model"])
        answer_language_var = tk.StringVar(value=self.settings["answer_language"])
        rag_enabled_var = tk.BooleanVar(value=bool(self.settings["rag_enabled"]))
        embedding_model_var = tk.StringVar(value=self.settings["embedding_model"])
        rag_min_similarity_var = tk.StringVar(value=str(self.settings["rag_min_similarity"]))
        rag_top_k_var = tk.StringVar(value=str(self.settings["rag_top_k"]))
        keywords_var = tk.StringVar(value=str(self.settings.get("keywords", DEFAULT_SETTINGS["keywords"])))
        keyword_alert_var = tk.BooleanVar(value=bool(self.settings.get("keyword_alert_enabled", DEFAULT_SETTINGS["keyword_alert_enabled"])))

        self._settings_label(frame, 0, "Google API key(s)")
        api_entry = tk.Entry(
            frame,
            textvariable=api_var,
            show="•",
            bg=SURFACE,
            fg=TEXT,
            insertbackground=TEXT,
            relief="flat",
            font=("SF Mono", 12),
        )
        api_entry.grid(row=0, column=1, sticky="ew", pady=8, ipady=8)

        show_var = tk.BooleanVar(value=False)

        def toggle_key():
            api_entry.configure(show="" if show_var.get() else "•")

        tk.Checkbutton(
            frame,
            text="Show",
            variable=show_var,
            command=toggle_key,
            bg=BG,
            fg=TEXT,
            selectcolor=SURFACE,
            activebackground=BG,
            activeforeground=TEXT,
            font=("SF Pro Text", 11),
        ).grid(row=0, column=2, sticky="w", padx=(10, 0))

        self._settings_label(frame, 1, "Translation model")
        model_box = ttk.Combobox(
            frame,
            textvariable=model_var,
            values=[
                "gemini-3.5-live-translate-preview",
            ],
        )
        model_box.grid(row=1, column=1, columnspan=2, sticky="ew", pady=8, ipady=4)

        self._settings_label(frame, 2, "Target language")
        target_box = ttk.Combobox(
            frame,
            textvariable=target_var,
            values=["ru", "en", "hy", "es", "de", "fr", "it", "pt", "tr"],
            width=10,
        )
        target_box.grid(row=2, column=1, sticky="w", pady=8, ipady=4)

        tk.Checkbutton(
            frame,
            text="Echo target language audio",
            variable=echo_var,
            bg=BG,
            fg=TEXT,
            selectcolor=SURFACE,
            activebackground=BG,
            activeforeground=TEXT,
            font=("SF Pro Text", 12),
        ).grid(row=3, column=1, columnspan=2, sticky="w", pady=(8, 16))

        self._settings_label(frame, 4, "Transcript mode")
        transcript_mode_box = ttk.Combobox(
            frame,
            textvariable=transcript_mode_var,
            values=["interview", "fast"],
            state="readonly",
            width=14,
        )
        transcript_mode_box.grid(row=4, column=1, sticky="w", pady=8, ipady=4)

        tk.Label(
            frame,
            text="interview = grouped turns + answers | fast = immediate stream",
            bg=BG,
            fg=MUTED,
            font=("SF Pro Text", 10),
        ).grid(row=4, column=1, sticky="w", padx=(150, 0), pady=8)

        separator = tk.Frame(frame, bg=LINE, height=1)
        separator.grid(row=5, column=0, columnspan=3, sticky="ew", pady=(4, 14))

        tk.Checkbutton(
            frame,
            text="Enable answer model",
            variable=answer_enabled_var,
            bg=BG,
            fg=TEXT,
            selectcolor=SURFACE,
            activebackground=BG,
            activeforeground=TEXT,
            font=("SF Pro Text", 12, "bold"),
        ).grid(row=6, column=1, columnspan=2, sticky="w", pady=8)

        self._settings_label(frame, 7, "Answer model")
        answer_model_box = ttk.Combobox(
            frame,
            textvariable=answer_model_var,
            values=[
                "gemini-2.5-flash",
                "gemini-3.5-flash",
                "gemini-2.5-pro",
            ],
        )
        answer_model_box.grid(row=7, column=1, columnspan=2, sticky="ew", pady=8, ipady=4)

        self._settings_label(frame, 8, "Answer language")
        answer_language_box = ttk.Combobox(
            frame,
            textvariable=answer_language_var,
            values=["ru", "en", "hy", "es", "de", "fr", "it", "pt", "tr"],
            width=10,
        )
        answer_language_box.grid(row=8, column=1, sticky="w", pady=8, ipady=4)

        separator2 = tk.Frame(frame, bg=LINE, height=1)
        separator2.grid(row=9, column=0, columnspan=3, sticky="ew", pady=(4, 14))

        tk.Checkbutton(
            frame,
            text="Enable RAG knowledge",
            variable=rag_enabled_var,
            bg=BG,
            fg=TEXT,
            selectcolor=SURFACE,
            activebackground=BG,
            activeforeground=TEXT,
            font=("SF Pro Text", 12, "bold"),
        ).grid(row=10, column=1, columnspan=2, sticky="w", pady=8)

        self._settings_label(frame, 11, "Embedding model")
        embedding_model_box = ttk.Combobox(
            frame,
            textvariable=embedding_model_var,
            values=[
                "gemini-embedding-2",
                "gemini-embedding-001",
            ],
        )
        embedding_model_box.grid(row=11, column=1, columnspan=2, sticky="ew", pady=8, ipady=4)

        self._settings_label(frame, 12, "Min similarity")
        min_similarity_entry = tk.Entry(
            frame,
            textvariable=rag_min_similarity_var,
            bg=SURFACE,
            fg=TEXT,
            insertbackground=TEXT,
            relief="flat",
            font=("SF Mono", 12),
            width=10,
        )
        min_similarity_entry.grid(row=12, column=1, sticky="w", pady=8, ipady=8)

        tk.Label(
            frame,
            text="0.30 loose | 0.42 balanced | 0.55 strict",
            bg=BG,
            fg=MUTED,
            font=("SF Pro Text", 10),
        ).grid(row=12, column=1, sticky="w", padx=(110, 0), pady=8)

        self._settings_label(frame, 13, "Top chunks")
        top_k_entry = tk.Entry(
            frame,
            textvariable=rag_top_k_var,
            bg=SURFACE,
            fg=TEXT,
            insertbackground=TEXT,
            relief="flat",
            font=("SF Mono", 12),
            width=10,
        )
        top_k_entry.grid(row=13, column=1, sticky="w", pady=8, ipady=8)

        self._settings_label(frame, 14, "Keywords / Mentions")
        keywords_entry = tk.Entry(
            frame,
            textvariable=keywords_var,
            bg=SURFACE,
            fg=TEXT,
            insertbackground=TEXT,
            relief="flat",
            font=("SF Mono", 12),
        )
        keywords_entry.grid(row=14, column=1, sticky="ew", pady=8, ipady=8)

        tk.Checkbutton(
            frame,
            text="Alert",
            variable=keyword_alert_var,
            bg=BG,
            fg=TEXT,
            selectcolor=SURFACE,
            activebackground=BG,
            activeforeground=TEXT,
            font=("SF Pro Text", 11),
        ).grid(row=14, column=2, sticky="w", padx=(10, 0))

        path_label = tk.Label(
            frame,
            text=f"Saved in {SETTINGS_PATH}",
            bg=BG,
            fg=MUTED,
            font=("SF Pro Text", 10),
            anchor="w",
        )
        path_label.grid(row=15, column=0, columnspan=3, sticky="ew", pady=(4, 16))

        buttons = tk.Frame(frame, bg=BG)
        buttons.grid(row=16, column=0, columnspan=3, sticky="e")

        def save_and_close():
            try:
                rag_min_similarity = float(rag_min_similarity_var.get().strip())
                rag_top_k = int(rag_top_k_var.get().strip())
            except ValueError:
                messagebox.showerror("Settings", "Min similarity должен быть числом, Top chunks целым числом.")
                return
            rag_min_similarity = max(0.0, min(1.0, rag_min_similarity))
            rag_top_k = max(1, min(12, rag_top_k))
            self.settings = {
                "api_key": api_var.get().strip(),
                "model": model_var.get().strip() or DEFAULT_SETTINGS["model"],
                "target_language_code": target_var.get().strip() or DEFAULT_SETTINGS["target_language_code"],
                "echo_target_language": bool(echo_var.get()),
                "transcript_mode": transcript_mode_var.get().strip() or DEFAULT_SETTINGS["transcript_mode"],
                "answer_enabled": bool(answer_enabled_var.get()),
                "answer_model": answer_model_var.get().strip() or DEFAULT_SETTINGS["answer_model"],
                "answer_language": answer_language_var.get().strip() or DEFAULT_SETTINGS["answer_language"],
                "answer_prompt": self.settings.get("answer_prompt", DEFAULT_SETTINGS["answer_prompt"]),
                "rag_enabled": bool(rag_enabled_var.get()),
                "embedding_model": embedding_model_var.get().strip() or DEFAULT_SETTINGS["embedding_model"],
                "rag_min_similarity": rag_min_similarity,
                "rag_top_k": rag_top_k,
                "keywords": keywords_var.get().strip(),
                "keyword_alert_enabled": bool(keyword_alert_var.get()),
            }
            self.answer_var.set(bool(self.settings["answer_enabled"]))
            self.rag_var.set(bool(self.settings["rag_enabled"]))
            if self.settings["transcript_mode"] == "fast":
                for row in self.rows:
                    if row.finalize_after_id:
                        self.root.after_cancel(row.finalize_after_id)
                        row.finalize_after_id = None
            try:
                save_settings(self.settings)
            except OSError as exc:
                messagebox.showerror("Settings", f"Не удалось сохранить настройки: {exc}")
                return
            self.update_language_labels()
            self.update_config_label()
            self.set_status("Settings saved", RU)
            window.destroy()

        FlatButton(
            buttons,
            text="Cancel",
            command=window.destroy,
            bg=SURFACE_ALT,
            fg=TEXT,
            active_bg=LINE,
            font=("SF Pro Text", 13),
            padx=16,
        ).pack(side="right", padx=(8, 0))

        FlatButton(
            buttons,
            text="Save",
            command=save_and_close,
            bg=RU,
            fg="#101010",
            active_bg="#95e9a5",
            font=("SF Pro Text", 13, "bold"),
            padx=18,
        ).pack(side="right")

        api_entry.focus_set()

    def _settings_label(self, parent, row, text):
        tk.Label(
            parent,
            text=text,
            bg=BG,
            fg=MUTED,
            font=("SF Pro Text", 12, "bold"),
            anchor="w",
        ).grid(row=row, column=0, sticky="w", padx=(0, 14), pady=8)

    def start(self):
        if self.worker and self.worker.is_alive():
            return
        self.follow_bottom = True
        if not self.settings["api_key"]:
            messagebox.showerror(
                "GOOGLE_API_KEY",
                "Открой Settings и сохрани Google API key перед запуском перевода.",
            )
            self.set_status("No API key", ERROR)
            return

        self.stop_flag.clear()
        self.started_at = time.time()
        self.session_timestamp = time.strftime("%Y%m%d_%H%M%S")
        self.set_running(True)
        self.set_status("Connecting", WARN)
        source_choice = self.source_var.get()
        if source_choice == "Window audio":
            source_type = "window"
        elif source_choice == "App audio":
            source_type = "app"
        elif source_choice == "System audio":
            source_type = "system_audio"
        elif source_choice == "Audio file":
            source_type = "file"
        else:
            source_type = "microphone"
        device_index = None
        window_id = None
        app_pid = None
        system_audio_id = None
        audio_file_path = None
        if source_type == "window":
            window_id = self.window_values.get(self.device_var.get())
            if window_id is None:
                self.set_running(False)
                self.set_status("No window", ERROR)
                messagebox.showerror("Window audio", "Выбери окно для захвата аудио.")
                return
        elif source_type == "app":
            app_pid = self.app_values.get(self.device_var.get())
            if app_pid is None:
                self.set_running(False)
                self.set_status("No app", ERROR)
                messagebox.showerror("App audio", "Выбери приложение для захвата аудио.")
                return
        elif source_type == "system_audio":
            system_audio_id = self.system_audio_values.get(self.device_var.get())
            if self.device_var.get() not in self.system_audio_values:
                self.set_running(False)
                self.set_status("No system audio", ERROR)
                messagebox.showerror("System audio", "Выбери system audio device.")
                return
        elif source_type == "file":
            if not self.selected_audio_file or not os.path.exists(self.selected_audio_file):
                audio_file_path = self.browse_audio_file()
                if not audio_file_path:
                    self.set_running(False)
                    self.set_status("No audio file", ERROR)
                    messagebox.showerror("Audio File", "Выбери файл для транскрипции.")
                    return
            else:
                audio_file_path = self.selected_audio_file
        else:
            device_index = self.device_values.get(self.device_var.get())
        settings = self.settings.copy()
        self.worker = threading.Thread(
            target=self._worker_main,
            args=(source_type, device_index, window_id, app_pid, system_audio_id, audio_file_path, settings),
            daemon=True,
        )
        self.worker.start()

    def _worker_main(self, source_type, device_index, window_id, app_pid, system_audio_id, audio_file_path, settings):
        def push(kind, value=None):
            self.events.put((kind, value))

        async def run():
            if source_type == "file":
                await transcribe_audio_file(
                    file_path=audio_file_path,
                    api_key=settings["api_key"],
                    model=settings.get("answer_model", "gemini-2.5-flash"),
                    target_language_code=settings["target_language_code"],
                    on_input=lambda text: push("input", text),
                    on_output=lambda text: push("output", text),
                    on_status=lambda value: push("status", value),
                    on_progress=lambda value: push("progress", value),
                    on_duration=lambda value: push("duration", value),
                    should_stop=self.stop_flag.is_set,
                )
            else:
                await capture_and_translate(
                    device_index=device_index,
                    source_type=source_type,
                    window_id=window_id,
                    app_pid=app_pid,
                    system_audio_id=system_audio_id,
                    api_key=settings["api_key"],
                    model=settings["model"],
                    target_language_code=settings["target_language_code"],
                    echo_target_language=settings["echo_target_language"],
                    on_input=lambda text: push("input", text),
                    on_output=lambda text: push("output", text),
                    on_level=lambda value: push("level", value),
                    on_status=lambda value: push("status", value),
                    should_stop=self.stop_flag.is_set,
                )

        try:
            asyncio.run(run())
        except Exception as exc:
            push("error", str(exc))
        finally:
            push("done")

    def save_transcript(self):
        if not self.session_timestamp:
            return
        has_content = False
        lines = []
        
        start_time_str = time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(self.started_at or time.time()))
        lines.append(f"# Translation Session: {start_time_str}")
        source_choice = self.source_var.get()
        device_choice = self.device_var.get()
        lines.append(f"- **Source**: {source_choice}")
        lines.append(f"- **Device/Window**: {device_choice}\n")
        lines.append("---")
        
        source_short = self.source_language()["short"]
        target_short = self.target_language()["short"]
        
        for row in self.rows:
            en = row.english.strip()
            ru = row.russian.strip()
            ans = row.answer.strip() if hasattr(row, 'answer') else ""
            if en or ru or ans:
                has_content = True
                lines.append(f"\n### [{row.timestamp}]")
                if en:
                    lines.append(f"- **{source_short}**: {en}")
                if ru:
                    lines.append(f"- **{target_short}**: {ru}")
                if ans:
                    lines.append(f"- **AI Answer**:\n{ans}")
        
        if not has_content:
            return
            
        try:
            transcripts_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "transcripts")
            os.makedirs(transcripts_dir, exist_ok=True)
            filename = f"transcript_{self.session_timestamp}.md"
            filepath = os.path.join(transcripts_dir, filename)
            with open(filepath, "w", encoding="utf-8") as f:
                f.write("\n".join(lines))
        except Exception as exc:
            print(f"Error saving transcript: {exc}")

    def stop(self):
        self.save_transcript()
        if self.worker and self.worker.is_alive():
            self.stop_flag.set()
            self.set_status("Stopping", WARN)
            self.stop_button.configure(state="disabled")

    def clear(self):
        self.save_transcript()
        self.session_timestamp = None
        for row in self.rows:
            if row.answer_after_id:
                self.root.after_cancel(row.answer_after_id)
            if row.finalize_after_id:
                self.root.after_cancel(row.finalize_after_id)
            if row.question_check_id:
                self.root.after_cancel(row.question_check_id)
            row.frame.destroy()
        self.rows.clear()
        self.current_row = None
        self.follow_bottom = True
        self.empty_label.pack(fill="x")
        self.canvas.yview_moveto(0)

    def close(self):
        self.save_transcript()
        self.stop_flag.set()
        self.root.after(120, self.root.destroy)

    def poll_events(self):
        try:
            while True:
                kind, value = self.events.get_nowait()
                if kind == "input":
                    self.add_english(value)
                    if self.is_transcribing_file:
                        self.transcribe_lines += 1
                        self.set_status(f"Transcribing... {self.transcribe_lines} lines", RU)
                elif kind == "output":
                    self.add_russian(value)
                elif kind == "answer":
                    row, text, *key = value
                    self.apply_answer(row, text, key[0] if key else "")
                elif kind == "answer_error":
                    row, text, *key = value
                    self.apply_answer(row, f"Answer error: {friendly_error(text)}", key[0] if key else "")
                elif kind == "level":
                    self.set_level(value)
                elif kind == "progress":
                    self.set_upload_progress(value)
                elif kind == "duration":
                    self.set_audio_duration(value)
                elif kind == "status":
                    self.handle_status(value)
                elif kind == "error":
                    self.set_running(False)
                    self.set_status("Error", ERROR)
                    err_msg = friendly_error(value)
                    try:
                        messagebox.showerror("Gem Translate", err_msg)
                    except Exception:
                        messagebox.showerror("Gem Translate", "Error occurred during transcription.")
                elif kind == "done":
                    self.set_running(False)
                    self.set_status("Ready", TEXT)
        except queue.Empty:
            pass
        self.root.after(80, self.poll_events)

    def handle_status(self, value):
        if value == "connected":
            self.set_status("Listening", RU)
        elif value == "uploading_file":
            self.level.configure(value=0)
            self.set_status("Uploading file...", WARN)
        elif value == "processing_file":
            self.level.configure(value=100)
            self.set_status("Processing file...", WARN)
        elif value == "transcribing":
            self.is_transcribing_file = True
            self.transcribe_lines = 0
            self.level.configure(mode="indeterminate")
            self.level.start(15)
            self.set_status("Transcribing... 0 lines", RU)
        elif value == "transcription_complete":
            self.stop_transcribing_progress()
            self.set_status("Transcribed", RU)
        elif value == "opening_window":
            self.set_status("Opening window", WARN)
        elif value == "opening_app":
            self.set_status("Opening app", WARN)
        elif value == "opening_system_audio":
            self.set_status("Opening system", WARN)
        elif value == "listening":
            self.set_status("Opening mic", WARN)
        elif value == "error":
            self.stop_transcribing_progress()
            self.set_status("Error", ERROR)
        elif value == "reconnecting":
            self.set_status("Reconnecting...", WARN)
        elif value == "stopped":
            self.stop_transcribing_progress()
            self.set_status("Ready", TEXT)

    def stop_transcribing_progress(self):
        if self.is_transcribing_file:
            self.is_transcribing_file = False
            self.level.stop()
            self.level.configure(mode="determinate", value=0)

    def set_status(self, text, color):
        self.status_label.configure(text=text, fg=color)

    def set_running(self, is_running):
        self.start_button.configure(state="disabled" if is_running else "normal")
        self.stop_button.configure(state="normal" if is_running else "disabled")
        self.device_menu.configure(state="disabled" if is_running else "readonly")
        self.source_menu.configure(state="disabled" if is_running else "readonly")
        self.refresh_source_button.configure(state="disabled" if is_running else "normal")
        if not is_running:
            self.started_at = None
            self.stop_transcribing_progress()
            self.level.configure(value=0)

    def set_level(self, raw_level):
        self.last_level = raw_level
        normalized = min(100, int(raw_level / 35))
        self.level.configure(value=normalized)

    def set_upload_progress(self, pct):
        self.level.configure(value=pct)
        self.set_status(f"Uploading file... {pct}%", WARN)

    def set_audio_duration(self, seconds):
        self.selected_audio_duration = seconds
        self.level_name_label.configure(text=f"File {format_duration(seconds)}")

    def check_keyword_mention(self, row, text):
        if not self.settings.get("keyword_alert_enabled", True):
            return
        raw_keywords = self.settings.get("keywords", "")
        if not raw_keywords:
            return
        keywords = [k.strip().lower() for k in raw_keywords.split(",") if k.strip()]
        if not keywords:
            return
        text_lower = (text or "").lower()
        matched = [k for k in keywords if k in text_lower]
        if matched:
            row.highlight_mention()
            matched_str = ", ".join(matched)
            self.set_status(f"Mention: {matched_str}", WARN)

    def add_english(self, text):
        if self.is_transcribing_file or self.settings["transcript_mode"] == "fast":
            self.add_english_fast(text)
            return
        if self.current_row is None or self.current_row.finalized:
            self.current_row = self._new_row()
        row = self.current_row
        row.set_english(merge_text(row.english, text))
        row.set_finalized(False)
        self.check_keyword_mention(row, text)
        self.schedule_turn_finalize(row)
        if "?" in text and self.settings["answer_enabled"] and self.settings.get("answer_mode") == "prepared":
            if row.question_check_id:
                self.root.after_cancel(row.question_check_id)
            row.question_check_id = self.root.after(600, lambda: self.answer_new_questions(row))
        self.scroll_to_bottom()

    def add_russian(self, text):
        if self.is_transcribing_file or self.settings["transcript_mode"] == "fast":
            self.add_russian_fast(text)
            return
        if self.current_row is None:
            if self.rows and not self.rows[-1].russian:
                self.current_row = self.rows[-1]
                self.current_row.set_finalized(False)
            else:
                self.current_row = self._new_row()
        if self.current_row.finalized and not self.current_row.russian:
            self.current_row.set_finalized(False)
        elif self.current_row.finalized:
            self.current_row = self._new_row()
        row = self.current_row
        row.set_russian(merge_text(row.russian, text))
        row.set_finalized(False)
        self.check_keyword_mention(row, text)
        self.schedule_turn_finalize(row)
        self.scroll_to_bottom()

    def add_english_fast(self, text):
        if self.current_row is None or self.current_row.russian:
            self.current_row = self._new_row()
        row = self.current_row
        row.set_english(merge_text(row.english, text))
        row.set_finalized(False)
        self.check_keyword_mention(row, text)
        self.scroll_to_bottom()

    def add_russian_fast(self, text):
        if self.current_row is None:
            self.current_row = self._new_row()
        row = self.current_row
        row.set_russian(merge_text(row.russian, text))
        row.set_finalized(True)
        self.check_keyword_mention(row, text)
        self.current_row = None
        # строка закрыта сразу (аудиофайл или быстрый режим): ответ запрашиваем здесь же,
        # иначе в этих режимах вопросы остаются без ответа
        self.schedule_answer(row)
        self.scroll_to_bottom()
        self.save_transcript()

    def schedule_turn_finalize(self, row):
        if row.finalize_after_id:
            self.root.after_cancel(row.finalize_after_id)
        row.finalize_after_id = self.root.after(
            TURN_FINALIZE_MS,
            lambda: self.finalize_turn(row),
        )

    def finalize_turn(self, row):
        row.finalize_after_id = None
        if row not in self.rows or not row.frame.winfo_exists():
            return
        if not row.english.strip() and not row.russian.strip():
            return
        row.set_finalized(True)
        if self.current_row is row:
            self.current_row = None
        self.schedule_answer(row)
        self.save_transcript()

    def schedule_answer(self, row):
        if not self.settings["answer_enabled"]:
            return
        if row.answer_after_id:
            self.root.after_cancel(row.answer_after_id)
        row.answer_after_id = self.root.after(250, lambda: self.request_answer(row))

    def request_answer(self, row):
        row.answer_after_id = None
        if row not in self.rows or not row.frame.winfo_exists():
            return
        if not self.settings["answer_enabled"]:
            return
        if self.settings.get("answer_mode") == "prepared":
            self.answer_new_questions(row, final=True)
            return
        if not looks_like_question(row.english, row.russian):
            return

        question_key = f"{row.english.strip()}\n{row.russian.strip()}"
        if row.answer_requested_text == question_key:
            return
        row.answer_requested_text = question_key
        row.set_answer_part("", "Thinking...")
        self.scroll_to_bottom()

        settings = self.settings.copy()
        recent_context = self.recent_context(row)
        thread = threading.Thread(
            target=self._answer_worker,
            args=(row, row.english, row.russian, recent_context, settings),
            daemon=True,
        )
        thread.start()

    def answer_new_questions(self, row, final=False):
        """Каждый законченный вопрос реплики получает свой ответ, не дожидаясь паузы в речи."""
        row.question_check_id = None
        if row not in self.rows or not self.settings["answer_enabled"]:
            return
        sentences = split_sentences(row.english)
        questions = [sentence for sentence in sentences if sentence.endswith("?")]
        if not questions and final and sentences and looks_like_question(row.english, row.russian):
            # знак вопроса есть только в переводе или вопрос без знака: берём фразу с тем же местом
            russian = split_sentences(row.russian)
            asked = [i for i, sentence in enumerate(russian) if sentence.endswith("?")]
            index = map_sentence_index(asked[-1], len(russian), len(sentences)) if asked else len(sentences) - 1
            questions = [sentences[index]]
        for question in [q for q in questions if q not in row.asked][-3:]:
            self.answer_piece(row, question)

    def context_before(self, row, sentence):
        """Что сказано перед коротким вопросом: "Only the REST ones?" уточняет предыдущий вопрос."""
        if word_count(sentence) > 6:
            return None
        sentences = split_sentences(row.english)
        if sentence in sentences:
            index = len(sentences) - 1 - sentences[::-1].index(sentence)
            if index > 0:
                return {"text": sentences[index - 1], "row": row, "key": sentences[index - 1]}
        if row not in self.rows:
            return None
        position = self.rows.index(row)
        if position == 0:
            return None
        previous = self.rows[position - 1]
        if not previous.english.strip() or row.created_at - previous.created_at > 60:
            return None
        previous_sentences = split_sentences(previous.english)
        questions = [q for q in previous_sentences if q.endswith("?")]
        key = questions[-1] if questions else ""
        text = key or (previous_sentences[-1] if previous_sentences else previous.english.strip())
        return {"text": text, "row": previous, "key": key}

    def answer_piece(self, row, sentence, forced=False):
        """Ответ на одну фразу: сам по знаку вопроса или по двойному клику (forced)."""
        if row not in self.rows or not sentence.strip():
            return
        if not self.settings["api_key"]:
            self.set_status("No API key", ERROR)
            return
        if sentence in row.asked and not forced:
            return
        row.asked.add(sentence)
        settings = self.settings.copy()
        context = self.context_before(row, sentence)
        if settings.get("answer_mode") == "prepared":
            row.set_answer_part(sentence, "Ищу готовый ответ…")
            target, args = self._prepared_worker, (row, sentence, settings, context)
        else:
            row.set_answer_part(sentence, "Thinking...")
            recent = self.recent_context(row)
            if context:
                recent = f"{recent}\n{context['text']}".strip()
            target, args = self._answer_worker, (row, sentence, "", recent, settings, sentence)
        threading.Thread(target=target, args=args, daemon=True).start()
        if row is self.rows[-1]:
            self.scroll_to_bottom()

    def _prepared_worker(self, row, query, settings, context=None):
        """Готовый ответ слово в слово и вопрос из базы, к которому он привязан, чтобы было видно, что читать."""
        threshold = float(settings.get("prepared_min_similarity", 0.8))
        min_gap = float(settings.get("prepared_min_gap", 0.004))
        query = query.strip()
        follow_up = False
        try:
            lookup = lambda text: find_prepared_answer(
                text, api_key=settings["api_key"], embedding_model=settings["embedding_model"]
            )
            results = lookup(query)
            if context and results and not prepared_is_confident(results, threshold, min_gap, settings["embedding_model"]):
                merged = lookup(f"{context['text']} {query}")
                if prepared_is_confident(merged, threshold, min_gap, settings["embedding_model"]):
                    results, follow_up = merged, True
        except Exception as exc:
            self.events.put(("answer_error", (row, f"Prepared answer error: {exc}", query)))
            return
        compose = None
        if results is None:
            text = (
                f"В базе «{current_profile()}» нет готовых ответов.\n"
                "Добавь файл с блоками Question: / Prepared answer: или включи AI."
            )
        elif prepared_is_confident(results, threshold, min_gap, settings["embedding_model"]):
            best = results[0]
            row.part_questions[query] = best["question"]
            method = best.get("method", settings["embedding_model"])
            if method == "keywords":
                found = (f"≈ вопрос в базе: {best['question']}  ·  поиск по словам (у Google кончился лимит), "
                         "проверь, тот ли вопрос")
            elif method != settings["embedding_model"]:
                found = f"✓ вопрос в базе: {best['question']}  ·  {best['score']:.3f}  ·  запасная модель {method}"
            else:
                found = f"✓ вопрос в базе: {best['question']}  ·  {best['score']:.3f}"
            previous_match = context["row"].part_questions.get(context["key"]) if follow_up else None
            if follow_up and previous_match == best["question"]:
                text = f"↑ Уточнение к вопросу выше, ответ тот же.\n\n{found}"
            else:
                if follow_up:
                    found += "  ·  вместе с вопросом выше"
                english, russian = best["answer"], best.get("answer_ru", "")
                compose = lambda ru: f"ЧИТАЙ:\n{english}\n\n{ru}{found}"
        else:
            short = len(re.findall(r"\w+", query)) <= 6
            head = "КОРОТКИЙ ВОПРОС, готового ответа нет. Ответь сам или скажи:" if short else "НЕТ ГОТОВОГО ОТВЕТА. Скажи:"
            english = prepared_fallback() or "I do not have the exact answer right now. I will send it to you in writing today."
            russian = prepared_fallback("answer_ru")
            note = ""
            if results and results[0].get("method") == "keywords":
                first = results[0]
                note = f"✗ ближайший в базе (поиск по словам): {first['question']}  ·  {first['score']:.1f}, не подходит"
            elif results:
                first = results[0]
                if first["score"] >= threshold and len(results) > 1:
                    note = (f"✗ не опознан: «{first['question']}» и «{results[1]['question']}» "
                            f"почти поровну ({first['score']:.3f} / {results[1]['score']:.3f})")
                else:
                    note = f"✗ ближайший в базе: {first['question']}  ·  {first['score']:.3f}, не подходит"
            compose = lambda ru: f"{head}\n{english}\n\n{ru}{note}".rstrip()
        if compose is None:
            self.events.put(("answer", (row, text, query)))
            return
        if not settings.get("answer_ru", True):
            self.events.put(("answer", (row, compose(""), query)))
            return
        if russian:
            self.events.put(("answer", (row, compose(f"RU: {russian}\n\n"), query)))
            return
        # перевода в базе нет: английский сразу, русский через пару секунд, и в базу на будущее
        self.events.put(("answer", (row, compose("RU: перевожу…\n\n"), query)))
        try:
            russian = translate_texts(settings["api_key"], [english])[0]
            save_answer_translations({english: russian})
        except Exception as exc:
            russian = f"(перевод не получился: {exc})"
        self.events.put(("answer", (row, compose(f"RU: {russian}\n\n"), query)))

    def _answer_worker(self, row, english_text, russian_text, recent_context, settings, key=""):
        rag_context = ""
        rag_note = "RAG off"
        if settings["rag_enabled"]:
            try:
                rag_context, sources = retrieve_context(
                    f"{english_text}\n{russian_text}\n{recent_context}",
                    api_key=settings["api_key"],
                    embedding_model=settings["embedding_model"],
                    limit=settings["rag_top_k"],
                    min_similarity=settings["rag_min_similarity"],
                )
            except Exception as exc:
                self.events.put(("answer_error", (row, f"RAG retrieval error: {exc}", key)))
                return
            if sources:
                best = sources[0]
                where = best.get("question") or f"{best.get('source_name', 'knowledge')} #{best.get('index', 0) + 1}"
                rag_note = f"RAG used: {where}, score {best.get('score', 0):.3f}"
            else:
                rag_note = f"RAG skipped: no chunk >= {settings['rag_min_similarity']:.2f}"
        try:
            answer = generate_answer(
                api_key=settings["api_key"],
                model=settings["answer_model"],
                english_text=english_text,
                russian_text=russian_text,
                recent_context=recent_context,
                rag_context=rag_context,
                custom_prompt=settings.get("answer_prompt", DEFAULT_SETTINGS["answer_prompt"]),
                answer_language=settings["answer_language"],
            )
            final_answer = answer or "No answer."
            if rag_note:
                final_answer = f"{rag_note}\n\n{final_answer}"
            self.events.put(("answer", (row, final_answer, key)))
            # ответ не по-русски: перевод отдельной строкой через пару секунд
            if answer and settings.get("answer_ru", True) and not re.search(r"[А-Яа-яЁё]", answer):
                try:
                    russian = translate_texts(settings["api_key"], [answer])[0]
                except Exception as exc:
                    russian = f"(перевод не получился: {exc})"
                self.events.put(("answer", (row, f"{final_answer}\n\nRU: {russian}", key)))
        except Exception as exc:
            self.events.put(("answer_error", (row, str(exc), key)))

    def recent_context(self, current_row):
        context_rows = []
        source_short = self.source_language()["short"]
        target_short = self.target_language()["short"]
        for row in self.rows:
            if row is current_row:
                break
            if not row.finalized:
                continue
            english = row.english.strip()
            russian = row.russian.strip()
            if english or russian:
                context_rows.append(f"{source_short}: {english}\n{target_short}: {russian}")
        return "\n\n".join(context_rows[-5:])

    def apply_answer(self, row, text, key=""):
        if row not in self.rows or not row.frame.winfo_exists():
            return
        row.set_answer_part(key, text)
        if row is self.rows[-1]:
            self.scroll_to_bottom()
        self.save_transcript()

    def _new_row(self):
        if self.empty_label.winfo_ismapped():
            self.empty_label.pack_forget()
        timestamp = time.strftime("%H:%M")
        row = TranscriptRow(
            self.rows_frame,
            timestamp,
            self.source_language(),
            self.target_language(),
            app=self,
        )
        row.frame.pack(fill="x", expand=True)
        self.bind_transcript_scroll(row.frame)
        row.set_wraplength(self.canvas.winfo_width())
        self.rows.append(row)
        return row

    def scroll_to_bottom(self, force=False):
        if force:
            self.follow_bottom = True
        if self.follow_bottom:
            self.root.after_idle(lambda: self.canvas.yview_moveto(1))

    def _update_follow(self):
        follow = self.canvas.yview()[1] >= 0.995
        if follow != self.follow_bottom:
            self.follow_bottom = follow
            self.set_status("Following" if follow else "Scroll paused", RU if follow else WARN)

    def _on_scrollbar(self, *args):
        self.canvas.yview(*args)
        self.root.after_idle(self._update_follow)

    def tick(self):
        if self.started_at:
            elapsed = int(time.time() - self.started_at)
            minutes, seconds = divmod(elapsed, 60)
            self.timer_label.configure(text=f"{minutes:02d}:{seconds:02d}")
        else:
            self.timer_label.configure(text="00:00")
        self.root.after(400, self.tick)

    def _on_rows_configure(self, _event):
        box = self.canvas.bbox("all")
        old_height = self.scroll_height
        top = self.canvas.yview()[0] * old_height if old_height else 0
        self.canvas.configure(scrollregion=box)
        self.scroll_height = (box[3] - box[1]) if box else 0
        if not self.follow_bottom and old_height and self.scroll_height:
            self.canvas.yview_moveto(top / self.scroll_height)

    def _on_canvas_configure(self, event):
        self.canvas.itemconfigure(self.canvas_window, width=event.width)
        for row in self.rows:
            row.set_wraplength(event.width)

    def bind_transcript_scroll(self, widget):
        widget.bind("<Enter>", self._enable_transcript_scroll)
        widget.bind("<Leave>", self._disable_transcript_scroll)
        widget.bind("<MouseWheel>", self._on_mousewheel)
        widget.bind("<Button-4>", self._on_mousewheel)
        widget.bind("<Button-5>", self._on_mousewheel)
        for child in widget.winfo_children():
            self.bind_transcript_scroll(child)

    def _enable_transcript_scroll(self, _event=None):
        self.transcript_scroll_active = True

    def _disable_transcript_scroll(self, _event=None):
        self.transcript_scroll_active = False

    def _on_global_mousewheel(self, event):
        if self.transcript_scroll_active:
            return self._on_mousewheel(event)
        return None

    def _on_mousewheel(self, event):
        if event.num == 4:
            units = -3
        elif event.num == 5:
            units = 3
        else:
            delta = getattr(event, "delta", 0)
            if delta == 0:
                return "break"
            units = -1 * int(delta / abs(delta)) * max(1, min(6, abs(delta) // 30))
        self.canvas.yview_scroll(units, "units")
        self.root.after_idle(self._update_follow)
        return "break"

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    load_local_env()
    GemTranslateApp().run()
