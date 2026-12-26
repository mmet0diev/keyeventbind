import json
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, simpledialog

import keyboard
import pyautogui

import sys
from pathlib import Path

def resource_path(rel: str) -> str:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return str(base / rel)

pyautogui.FAILSAFE = True
BINDS_FILE = Path("binds.json")


class CompactSequencerApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        
        ico = resource_path("keybind_icon.ico")
        if Path(ico).exists():
            try:
                root.iconbitmap(ico)
            except Exception:
                pass
        
        self.root.title("Binds Sequencer")
        self.root.geometry("410x295")

        self.bindings: dict[str, dict] = {}
        self.running_keys: set[str] = set()
        self.lock = threading.Lock()
        self.listening = False

        # Top row: file reload & manual test run
        top = tk.Frame(root, padx=6, pady=5)
        top.pack(fill=tk.X)
        tk.Button(top, text="Reload", command=self.load_list).pack(side=tk.LEFT)
        tk.Button(top, text="Run", command=self.run_selected_async).pack(side=tk.RIGHT)

        # Transport bar: Start (listen), End (stop listening), Add, Remove
        bar = tk.Frame(root, padx=6, pady=2)
        bar.pack(fill=tk.X)

        self.start_btn = tk.Button(bar, text="▶ Start", command=self.start_listening)
        self.start_btn.pack(side=tk.LEFT)

        self.end_btn = tk.Button(
            bar, text="■ Stop", command=self.stop_listening, state=tk.DISABLED
        )
        self.end_btn.pack(side=tk.LEFT, padx=(4, 0))

        self.add_btn = tk.Button(bar, text="+ Add", command=self.add_binding)
        self.add_btn.pack(side=tk.LEFT, padx=(12, 0))

        self.remove_btn = tk.Button(bar, text="− Remove", command=self.remove_binding)
        self.remove_btn.pack(side=tk.LEFT, padx=(4, 0))

        # Bindings list
        self.listbox = tk.Listbox(root, font=("Consolas", 10))
        self.listbox.pack(fill=tk.BOTH, expand=True, padx=6, pady=(4, 0))
        self.listbox.bind("<Double-Button-1>", lambda _e: self.run_selected_async())

        # Single-line status
        self.status_var = tk.StringVar(value="STOPPED")
        tk.Label(root, textvariable=self.status_var, anchor="w", padx=6, pady=4).pack(fill=tk.X)

        self.load_list()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

    def set_status(self, text: str):
        self.root.after(0, lambda: self.status_var.set(text))

    def _read_binds_file(self) -> dict:
        if not BINDS_FILE.exists():
            sample = {
                "6": [
                    {"type": "key", "value": "up", "delay": 0.04},
                    {"type": "key", "value": "4", "delay": 0.04},
                    {"type": "key", "value": "down", "delay": 0.02},
                ],
                "7": [
                    {"type": "key", "value": "up", "delay": 0.04},
                    {"type": "key", "value": "5", "delay": 0.04},
                    {"type": "key", "value": "down", "delay": 0.02},
                ]
            }
            BINDS_FILE.write_text(json.dumps(sample, indent=2), encoding="utf-8")
        data = json.loads(BINDS_FILE.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("binds.json top-level value must be an object.")
        return data

    def _write_binds_file(self, data: dict):
        BINDS_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")

    def _clear_hooks(self):
        for entry in self.bindings.values():
            hook = entry.get("hook")
            if hook is not None:
                try:
                    keyboard.remove_hotkey(hook)
                except Exception:
                    pass
                entry["hook"] = None

    def _register_hooks(self):
        self._clear_hooks()
        for hk, entry in self.bindings.items():
            hook = keyboard.add_hotkey(
                hk,
                lambda key=hk: self.run_hotkey_async(key),
                suppress=True,
            )
            entry["hook"] = hook

    def load_list(self, select_key: str | None = None):
        try:
            raw = self._read_binds_file()
        except Exception as exc:
            messagebox.showerror("binds.json error", str(exc))
            self.set_status("STOPPED | binds.json error")
            return

        was_listening = self.listening
        if was_listening:
            self._clear_hooks()

        self.bindings = {
            str(hk).strip().lower(): {"hook": None, "events": events}
            for hk, events in raw.items()
            if isinstance(events, list)
        }

        if was_listening:
            try:
                self._register_hooks()
            except Exception as exc:
                self.listening = False
                self.start_btn.config(state=tk.NORMAL)
                self.end_btn.config(state=tk.DISABLED)
                messagebox.showerror("Hook error", str(exc))

        keys = sorted(self.bindings.keys())
        self.listbox.delete(0, tk.END)
        for hk in keys:
            self.listbox.insert(tk.END, f"{hk}  ({len(self.bindings[hk]['events'])} steps)")

        if keys:
            idx = keys.index(select_key) if select_key in keys else 0
            self.listbox.selection_set(idx)
            self.listbox.see(idx)

        mode = "LISTENING" if self.listening else "STOPPED"
        self.set_status(f"{mode} | {len(keys)} binds")

    def start_listening(self):
        if self.listening:
            return
        try:
            self._register_hooks()
        except Exception as exc:
            self._clear_hooks()
            messagebox.showerror("Hook error", str(exc))
            return

        self.listening = True
        self.start_btn.config(state=tk.DISABLED)
        self.end_btn.config(state=tk.NORMAL)
        self.set_status(f"LISTENING | {len(self.bindings)} binds")

    def stop_listening(self):
        self._clear_hooks()
        self.listening = False
        self.start_btn.config(state=tk.NORMAL)
        self.end_btn.config(state=tk.DISABLED)
        self.set_status(f"STOPPED | {len(self.bindings)} binds")

    def selected_hotkey(self) -> str | None:
        sel = self.listbox.curselection()
        if not sel:
            return None
        keys = sorted(self.bindings.keys())
        return keys[sel[0]]

    def add_binding(self):
        hk = simpledialog.askstring("Add Bind", "Hotkey (e.g. 6, 7, f8):", parent=self.root)
        if not hk:
            return
        key = hk.strip().lower()
        try:
            data = self._read_binds_file()
            if key in data:
                messagebox.showwarning("Exists", f"'{key}' is already in binds.json.")
                return
            data[key] = [{"type": "key", "value": "", "delay": 0.04}]
            self._write_binds_file(data)
        except Exception as exc:
            messagebox.showerror("Save failed", str(exc))
            return
        self.load_list(select_key=key)

    def remove_binding(self):
        key = self.selected_hotkey()
        if not key:
            return
        try:
            data = self._read_binds_file()
            matched = [k for k in data if str(k).strip().lower() == key]
            for k in matched:
                del data[k]
            self._write_binds_file(data)
        except Exception as exc:
            messagebox.showerror("Save failed", str(exc))
            return
        self.load_list()

    def run_selected_async(self):
        hk = self.selected_hotkey()
        if hk:
            self.run_hotkey_async(hk, require_listening=False)

    def run_hotkey_async(self, hotkey: str, require_listening: bool = True):
        if require_listening and not self.listening:
            return
        entry = self.bindings.get(hotkey)
        if not entry:
            return
        with self.lock:
            if hotkey in self.running_keys:
                return
            self.running_keys.add(hotkey)
        threading.Thread(
            target=self._execute, args=(hotkey, list(entry["events"])), daemon=True
        ).start()

    def _execute(self, label: str, events: list[dict]):
        self.set_status(f"Running [{label}]...")
        try:
            for ev in events:
                kind = ev.get("type")
                delay = float(ev.get("delay", 0.0))

                if kind == "sleep":
                    time.sleep(float(ev.get("seconds", 0.1)))
                elif kind == "key":
                    pyautogui.press(str(ev["value"]))
                elif kind == "key_down":
                    pyautogui.keyDown(str(ev["value"]))
                elif kind == "key_up":
                    pyautogui.keyUp(str(ev["value"]))
                elif kind == "click":
                    btn = ev.get("button", "left")
                    x, y = ev.get("x"), ev.get("y")
                    if x is not None and y is not None:
                        pyautogui.click(x=int(x), y=int(y), button=btn)
                    else:
                        pyautogui.click(button=btn)
                elif kind == "move":
                    pyautogui.moveTo(
                        x=int(ev["x"]),
                        y=int(ev["y"]),
                        duration=float(ev.get("duration", 0.0)),
                    )
                else:
                    raise ValueError(f"Unknown event type: {kind}")

                if delay > 0:
                    time.sleep(delay)

            mode = "LISTENING" if self.listening else "STOPPED"
            self.set_status(f"{mode} | Done [{label}]")
        except Exception as exc:
            self.set_status(f"Error [{label}]: {exc}")
        finally:
            with self.lock:
                self.running_keys.discard(label)

    def on_close(self):
        self._clear_hooks()
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    CompactSequencerApp(root)
    root.mainloop()
