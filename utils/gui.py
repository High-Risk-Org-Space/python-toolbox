import customtkinter as ctk
import os
import threading
import subprocess
import sys
from tkinter import filedialog, messagebox, Menu, Toplevel, Label, LEFT, SOLID
from utils import global_variables as gv
from file_manipulation.hash_manipulation import add_random_hash, restore_file_names
from standalone.image_processor import process_images
from utils.media_converter import batch_convert
from utils.file_copier import copy_files_flatten, copy_files_preserve_structure, copy_structure_only, copy_files_by_filter
from utils.media_trimmer import trim_media, batch_trim
from utils.directory_flattener import flatten_directory
from utils.file_operations import rename_pattern, remove_files_by_pattern, calculate_checksum, verify_checksum
from utils.security_scanner import scan_directory
from utils.file_unlocker import unlock_files
from utils.tool_state import ToolStateManager
from utils.tool_registry import TOOL_REGISTRY
from utils.duplicate_finder import clean_duplicates
from utils.archive_creator import create_archive
from utils.checksum_verifier import compute_checksums, verify_checksum as verify_file_checksum
from utils.metadata_stripper import inspect_metadata, batch_strip_metadata
from utils.subtitle_audio_tool import convert_lrc_file, batch_lrc_convert, extract_audio, mux_subtitle
from utils.format_converter import convert_structured_text, transform_encoding, regex_preview_replace
from utils.connection_monitor import monitor_connection
from utils.list_diff import compare_file_sets
from utils.reminder_timer import DEFAULT_PRESETS, run_reminder_loop
from utils.api_key_generator import DEFAULT_KEY_BYTES, generate_api_key
from utils.key_pair_generator import (
    ALGORITHMS as KEY_ALGORITHMS,
    DEFAULT_ALGORITHM as DEFAULT_KEY_ALGORITHM,
    PRIVATE_FORMATS as KEY_PRIVATE_FORMATS,
    generate_key_pair,
    public_key_fingerprint,
    save_key_pair,
)
from standalone.permutation import generate_permutations, scramble_input_string
from automation.chrome_spreadsheet_autofilling import run_automation
from automation.site_crawler import SiteCrawler, run_site_crawler
from automation.sitemap_image_downloader import (
    ImageQualityAnalyzer,
    SitemapImageDownloader,
    run_sitemap_image_downloader,
)
from utils.formatter import PathFormatter, URLFormatter
from utils.path_utils import open_in_file_explorer
from core.patterns import run_batch_operation, CombineYAMLStrategy
import logging
from utils.logger import GuiLogHandler, log_execution
import ast
import asyncio
import inspect
import importlib.util
from core.workflow import Workflow, WorkflowEngine
from core.media import MediaProcessor
from core.filesystem import FileSystemManager, FileNamingManager
from core.unlocker import FileUnlocker
from core.wp_autoguard.config import WPAutoGuardConfig
from core.wp_autoguard.orchestrator import Orchestrator


class ToolTip:
    def __init__(self, widget, text, delay=500):
        self.widget = widget
        self.text = text
        self.tip_window = None
        self.delay = delay
        self.scheduled = None
        
        # Bind to widget and all its children (important for CustomTkinter)
        self._bind_widget(widget)
    
    def _bind_widget(self, widget):
        """Recursively bind to widget and all children for CustomTkinter compatibility"""
        widget.bind("<Enter>", self.schedule_tip, add="+")
        widget.bind("<Leave>", self.hide_tip, add="+")
        
        # Bind to all children (CustomTkinter widgets have internal frames/canvases)
        for child in widget.winfo_children():
            self._bind_widget(child)
    
    def schedule_tip(self, event=None):
        """Schedule tooltip to show after delay"""
        self.cancel_scheduled()
        self.scheduled = self.widget.after(self.delay, self.show_tip)
    
    def cancel_scheduled(self):
        """Cancel scheduled tooltip"""
        if self.scheduled:
            self.widget.after_cancel(self.scheduled)
            self.scheduled = None
    
    def show_tip(self, event=None):
        if self.tip_window or not self.text:
            return
        
        # Get widget position and size
        try:
            x = self.widget.winfo_rootx() + self.widget.winfo_width() // 2
            y = self.widget.winfo_rooty() + self.widget.winfo_height() + 5
        except:
            return  # Widget might not be visible yet
        
        self.tip_window = Toplevel(self.widget)
        self.tip_window.wm_overrideredirect(True)
        self.tip_window.wm_geometry(f"+{x}+{y}")
        
        label = Label(self.tip_window, text=self.text, justify=LEFT,
                      background="#ffffe0", relief=SOLID, borderwidth=1,
                      font=("tahoma", "8", "normal"))
        label.pack(ipadx=1)

    def hide_tip(self, event=None):
        self.cancel_scheduled()
        if self.tip_window:
            self.tip_window.destroy()
            self.tip_window = None

class MenuStatusHelper:
    """Helper to show menu item descriptions in the status bar"""
    def __init__(self, menu, status_callback):
        self.menu = menu
        self.status_callback = status_callback
        self.descriptions = {}
        self.original_status = "Ready"
        self.polling = False
        self.poll_id = None
        self.last_active = None

    def add_description(self, label, description):
        """Add a description for a menu item label"""
        self.descriptions[label] = description

    def setup_postcommand(self):
        """Setup the menu to track hover state"""
        def on_menu_opened():
            # Start polling when menu opens
            self.menu.bind("<<MenuSelect>>", self.on_menu_select, add="+")
            self.start_polling()
            
        self.menu.config(postcommand=on_menu_opened)

    def on_menu_select(self, event=None):
        """Handle menu select event"""
        self.check_active_item()

    def check_active_item(self):
        """Check and update status for active menu item"""
        try:
            # Try multiple methods to get active item
            active_index = None
            
            # Method 1: Try "active"
            try:
                active_index = self.menu.index("active")
            except:
                pass
            
            # Method 2: Try "@pointer" if available
            if active_index is None:
                try:
                    x = self.menu.winfo_pointerx() - self.menu.winfo_rootx()
                    y = self.menu.winfo_pointery() - self.menu.winfo_rooty()
                    active_index = self.menu.index(f"@{y}")
                except:
                    pass
            
            if active_index is not None and active_index != self.last_active:
                self.last_active = active_index
                try:
                    label = self.menu.entrycget(active_index, "label")
                    description = self.descriptions.get(label)
                    if description:
                        self.status_callback(description)
                    else:
                        self.status_callback(self.original_status)
                except:
                    pass
        except:
            pass

    def start_polling(self):
        """Start polling for active menu item"""
        self.polling = True
        self.poll_active_item()

    def poll_active_item(self):
        """Poll to check which menu item is currently active (hovered)"""
        if not self.polling:
            return
        
        self.check_active_item()
        
        # Continue polling while menu is open
        if self.polling:
            self.poll_id = self.menu.after(100, self.poll_active_item)

    def stop_polling(self):
        """Stop polling and restore status"""
        self.polling = False
        if self.poll_id:
            self.menu.after_cancel(self.poll_id)
            self.poll_id = None
        self.last_active = None
        
        # Unbind MenuSelect
        try:
            self.menu.unbind("<<MenuSelect>>")
        except:
            pass
        
        self.restore_status()

    def restore_status(self):
        """Restore original status"""
        self.status_callback(self.original_status)

_CURATED_TOOL_FILES = [
    os.path.join("file_manipulation", "hash_manipulation.py"),
    os.path.join("standalone", "image_processor.py"),
    os.path.join("standalone", "permutation.py"),
    os.path.join("standalone", "string_to_sum.py"),
    os.path.join("standalone", "combine_yml_files.py"),
    os.path.join("utils", "file_unlocker.py"),
    os.path.join("utils", "file_copier.py"),
    os.path.join("utils", "directory_flattener.py"),
    os.path.join("utils", "file_operations.py"),
    os.path.join("utils", "media_converter.py"),
    os.path.join("utils", "media_trimmer.py"),
    os.path.join("utils", "security_scanner.py"),
    os.path.join("automation", "chrome_spreadsheet_autofilling.py"),
]


def get_functions():
    """
    Collects curated and explicitly registered toolbox utilities, extracting
    their primary function signatures and descriptions for GUI rendering.
    """
    python_files = []
    for rel_path in _CURATED_TOOL_FILES:
        abs_path = os.path.join(gv.ROOT_DIR, rel_path)
        if os.path.isfile(abs_path):
            python_files.append(abs_path)

    functions = []
    seen_names = set()
    for file_path in python_files:
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                tree = ast.parse(f.read(), filename=file_path)
                docstring = ast.get_docstring(tree)
                description = docstring.strip().split('\n')[0] if docstring else "No description available."
                module_name = os.path.basename(file_path).replace('.py', '')

                spec = importlib.util.spec_from_file_location(module_name, file_path)
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)

                all_funcs = [
                    (name, obj) for name, obj in inspect.getmembers(module, inspect.isfunction)
                    if not name.startswith('_') and obj.__module__ == module_name
                ]

                if not all_funcs:
                    continue

                def score_func(item):
                    name, _ = item
                    if name.lower() == module_name.lower(): return 0
                    if name.lower() in module_name.lower() or module_name.lower() in name.lower(): return 1
                    if name.startswith(('run_', 'calculate_', 'process_', 'translate_')): return 2
                    return 3

                all_funcs.sort(key=score_func)
                best_name, best_func = all_funcs[0]

                functions.append({
                    "file_path": file_path,
                    "function_name": module_name,
                    "main_function": best_func,
                    "function_obj_name": best_name,
                    "parameters": inspect.signature(best_func).parameters,
                    "description": description
                })
                seen_names.add(module_name)
        except Exception as e:
            logging.error(f"Error parsing/importing {file_path}: {e}")

    # Include explicitly @register_tool decorated utilities
    for reg_name, tool_spec in TOOL_REGISTRY.items():
        if reg_name in seen_names or tool_spec.main_function is None:
            continue
        functions.append({
            "file_path": tool_spec.file_path,
            "function_name": tool_spec.name,
            "main_function": tool_spec.main_function,
            "function_obj_name": tool_spec.function_obj_name,
            "parameters": inspect.signature(tool_spec.main_function).parameters,
            "description": tool_spec.description,
            "category": tool_spec.category,
            "label": tool_spec.label,
        })
        seen_names.add(reg_name)

    # Built-in frames without a standalone module-level function signature
    if "workflow_manager" not in seen_names:
        functions.append({
            "file_path": os.path.join(gv.ROOT_DIR, "core", "workflow.py"),
            "function_name": "workflow_manager",
            "main_function": None,
            "function_obj_name": "WorkflowManagerFrame",
            "parameters": {},
            "description": "Build, save, and run multi-step file and media workflows.",
            "category": "Workflow",
            "label": "Workflow Manager",
        })
    if "WP_AutoGuard" not in seen_names:
        functions.append({
            "file_path": os.path.join(gv.ROOT_DIR, "standalone", "WP_AutoGuard.py"),
            "function_name": "WP_AutoGuard",
            "main_function": None,
            "function_obj_name": "WPAutoGuardFrame",
            "parameters": {},
            "description": "Automated WordPress updates with visual regression testing.",
            "category": "Automation",
            "label": "WP AutoGuard",
        })

    return functions

class BaseFrame(ctk.CTkFrame):
    def __init__(self, parent):
        super().__init__(parent)
        self.parent = parent
        self.cancel_event = threading.Event()
        self._progress_bar = None
        self._cancel_button = None

    @staticmethod
    def _clean_dropped_path(raw: str) -> str:
        text = (raw or "").strip()
        if text.startswith("{") and text.endswith("}"):
            text = text[1:-1]
        if (text.startswith('"') and text.endswith('"')) or (text.startswith("'") and text.endswith("'")):
            text = text[1:-1]
        return text.strip()

    def enable_path_drop(self, entry):
        """Enable path sanitization on paste and OS drag-and-drop if tkinterdnd2 is present."""
        def _sanitize(_event=None):
            cleaned = self._clean_dropped_path(entry.get())
            if cleaned != entry.get():
                entry.delete(0, "end")
                entry.insert(0, cleaned)

        entry.bind("<FocusOut>", _sanitize, add="+")
        if hasattr(entry, "drop_target_register") and hasattr(entry, "dnd_bind"):
            try:
                entry.drop_target_register("DND_Files")
                entry.dnd_bind(
                    "<<Drop>>",
                    lambda e: (
                        entry.delete(0, "end"),
                        entry.insert(0, self._clean_dropped_path(getattr(e, "data", ""))),
                    ),
                )
            except Exception:
                pass
        return entry

    def attach_progress_controls(self, container=None):
        """Create a shared progress bar + Cancel button row."""
        host = container or self
        row = ctk.CTkFrame(host, fg_color="transparent")
        row.pack(fill="x", padx=20, pady=(4, 6))
        self._progress_bar = ctk.CTkProgressBar(row, progress_color="#99aebb")
        self._progress_bar.set(0.0)
        self._progress_bar.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self._cancel_button = ctk.CTkButton(
            row,
            text="Cancel",
            width=90,
            height=28,
            font=("Roboto", 14),
            fg_color=("#c95a5a", "#8c3b3b"),
            hover_color=("#b04848", "#a14646"),
            command=self.cancel_task,
            state="disabled",
        )
        self._cancel_button.pack(side="right")
        return self._progress_bar, self._cancel_button

    def update_progress(self, current: int, total: int, message: str = ""):
        """Thread-safe progress bar + status update."""
        ratio = min(1.0, max(0.0, float(current) / max(1, total)))

        def _apply():
            if self._progress_bar is not None:
                self._progress_bar.set(ratio)
            if message and hasattr(self.parent, "update_status"):
                self.parent.update_status(message)

        self.after(0, _apply)

    def cancel_task(self):
        """Signal any running background task to stop cooperatively."""
        self.cancel_event.set()
        if hasattr(self.parent, "update_status"):
            self.parent.update_status("Cancelling...")

    def browse_directory(self, entry):
        path = filedialog.askdirectory()
        if path:
            entry.delete(0, "end")
            entry.insert(0, path)

    def browse_file(self, entry):
        path = filedialog.askopenfilename()
        if path:
            entry.delete(0, "end")
            entry.insert(0, path)

    def handle_error(self, e):
        # 📡 Trace: Log the full exception traceback for debugging.
        # This ensures that unexpected errors are captured with their full
        # context, making it easier to diagnose issues from logs without
        # relying solely on the user-facing error message.
        logging.exception("An unhandled exception occurred in a frame action.")
        # 🛡️ Aegis: messagebox.showerror is not thread-safe and can cause
        # hangs or crashes when called from a background thread.
        self.after(0, lambda: self._show_error_safe(str(e)))

    def _show_error_safe(self, message):
        messagebox.showerror("Error", message)
        self.parent.update_status("Error")

    _SENSITIVE_STATE_HINTS = ("password", "secret", "token", "pass_entry", "pw_textbox")
    _OUTPUT_STATE_HINTS = ("results_", "log_", "progress_")

    def _is_persistable_attr(self, attr_name: str) -> bool:
        lower = attr_name.lower()
        if attr_name.startswith("_"):
            return False
        if any(h in lower for h in self._SENSITIVE_STATE_HINTS):
            return False
        if any(h in lower for h in self._OUTPUT_STATE_HINTS):
            return False
        return True

    def get_state(self) -> dict:
        """Collect persistable widget values from this frame."""
        state = {}
        for attr_name, obj in vars(self).items():
            if not self._is_persistable_attr(attr_name):
                continue
            if isinstance(obj, ctk.CTkEntry):
                state[attr_name] = obj.get()
            elif isinstance(obj, (ctk.BooleanVar, ctk.StringVar, ctk.IntVar)):
                state[attr_name] = obj.get()
            elif isinstance(obj, ctk.CTkCheckBox):
                state[attr_name] = bool(obj.get())
        return state

    def apply_state(self, state: dict) -> None:
        """Restore previously saved widget values onto this frame."""
        if not state:
            return
        for attr_name, val in state.items():
            if not self._is_persistable_attr(attr_name) or not hasattr(self, attr_name):
                continue
            obj = getattr(self, attr_name)
            try:
                if isinstance(obj, ctk.CTkEntry):
                    obj.delete(0, "end")
                    if val is not None:
                        obj.insert(0, str(val))
                elif isinstance(obj, ctk.BooleanVar):
                    obj.set(bool(val))
                elif isinstance(obj, ctk.IntVar):
                    obj.set(int(val))
                elif isinstance(obj, ctk.StringVar):
                    obj.set("" if val is None else str(val))
                elif isinstance(obj, ctk.CTkCheckBox):
                    if bool(val):
                        obj.select()
                    else:
                        obj.deselect()
            except Exception as exc:
                logging.debug("Could not restore state for %s: %s", attr_name, exc)

    def save_current_state(self) -> None:
        """Persist this frame's current settings if attached to a ToolStateManager."""
        manager = getattr(self, "_state_manager", None)
        tool_name = getattr(self, "_tool_name", None)
        if manager and tool_name:
            try:
                manager.save_tool_state(tool_name, self.get_state())
            except Exception as exc:
                logging.warning("Failed to save state for %s: %s", tool_name, exc)

    def run_in_thread(self, func, *args, **kwargs):
        # Save config/previous run inputs whenever a tool executes
        self.save_current_state()
        self.cancel_event.clear()
        if self._progress_bar is not None:
            self._progress_bar.set(0.0)
        if self._cancel_button is not None:
            self._cancel_button.configure(state="normal")
        logging.info(f"Starting background task for function: {func.__name__}")
        logged_func = log_execution(func)

        def task():
            try:
                self.after(0, lambda: self.parent.update_status("Running..."))
                logged_func(*args, **kwargs)
                final_status = "Cancelled" if self.cancel_event.is_set() else "Completed"
                self.after(0, lambda: self.parent.update_status(final_status))
            except Exception as e:
                self.handle_error(e)
            finally:
                if self._cancel_button is not None:
                    self.after(0, lambda: self._cancel_button.configure(state="disabled"))

        thread = threading.Thread(target=task)
        thread.daemon = True
        thread.start()

class HashManipulationFrame(BaseFrame):
    def __init__(self, parent):
        super().__init__(parent)

        label = ctk.CTkLabel(self, text="Hash Manipulation", font=("Roboto", 24))
        label.pack(pady=10)

        # Directory selection
        dir_frame = ctk.CTkFrame(self)
        dir_frame.pack(pady=10)
        dir_label = ctk.CTkLabel(dir_frame, text="Target Directory:")
        dir_label.pack(side="left", padx=10)
        self.dir_entry = ctk.CTkEntry(dir_frame, width=300)
        self.dir_entry.pack(side="left")
        dir_button = ctk.CTkButton(dir_frame, text="Browse", command=lambda: self.browse_directory(self.dir_entry))
        dir_button.pack(side="left", padx=10)

        # Add hash button
        add_hash_button = ctk.CTkButton(self, text="Add Random Hashes", command=self.add_hashes)
        add_hash_button.pack(pady=10)

        # Restore hash frame
        restore_frame = ctk.CTkFrame(self)
        restore_frame.pack(pady=10)
        restore_label = ctk.CTkLabel(restore_frame, text="Hash File:")
        restore_label.pack(side="left", padx=10)
        self.restore_entry = ctk.CTkEntry(restore_frame, width=300)
        self.restore_entry.pack(side="left")
        restore_button = ctk.CTkButton(restore_frame, text="Browse", command=lambda: self.browse_file(self.restore_entry))
        restore_button.pack(side="left", padx=10)

        # Restore file names button
        restore_files_button = ctk.CTkButton(self, text="Restore File Names", command=self.restore_names)
        restore_files_button.pack(pady=10)

    def add_hashes(self):
        self.run_in_thread(add_random_hash, self.dir_entry.get())

    def restore_names(self):
        self.run_in_thread(restore_file_names, self.dir_entry.get(), self.restore_entry.get())

class ImageProcessorFrame(BaseFrame):
    def __init__(self, parent):
        super().__init__(parent)

        label = ctk.CTkLabel(self, text="Image Processor", font=("Roboto", 24))
        label.pack(pady=10)

        # Input directory selection
        input_dir_frame = ctk.CTkFrame(self)
        input_dir_frame.pack(pady=10)
        input_dir_label = ctk.CTkLabel(input_dir_frame, text="Input Directory:")
        input_dir_label.pack(side="left", padx=10)
        self.input_dir_entry = ctk.CTkEntry(input_dir_frame, width=300)
        self.input_dir_entry.pack(side="left")
        input_dir_button = ctk.CTkButton(input_dir_frame, text="Browse", command=lambda: self.browse_directory(self.input_dir_entry))
        input_dir_button.pack(side="left", padx=10)

        # Output directory selection
        output_dir_frame = ctk.CTkFrame(self)
        output_dir_frame.pack(pady=10)
        output_dir_label = ctk.CTkLabel(output_dir_frame, text="Output Directory:")
        output_dir_label.pack(side="left", padx=10)
        self.output_dir_entry = ctk.CTkEntry(output_dir_frame, width=300)
        self.output_dir_entry.pack(side="left")
        output_dir_button = ctk.CTkButton(output_dir_frame, text="Browse", command=lambda: self.browse_directory(self.output_dir_entry))
        output_dir_button.pack(side="left", padx=10)

        # Process images button
        process_button = ctk.CTkButton(self, text="Process Images", command=self.process)
        process_button.pack(pady=10)

        # Log text box
        self.log_textbox = ctk.CTkTextbox(self, width=600, height=200)
        self.log_textbox.pack(pady=10)

        # Configure logging to display in the text box
        self.logger = logging.getLogger()
        self.handler = GuiLogHandler(lambda msg: self.after(0, lambda: self._log_to_box(msg)))
        self.handler.setFormatter(logging.Formatter('%(asctime)s - %(levelname)s - %(message)s'))
        self.logger.addHandler(self.handler)
        self.logger.setLevel(logging.INFO)

    def _log_to_box(self, msg):
        self.log_textbox.insert("end", msg + "\n")
        self.log_textbox.see("end")

    def process(self):
        self.run_in_thread(process_images, self.input_dir_entry.get(), self.output_dir_entry.get())

    def destroy(self):
        # 🛡️ Aegis: Correctly remove the logging handler on destruction.
        logging.getLogger().removeHandler(self.handler)
        super().destroy()

class MediaConverterFrame(BaseFrame):
    def __init__(self, parent):
        super().__init__(parent)
        label = ctk.CTkLabel(self, text="Media Converter", font=("Roboto", 24))
        label.pack(pady=10)

        # Conversion type dropdown
        self.conversion_type = ctk.StringVar(value="lrc_to_vtt")
        conversion_menu = ctk.CTkOptionMenu(self, values=["lrc_to_vtt", "video", "audio_to_wav", "image_to_webp"], variable=self.conversion_type)
        conversion_menu.pack(pady=10)

        # File/Directory input
        self.path_entry = ctk.CTkEntry(self, width=300)
        self.path_entry.pack(pady=10)
        browse_button = ctk.CTkButton(self, text="Browse", command=self.browse)
        browse_button.pack(pady=10)

        # Additional options
        self.quality_entry = ctk.CTkEntry(self, placeholder_text="Quality (0-100)")
        self.quality_entry.pack(pady=10)
        self.output_format_entry = ctk.CTkEntry(self, placeholder_text="Output Format (e.g., mp4)")
        self.output_format_entry.pack(pady=10)
        self.remove_original_checkbox = ctk.CTkCheckBox(self, text="Remove Original")
        self.remove_original_checkbox.pack(pady=10)

        # Convert button
        convert_button = ctk.CTkButton(self, text="Convert", command=self.convert)
        convert_button.pack(pady=10)
        self.include_subfolders_checkbox = ctk.CTkCheckBox(self, text="Include Subfolders")
        self.include_subfolders_checkbox.pack(pady=10)

    def browse(self):
        self.browse_directory(self.path_entry)

    def convert(self):
        kwargs = {}
        if self.conversion_type.get() == 'image_to_webp':
            quality_str = self.quality_entry.get()
            if quality_str:
                try:
                    # 🛡️ Aegis: Harden against ValueError if input is not a valid integer.
                    # This prevents a crash if the user enters non-numeric text (e.g., "high", "90.5").
                    quality = int(quality_str)
                    if not 0 <= quality <= 100:
                        raise ValueError("Quality must be between 0 and 100.")
                    kwargs['quality'] = quality
                except ValueError:
                    self.handle_error("Invalid quality value. Please enter an integer between 0 and 100.")
                    return
        if self.conversion_type.get() == 'video':
            kwargs['output_format'] = self.output_format_entry.get() or 'mp4'

        kwargs['remove_original'] = self.remove_original_checkbox.get()
        self.run_in_thread(batch_convert, self.path_entry.get(), self.conversion_type.get(), self.include_subfolders_checkbox.get(), **kwargs)

class FileCopierFrame(BaseFrame):
    def __init__(self, parent):
        super().__init__(parent)
        label = ctk.CTkLabel(self, text="File Copier", font=("Roboto", 24))
        label.pack(pady=10)

        # Copy mode dropdown
        self.copy_mode = ctk.StringVar(value="flatten")
        copy_mode_menu = ctk.CTkOptionMenu(self, values=["flatten", "preserve", "structure_only", "filter"], variable=self.copy_mode)
        copy_mode_menu.pack(pady=10)

        # Source and destination directories
        source_dir_frame = ctk.CTkFrame(self)
        source_dir_frame.pack(pady=10)
        source_dir_label = ctk.CTkLabel(source_dir_frame, text="Source Directory:")
        source_dir_label.pack(side="left", padx=10)
        self.source_dir_entry = ctk.CTkEntry(source_dir_frame, width=300)
        self.source_dir_entry.pack(side="left")
        source_dir_button = ctk.CTkButton(source_dir_frame, text="Browse", command=lambda: self.browse_directory(self.source_dir_entry))
        source_dir_button.pack(side="left", padx=10)

        dest_dir_frame = ctk.CTkFrame(self)
        dest_dir_frame.pack(pady=10)
        dest_dir_label = ctk.CTkLabel(dest_dir_frame, text="Destination Directory:")
        dest_dir_label.pack(side="left", padx=10)
        self.dest_dir_entry = ctk.CTkEntry(dest_dir_frame, width=300)
        self.dest_dir_entry.pack(side="left")
        dest_dir_button = ctk.CTkButton(dest_dir_frame, text="Browse", command=lambda: self.browse_directory(self.dest_dir_entry))
        dest_dir_button.pack(side="left", padx=10)

        # Filter options
        self.include_subfolders_checkbox = ctk.CTkCheckBox(self, text="Include Subfolders")
        self.include_subfolders_checkbox.pack(pady=10)
        self.min_size_entry = ctk.CTkEntry(self, placeholder_text="Min Size (e.g., 1MB)")
        self.min_size_entry.pack(pady=10)
        self.max_size_entry = ctk.CTkEntry(self, placeholder_text="Max Size (e.g., 10MB)")
        self.max_size_entry.pack(pady=10)
        self.extensions_entry = ctk.CTkEntry(self, placeholder_text="Extensions (e.g., .jpg,.png)")
        self.extensions_entry.pack(pady=10)

        # Copy button
        copy_button = ctk.CTkButton(self, text="Copy", command=self.copy)
        copy_button.pack(pady=10)

    def copy(self):
        mode = self.copy_mode.get()
        source_dir = self.source_dir_entry.get()
        dest_dir = self.dest_dir_entry.get()

        # 🛡️ Aegis: Add validation to prevent errors from empty paths.
        if not source_dir or not dest_dir:
            self.handle_error(ValueError("Source and destination directories must be selected."))
            return

        func = None
        args = [source_dir, dest_dir]
        if mode == "flatten":
            func = copy_files_flatten
        elif mode == "preserve":
            func = copy_files_preserve_structure
        elif mode == "structure_only":
            func = copy_structure_only
        elif mode == "filter":
            func = copy_files_by_filter
            args.extend([self.min_size_entry.get(), self.max_size_entry.get(), self.extensions_entry.get(), self.include_subfolders_checkbox.get()])

        self.run_in_thread(func, *args)

class MediaTrimmerFrame(BaseFrame):
    def __init__(self, parent):
        super().__init__(parent)
        label = ctk.CTkLabel(self, text="Media Trimmer", font=("Roboto", 24))
        label.pack(pady=10)

        # Mode radio buttons
        self.mode = ctk.StringVar(value="single")
        single_radio = ctk.CTkRadioButton(self, text="Single File", variable=self.mode, value="single")
        single_radio.pack(pady=5)
        batch_radio = ctk.CTkRadioButton(self, text="Batch Directory", variable=self.mode, value="batch")
        batch_radio.pack(pady=5)

        # File/Directory input
        self.path_entry = ctk.CTkEntry(self, width=300)
        self.path_entry.pack(pady=10)
        browse_button = ctk.CTkButton(self, text="Browse", command=self.browse)
        browse_button.pack(pady=10)

        # Trim options
        self.start_time_entry = ctk.CTkEntry(self, placeholder_text="Start Time (seconds)")
        self.start_time_entry.pack(pady=10)
        self.end_time_entry = ctk.CTkEntry(self, placeholder_text="End Time (seconds)")
        self.end_time_entry.pack(pady=10)
        self.remove_metadata_checkbox = ctk.CTkCheckBox(self, text="Remove Metadata")
        self.remove_metadata_checkbox.pack(pady=10)
        self.include_subfolders_checkbox = ctk.CTkCheckBox(self, text="Include Subfolders")
        self.include_subfolders_checkbox.pack(pady=10)

        # Trim button
        trim_button = ctk.CTkButton(self, text="Trim", command=self.trim)
        trim_button.pack(pady=10)

    def browse(self):
        if self.mode.get() == "single":
            self.browse_file(self.path_entry)
        else:
            self.browse_directory(self.path_entry)

    def trim(self):
        mode = self.mode.get()
        path = self.path_entry.get()

        # 🛡️ Aegis: Add defensive check to prevent ValueError from non-numeric input.
        # This prevents the application from crashing if the user enters text
        # instead of a number for the start or end times.
        try:
            start_time = float(self.start_time_entry.get() or 0)
            end_time = float(self.end_time_entry.get() or 0)
        except ValueError:
            self.handle_error("Invalid time format. Please enter numbers for start and end times (e.g., 10.5).")
            return

        remove_metadata = self.remove_metadata_checkbox.get()

        if mode == "single":
            output_path = filedialog.asksaveasfilename()
            self.run_in_thread(trim_media, path, output_path, start_time, end_time, remove_metadata)
        else:
            self.run_in_thread(batch_trim, path, start_time, end_time, remove_metadata, self.include_subfolders_checkbox.get())

class DirectoryFlattenerFrame(BaseFrame):
    def __init__(self, parent):
        super().__init__(parent)
        label = ctk.CTkLabel(self, text="Directory Flattener", font=("Roboto", 24))
        label.pack(pady=10)

        # Directory input
        self.dir_entry = ctk.CTkEntry(self, width=300)
        self.dir_entry.pack(pady=10)
        browse_button = ctk.CTkButton(self, text="Browse", command=lambda: self.browse_directory(self.dir_entry))
        browse_button.pack(pady=10)

        # Options
        self.categorize_checkbox = ctk.CTkCheckBox(self, text="Categorize Media")
        self.categorize_checkbox.pack(pady=10)
        self.prefix_style = ctk.StringVar(value="full")
        prefix_menu = ctk.CTkOptionMenu(self, values=["full", "short", "none"], variable=self.prefix_style)
        prefix_menu.pack(pady=10)

        # Flatten button
        flatten_button = ctk.CTkButton(self, text="Flatten", command=self.flatten)
        flatten_button.pack(pady=10)

    def flatten(self):
        self.run_in_thread(flatten_directory, self.dir_entry.get(), self.categorize_checkbox.get(), self.prefix_style.get())

class FileOperationsFrame(BaseFrame):
    def __init__(self, parent):
        super().__init__(parent)
        label = ctk.CTkLabel(self, text="File Operations", font=("Roboto", 24))
        label.pack(pady=10)

        tabview = ctk.CTkTabview(self)
        tabview.pack(pady=10, expand=True, fill="both")

        self.rename_tab(tabview.add("Rename"))
        self.remove_tab(tabview.add("Remove"))
        self.checksum_tab(tabview.add("Checksum"))

    def rename_tab(self, tab):
        # Directory
        dir_entry = ctk.CTkEntry(tab, placeholder_text="Directory")
        dir_entry.pack(pady=10)
        browse_button = ctk.CTkButton(tab, text="Browse", command=lambda: self.browse_directory(dir_entry))
        browse_button.pack(pady=10)

        # Pattern and replacement
        pattern_entry = ctk.CTkEntry(tab, placeholder_text="Pattern")
        pattern_entry.pack(pady=10)
        replacement_entry = ctk.CTkEntry(tab, placeholder_text="Replacement")
        replacement_entry.pack(pady=10)

        # Regex checkbox
        regex_checkbox = ctk.CTkCheckBox(tab, text="Use Regex")
        regex_checkbox.pack(pady=10)
        recursive_checkbox = ctk.CTkCheckBox(tab, text="Recursive")
        recursive_checkbox.pack(pady=10)

        # Rename button
        rename_button = ctk.CTkButton(tab, text="Rename", command=lambda: self.run_in_thread(rename_pattern, dir_entry.get(), pattern_entry.get(), replacement_entry.get(), regex_checkbox.get(), recursive_checkbox.get()))
        rename_button.pack(pady=10)

    def remove_tab(self, tab):
        # Directory
        dir_entry = ctk.CTkEntry(tab, placeholder_text="Directory")
        dir_entry.pack(pady=10)
        browse_button = ctk.CTkButton(tab, text="Browse", command=lambda: self.browse_directory(dir_entry))
        browse_button.pack(pady=10)

        # Pattern
        pattern_entry = ctk.CTkEntry(tab, placeholder_text="Pattern")
        pattern_entry.pack(pady=10)

        # Regex and recursive checkboxes
        regex_checkbox = ctk.CTkCheckBox(tab, text="Use Regex")
        regex_checkbox.pack(pady=10)
        recursive_checkbox = ctk.CTkCheckBox(tab, text="Recursive")
        recursive_checkbox.pack(pady=10)

        # Remove button
        remove_button = ctk.CTkButton(tab, text="Remove", command=lambda: self.run_in_thread(remove_files_by_pattern, dir_entry.get(), pattern_entry.get(), regex_checkbox.get(), recursive_checkbox.get()))
        remove_button.pack(pady=10)

    def checksum_tab(self, tab):
        # File path
        file_entry = ctk.CTkEntry(tab, placeholder_text="File")
        file_entry.pack(pady=10)
        browse_button = ctk.CTkButton(tab, text="Browse", command=lambda: self.browse_file(file_entry))
        browse_button.pack(pady=10)

        # Algorithm
        algorithm_menu = ctk.CTkOptionMenu(tab, values=["sha256", "md5", "sha1"])
        algorithm_menu.pack(pady=10)

        # Expected checksum
        expected_entry = ctk.CTkEntry(tab, placeholder_text="Expected Checksum")
        expected_entry.pack(pady=10)

        # Buttons
        calculate_button = ctk.CTkButton(tab, text="Calculate", command=lambda: self.show_checksum(calculate_checksum(file_entry.get(), algorithm_menu.get())))
        calculate_button.pack(pady=10)
        verify_button = ctk.CTkButton(tab, text="Verify", command=lambda: self.show_verification(verify_checksum(file_entry.get(), expected_entry.get(), algorithm_menu.get())))
        verify_button.pack(pady=10)

    def show_checksum(self, checksum):
        messagebox.showinfo("Checksum", checksum)

    def show_verification(self, result):
        if result:
            messagebox.showinfo("Verification", "Checksums match!")
        else:
            messagebox.showerror("Verification", "Checksums do not match.")


class SecurityScannerFrame(BaseFrame):
    def __init__(self, parent):
        super().__init__(parent)
        label = ctk.CTkLabel(self, text="Security Scanner", font=("Roboto", 24))
        label.pack(pady=10)

        scan_button = ctk.CTkButton(self, text="Scan Directory", command=self.scan)
        scan_button.pack(pady=10)
        self.include_subfolders_checkbox = ctk.CTkCheckBox(self, text="Include Subfolders")
        self.include_subfolders_checkbox.pack(pady=10)

        self.results_textbox = ctk.CTkTextbox(self, width=600, height=300)
        self.results_textbox.pack(pady=10)

    def scan(self):
        directory = filedialog.askdirectory()
        if directory:
            self.run_in_thread(self.do_scan, directory, self.include_subfolders_checkbox.get())

    def do_scan(self, directory, include_subfolders):
        findings = scan_directory(directory, include_subfolders)
        if findings:
            self.results_textbox.delete("1.0", "end")
            for finding in findings:
                self.results_textbox.insert("end", f"File: {finding['file']}\n")
                self.results_textbox.insert("end", f"Line {finding['line']}: {finding['context']}\n")
                self.results_textbox.insert("end", f"Match: {finding['match']}\n")
                self.results_textbox.insert("end", "-" * 50 + "\n")
        else:
            self.results_textbox.delete("1.0", "end")
            self.results_textbox.insert("1.0", "No obvious sensitive data patterns found.")


class ChromeAutofillFrame(BaseFrame):
    def __init__(self, parent):
        super().__init__(parent)

        label = ctk.CTkLabel(self, text="Chrome Spreadsheet Autofilling", font=("Roboto", 24))
        label.pack(pady=10)

        # Dependency installation
        dep_frame = ctk.CTkFrame(self, fg_color="transparent")
        dep_frame.pack(pady=10)
        dep_label = ctk.CTkLabel(dep_frame, text="This tool requires special browser automation dependencies.")
        dep_label.pack(side="left", padx=10)
        self.dep_button = ctk.CTkButton(dep_frame, text="Install Dependencies", command=self.install_dependencies)
        self.dep_button.pack(side="left", padx=10)

        # CSV file selection
        csv_frame = ctk.CTkFrame(self)
        csv_frame.pack(pady=10)
        csv_label = ctk.CTkLabel(csv_frame, text="CSV File:")
        csv_label.pack(side="left", padx=10)
        self.csv_entry = ctk.CTkEntry(csv_frame, width=300)
        self.csv_entry.pack(side="left")
        csv_button = ctk.CTkButton(csv_frame, text="Browse", command=lambda: self.browse_file(self.csv_entry))
        csv_button.pack(side="left", padx=10)

        # Mode radio buttons
        self.mode = ctk.StringVar(value="1")
        process_radio = ctk.CTkRadioButton(self, text="Process Redirects", variable=self.mode, value="1")
        process_radio.pack(pady=5)
        verify_radio = ctk.CTkRadioButton(self, text="Verify Redirects", variable=self.mode, value="2")
        verify_radio.pack(pady=5)

        # Run button
        run_button = ctk.CTkButton(self, text="Run", command=self.run_automation_in_thread)
        run_button.pack(pady=10)

        # Log text box
        self.log_textbox = ctk.CTkTextbox(self, width=600, height=200)
        self.log_textbox.pack(pady=10)

        # Configure logging to display in the text box
        self.logger = logging.getLogger("ChromeAutofill")
        self.handler = GuiLogHandler(lambda msg: self.after(0, lambda: self._log_to_box(msg)))
        self.handler.setFormatter(logging.Formatter('%(asctime)s - %(levelname)s - %(message)s'))
        self.logger.addHandler(self.handler)
        self.logger.setLevel(logging.INFO)

    def _log_to_box(self, msg):
        self.log_textbox.insert("end", msg + "\n")
        self.log_textbox.see("end")

    def run_automation_in_thread(self):
        csv_path = self.csv_entry.get()
        choice = self.mode.get()

        if not csv_path:
            self.handle_error("Please select a CSV file.")
            return

        # 🛡️ Aegis: Perform GUI clearing in the main thread before starting the task.
        self.log_textbox.delete("1.0", "end")

        def task():
            try:
                self.parent.update_status("Running...")
                asyncio.run(run_automation(choice, csv_path, self.logger))
                self.parent.update_status("Completed")
            except Exception as e:
                self.handle_error(e)

        thread = threading.Thread(target=task)
        thread.daemon = True
        thread.start()

    def install_dependencies(self):
        self.run_in_thread(self._install_dependencies_task)

    def _install_dependencies_task(self):
        # 🐞 Glitch: Add specific error handling for pip not found.
        # This prevents a crash and provides a helpful message if `pip` is not
        # available in the system's PATH.
        try:
            self.dep_button.configure(state="disabled")
            self.logger.info("Installing automation dependencies...")
            self.parent.update_status("Installing dependencies...")

            # Use python executable from the current environment
            python_executable = sys.executable
            requirements_path = os.path.join(gv.ROOT_DIR, "automation", "requirements.txt")

            process = subprocess.Popen(
                [python_executable, "-m", "pip", "install", "-r", requirements_path],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding='utf-8',
                errors='replace'
            )

            for line in iter(process.stdout.readline, ''):
                self.logger.info(line.strip())

            process.stdout.close()
            return_code = process.wait()

            if return_code == 0:
                self.logger.info("Dependencies installed successfully.")
                self.parent.update_status("Dependencies installed successfully.")
                messagebox.showinfo("Success", "Automation dependencies installed successfully.")
            else:
                self.logger.error(f"Dependency installation failed with code {return_code}.")
                self.handle_error(f"Dependency installation failed. See logs for details.")

        except FileNotFoundError:
            # 🐞 Glitch: Handle the case where the python/pip executable is not found.
            self.logger.error("The 'pip' command was not found. Please ensure Python is correctly installed and in your system's PATH.")
            self.handle_error("Could not find 'pip'. Is Python installed and in your PATH?")
        except Exception as e:
            self.logger.error(f"An error occurred during dependency installation: {e}")
            self.handle_error(f"An error occurred: {e}")
        finally:
            self.dep_button.configure(state="normal")

    def destroy(self):
        # 🛡️ Aegis: Correctly remove the logging handler from the specific logger on destruction.
        if hasattr(self, 'logger'):
            self.logger.removeHandler(self.handler)
        super().destroy()


class WPAutoGuardFrame(BaseFrame):
    def __init__(self, parent):
        super().__init__(parent)
        self.config = WPAutoGuardConfig()
        
        label = ctk.CTkLabel(self, text="WP AutoGuard", font=("Roboto", 24))
        label.pack(pady=10)
        
        # Strategy Selection
        self.strategy_var = ctk.StringVar(value=self.config.get("strategy"))
        strategy_frame = ctk.CTkFrame(self)
        strategy_frame.pack(pady=5, fill="x", padx=20)
        ctk.CTkLabel(strategy_frame, text="Strategy:").pack(side="left", padx=10)
        ctk.CTkRadioButton(strategy_frame, text="CLI (WP-CLI)", variable=self.strategy_var, value="cli", command=self.toggle_mode).pack(side="left", padx=10)
        ctk.CTkRadioButton(strategy_frame, text="Browser (Playwright)", variable=self.strategy_var, value="browser", command=self.toggle_mode).pack(side="left", padx=10)
        
        # Common Config
        self.url_entry = self.add_input("Site URL:", self.config.get("site_url"))
        
        # CLI Specific
        self.cli_frame = ctk.CTkFrame(self) # Container for CLI options
        self.path_entry = self.add_input("Local WP Path:", self.config.get("site_path"), parent=self.cli_frame)
        self.wp_path_entry = self.add_input("WP-CLI Path:", self.config.get("wp_cli_path"), parent=self.cli_frame)
        
        # Browser Specific
        self.browser_frame = ctk.CTkFrame(self) # Container for Browser options
        self.user_entry = self.add_input("Admin Username:", self.config.get("admin_user"), parent=self.browser_frame)
        # Password is never saved to the config file: it is kept in memory
        # for this session only, or supplied via WP_AUTOGUARD_ADMIN_PASS.
        self.pass_entry = self.add_input("Admin Password (not saved):", "", show="*", parent=self.browser_frame)
        ctk.CTkLabel(
            self.browser_frame,
            text="Browser strategy cannot run updates: it has no restorable "
                 "backup / automatic rollback path, so AutoGuard refuses "
                 "rather than run half-safe. Use CLI strategy for updates.",
            wraplength=520, justify="left",
        ).pack(padx=20, pady=5, anchor="w")

        # Verification / display options
        self.threshold_entry = self.add_input(
            "Visual Threshold (0-1):", self.config.get("visual_threshold"))
        self.headless_var = ctk.BooleanVar(
            value=bool(self.config.get("headless", False)))
        ctk.CTkCheckBox(
            self, text="Headless browser (no display needed)",
            variable=self.headless_var,
        ).pack(padx=20, pady=5, anchor="w")

        # Actions
        btn_frame = ctk.CTkFrame(self, fg_color="transparent")
        btn_frame.pack(pady=20)
        ctk.CTkButton(btn_frame, text="Save Config", command=self.save_config).pack(side="left", padx=10)
        ctk.CTkButton(btn_frame, text="Run AutoGuard", command=self.run_autoguard, fg_color="green").pack(side="left", padx=10)
        
        self.toggle_mode() # Set initial state

    def add_input(self, label_text, initial_value, show=None, parent=None):
        if parent is None:
            parent = self
        frame = ctk.CTkFrame(parent, fg_color="transparent")
        frame.pack(fill="x", padx=20, pady=5)
        ctk.CTkLabel(frame, text=label_text, width=120, anchor="w").pack(side="left")
        entry = ctk.CTkEntry(frame, width=300, show=show)
        entry.pack(side="left", expand=True, fill="x")
        if initial_value:
            entry.insert(0, str(initial_value))
        return entry

    def toggle_mode(self):
        strategy = self.strategy_var.get()
        if strategy == "cli":
            self.browser_frame.pack_forget()
            self.cli_frame.pack(pady=5, fill="x", padx=20)
        else:
            self.cli_frame.pack_forget()
            self.browser_frame.pack(pady=5, fill="x", padx=20)

    def save_config(self):
        # admin_pass is set in memory only; WPAutoGuardConfig.save()
        # never writes it to JSON (env: WP_AUTOGUARD_ADMIN_PASS).
        typed_pass = self.pass_entry.get()
        if typed_pass:
            self.config.set("admin_pass", typed_pass, save=False)
        self.config.set("site_url", self.url_entry.get(), save=False)
        if self.strategy_var.get() == "cli":
            self.config.set("site_path", self.path_entry.get(), save=False)
        self.config.set("strategy", self.strategy_var.get(), save=False)
        self.config.set("wp_cli_path", self.wp_path_entry.get(), save=False)
        self.config.set("admin_user", self.user_entry.get(), save=False)
        try:
            threshold = float(self.threshold_entry.get())
        except (TypeError, ValueError):
            threshold = self.config.get("visual_threshold", 0.05)
        self.config.set("visual_threshold",
                        min(max(threshold, 0.0), 1.0), save=False)
        self.config.set("headless", bool(self.headless_var.get()), save=False)
        self.config.save()
        self.parent.update_status(
            "Configuration Saved (password not saved to file)")

    def run_autoguard(self):
        self.save_config()
        self.run_in_thread(self._run_orchestrator_task)

    def _run_orchestrator_task(self):
        try:
            self.parent.update_status("Starting WP AutoGuard...")
            # Reload config to ensure we have latest from disk (or just use self.config)
            # Orchestrator needs to be run in asyncio
            
            orchestrator = Orchestrator(self.config)
            asyncio.run(orchestrator.run())
            
            self.parent.update_status("WP AutoGuard Completed.")
        except Exception as e:
            self.parent.update_status(f"Error: {e}")
            logging.error(f"AutoGuard failed: {e}")


class AutoGeneratedFrame(BaseFrame):
    """
    A generic GUI frame that is automatically generated from a function signature.

    This class implements the "Declarative UI" pattern. Instead of hand-coding
    every button and entry field, it uses introspection (via the `inspect` module)
    to understand a tool's requirements and build the appropriate interface.

    It supports:
    - Text inputs (with default values)
    - Boolean checkboxes
    - Directory and File browsers (based on parameter name heuristics)
    - Automatic type conversion (int/float)
    - Threaded execution and result display
    """
    def __init__(self, parent, tool_info):
        super().__init__(parent)
        self.tool_info = tool_info
        self.func = tool_info["main_function"]
        self.params = tool_info["parameters"]
        self.inputs = {}

        # Title
        title_text = tool_info["function_name"].replace("_", " ").title()
        label = ctk.CTkLabel(self, text=title_text, font=("Roboto", 24))
        label.pack(pady=10)

        # Description
        desc_label = ctk.CTkLabel(self, text=tool_info["description"], wraplength=500)
        desc_label.pack(pady=(0, 20))

        # Dynamic Input Generation
        for name, param in self.params.items():
            if name in ['self', 'cls', 'logger']:
                continue

            frame = ctk.CTkFrame(self)
            frame.pack(pady=5, fill="x", padx=20)
            
            display_name = name.replace("_", " ").title() + ":"
            lbl = ctk.CTkLabel(frame, text=display_name, width=150, anchor="w")
            lbl.pack(side="left", padx=10)

            # Heuristic for widget selection
            default = param.default if param.default is not inspect.Parameter.empty else ""

            # 1. Booleans -> Checkbox
            if isinstance(default, bool):
                var = ctk.BooleanVar(value=default)
                widget = ctk.CTkCheckBox(frame, text="", variable=var)
                widget.pack(side="left", padx=10)
                self.inputs[name] = var

            # 2. Paths/Directories -> Entry + Browse Button
            elif any(hint in name.lower() for hint in ['path', 'dir', 'file', 'folder', 'src', 'dst']):
                entry = ctk.CTkEntry(frame, width=300)
                entry.pack(side="left", fill="x", expand=True, padx=(0, 10))
                if default is not None:
                    entry.insert(0, str(default))

                # Choose browser type based on name
                if 'file' in name.lower():
                    browse_cmd = lambda e=entry: self.browse_file(e)
                else:
                    browse_cmd = lambda e=entry: self.browse_directory(e)

                btn = ctk.CTkButton(frame, text="Browse", width=80, command=browse_cmd)
                btn.pack(side="left", padx=10)
                self.inputs[name] = entry

            # 3. Default -> Entry
            else:
                entry = ctk.CTkEntry(frame, width=300)
                entry.pack(side="left", fill="x", expand=True, padx=10)
                if default is not None:
                    entry.insert(0, str(default))
                self.inputs[name] = entry

        # Run Button
        run_btn = ctk.CTkButton(self, text=f"Run {title_text}", command=self.run_tool)
        run_btn.pack(pady=20)

        # Results Display
        res_lbl = ctk.CTkLabel(self, text="Results:", font=("Roboto", 14, "bold"))
        res_lbl.pack(pady=(10, 0))
        self.results_textbox = ctk.CTkTextbox(self, width=600, height=200)
        self.results_textbox.pack(pady=10, padx=20)

    def get_state(self) -> dict:
        state = {}
        for name, widget in self.inputs.items():
            if not self._is_persistable_attr(name):
                continue
            if isinstance(widget, ctk.BooleanVar):
                state[name] = bool(widget.get())
            elif isinstance(widget, ctk.CTkEntry):
                state[name] = widget.get()
        return state

    def apply_state(self, state: dict) -> None:
        if not state:
            return
        for name, val in state.items():
            if not self._is_persistable_attr(name) or name not in self.inputs:
                continue
            widget = self.inputs[name]
            try:
                if isinstance(widget, ctk.BooleanVar):
                    widget.set(bool(val))
                elif isinstance(widget, ctk.CTkEntry):
                    widget.delete(0, "end")
                    if val is not None:
                        widget.insert(0, str(val))
            except Exception as exc:
                logging.debug("Could not restore auto-generated state for %s: %s", name, exc)

    def run_tool(self):
        """Collects inputs and runs the tool in a background thread."""
        kwargs = {}
        for name, widget in self.inputs.items():
            if isinstance(widget, ctk.BooleanVar):
                kwargs[name] = widget.get()
            else:
                val = widget.get()
                # Simple type inference/conversion
                param = self.params[name]
                if param.default is not inspect.Parameter.empty and param.default is not None:
                    try:
                        if isinstance(param.default, int):
                            val = int(val)
                        elif isinstance(param.default, float):
                            val = float(val)
                    except ValueError:
                        self.handle_error(f"Invalid value for {name}. Expected a number.")
                        return
                kwargs[name] = val

        self.results_textbox.delete("1.0", "end")
        self.results_textbox.insert("end", "Processing...\n")
        self.run_in_thread(self._do_run, **kwargs)

    def _do_run(self, **kwargs):
        """Executes the tool function and displays the result."""
        try:
            # Handle both sync and async functions
            if inspect.iscoroutinefunction(self.func):
                result = asyncio.run(self.func(**kwargs))
            else:
                result = self.func(**kwargs)

            # 🛡️ Aegis: Safely update GUI from background thread
            self.after(0, lambda: self._display_result(result))
        except Exception as e:
            self.handle_error(e)

    def _display_result(self, result):
        """Formats and displays the tool's result."""
        self.results_textbox.delete("1.0", "end")
        if result is None:
            self.results_textbox.insert("end", "Operation completed successfully (no return value).")
        elif isinstance(result, (list, tuple)):
            for item in result:
                self.results_textbox.insert("end", f"• {item}\n")
        elif isinstance(result, dict):
            import json
            self.results_textbox.insert("end", json.dumps(result, indent=2))
        else:
            self.results_textbox.insert("end", str(result))


class FileUnlockerFrame(BaseFrame):
    """GUI frame for matching and unlocking PDFs, Office docs, archives, and keys/certs."""

    _FORMAT_LABELS = {
        "All Supported": "all",
        "PDF (.pdf)": "pdf",
        "Office (Word/Excel/PPT)": "office",
        "Archives (ZIP/7z/RAR)": "archives",
        "ZIP (.zip)": "zip",
        "7-Zip (.7z)": "7z",
        "RAR (.rar)": "rar",
        "Certs & Keys (.p12/.pfx/.pem/.key)": "certs",
    }

    def __init__(self, parent):
        super().__init__(parent)

        label = ctk.CTkLabel(self, text="File Unlocker", font=("Roboto", 24))
        label.pack(pady=(8, 4))

        body = ctk.CTkScrollableFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=12, pady=(0, 8))

        # Target file or directory
        target_frame = ctk.CTkFrame(body)
        target_frame.pack(pady=3, fill="x", padx=6)
        ctk.CTkLabel(target_frame, text="Target Path:", width=135, anchor="w", font=("Roboto", 14)).pack(side="left", padx=8)
        self.target_entry = ctk.CTkEntry(target_frame, placeholder_text="File or folder (PDF, Office, ZIP, 7z, RAR, P12/PEM)")
        self.target_entry.pack(side="left", fill="x", expand=True, padx=(0, 6))
        ctk.CTkButton(target_frame, text="File", width=66, command=lambda: self.browse_file(self.target_entry)).pack(side="left", padx=3)
        ctk.CTkButton(target_frame, text="Folder", width=70, command=lambda: self.browse_directory(self.target_entry)).pack(side="left", padx=(3, 8))

        # Format + filename pattern filter
        pattern_frame = ctk.CTkFrame(body)
        pattern_frame.pack(pady=3, fill="x", padx=6)
        ctk.CTkLabel(pattern_frame, text="Formats / Filter:", width=135, anchor="w", font=("Roboto", 14)).pack(side="left", padx=8)
        self.format_var = ctk.StringVar(value="All Supported")
        ctk.CTkOptionMenu(
            pattern_frame,
            values=list(self._FORMAT_LABELS.keys()),
            variable=self.format_var,
            width=185,
        ).pack(side="left", padx=(0, 6))
        self.pattern_entry = ctk.CTkEntry(pattern_frame, placeholder_text="Optional filename filter")
        self.pattern_entry.pack(side="left", fill="x", expand=True, padx=(0, 6))
        self.regex_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(pattern_frame, text="Regex", variable=self.regex_var, width=68).pack(side="left", padx=4)
        self.recursive_var = ctk.BooleanVar(value=True)
        ctk.CTkCheckBox(pattern_frame, text="Subfolders", variable=self.recursive_var, width=92).pack(side="left", padx=(0, 8))

        # Output base directory (optional)
        out_dir_frame = ctk.CTkFrame(body)
        out_dir_frame.pack(pady=3, fill="x", padx=6)
        ctk.CTkLabel(out_dir_frame, text="Output Folder:", width=135, anchor="w", font=("Roboto", 14)).pack(side="left", padx=8)
        self.output_entry = ctk.CTkEntry(out_dir_frame, placeholder_text="Optional base dir (default: source folder)")
        self.output_entry.pack(side="left", fill="x", expand=True, padx=(0, 6))
        ctk.CTkButton(out_dir_frame, text="Browse", width=80, command=lambda: self.browse_directory(self.output_entry)).pack(side="left", padx=(3, 8))

        # Output naming / subfolder options
        out_opts = ctk.CTkFrame(body)
        out_opts.pack(pady=3, fill="x", padx=6)
        ctk.CTkLabel(out_opts, text="Unlocked Output:", width=135, anchor="w", font=("Roboto", 14)).pack(side="left", padx=8)
        self.out_subfolder_entry = ctk.CTkEntry(out_opts, placeholder_text="Subfolder (e.g. unlocked)")
        self.out_subfolder_entry.insert(0, "unlocked")
        self.out_subfolder_entry.pack(side="left", fill="x", expand=True, padx=3)
        self.out_prefix_entry = ctk.CTkEntry(out_opts, placeholder_text="Prefix")
        self.out_prefix_entry.pack(side="left", fill="x", expand=True, padx=3)
        self.out_suffix_entry = ctk.CTkEntry(out_opts, placeholder_text="Suffix")
        self.out_suffix_entry.pack(side="left", fill="x", expand=True, padx=(3, 8))

        # Original file handling options
        orig_opts = ctk.CTkFrame(body)
        orig_opts.pack(pady=3, fill="x", padx=6)
        ctk.CTkLabel(orig_opts, text="Original Files:", width=135, anchor="w", font=("Roboto", 14)).pack(side="left", padx=8)
        self.orig_subfolder_entry = ctk.CTkEntry(orig_opts, placeholder_text="Subfolder (e.g. originals)")
        self.orig_subfolder_entry.pack(side="left", fill="x", expand=True, padx=3)
        self.orig_prefix_entry = ctk.CTkEntry(orig_opts, placeholder_text="Prefix")
        self.orig_prefix_entry.pack(side="left", fill="x", expand=True, padx=3)
        self.orig_suffix_entry = ctk.CTkEntry(orig_opts, placeholder_text="Suffix")
        self.orig_suffix_entry.pack(side="left", fill="x", expand=True, padx=(3, 8))

        # Passwords file (optional)
        pw_file_frame = ctk.CTkFrame(body)
        pw_file_frame.pack(pady=3, fill="x", padx=6)
        ctk.CTkLabel(pw_file_frame, text="Passwords File:", width=135, anchor="w", font=("Roboto", 14)).pack(side="left", padx=8)
        self.pw_file_entry = ctk.CTkEntry(pw_file_frame, placeholder_text="Optional .txt (one password per line)")
        self.pw_file_entry.pack(side="left", fill="x", expand=True, padx=(0, 6))
        ctk.CTkButton(pw_file_frame, text="Browse", width=80, command=lambda: self.browse_file(self.pw_file_entry)).pack(side="left", padx=(3, 8))

        # Inline candidate passwords
        pw_box_frame = ctk.CTkFrame(body)
        pw_box_frame.pack(pady=3, fill="x", padx=6)
        ctk.CTkLabel(pw_box_frame, text="Passwords (1/line):", width=135, anchor="nw", font=("Roboto", 14)).pack(side="left", padx=8, pady=6)
        self.pw_textbox = ctk.CTkTextbox(pw_box_frame, height=64, border_width=1, border_color="#99aebb")
        self.pw_textbox.pack(side="left", fill="x", expand=True, padx=(0, 8), pady=4)

        # Bounded phrase-combination builder (optional)
        phrase_frame = ctk.CTkFrame(body)
        phrase_frame.pack(pady=3, fill="x", padx=6)
        ctk.CTkLabel(phrase_frame, text="Phrase Tokens:", width=135, anchor="w", font=("Roboto", 14)).pack(side="left", padx=8)
        self.phrase_tokens_entry = ctk.CTkEntry(
            phrase_frame,
            placeholder_text="Optional fragments, comma-separated (e.g. worker, 2022, !)",
        )
        self.phrase_tokens_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))

        phrase_opts = ctk.CTkFrame(body)
        phrase_opts.pack(pady=3, fill="x", padx=6)
        ctk.CTkLabel(phrase_opts, text="Phrase Options:", width=135, anchor="w", font=("Roboto", 14)).pack(side="left", padx=8)
        self.phrase_min_entry = ctk.CTkEntry(phrase_opts, width=48, placeholder_text="Min")
        self.phrase_min_entry.insert(0, "1")
        self.phrase_min_entry.pack(side="left", padx=3)
        ctk.CTkLabel(phrase_opts, text="to", font=("Roboto", 14)).pack(side="left", padx=2)
        self.phrase_max_entry = ctk.CTkEntry(phrase_opts, width=48, placeholder_text="Max")
        self.phrase_max_entry.insert(0, "3")
        self.phrase_max_entry.pack(side="left", padx=3)
        self.phrase_sep_entry = ctk.CTkEntry(phrase_opts, width=90, placeholder_text="Sep (- _)")
        self.phrase_sep_entry.pack(side="left", padx=4)
        self.phrase_cap_entry = ctk.CTkEntry(phrase_opts, width=72, placeholder_text="Cap")
        self.phrase_cap_entry.insert(0, "500")
        self.phrase_cap_entry.pack(side="left", padx=4)
        self.phrase_title_var = ctk.BooleanVar(value=True)
        ctk.CTkCheckBox(phrase_opts, text="Title Case", variable=self.phrase_title_var).pack(side="left", padx=(6, 8))

        # Options + Run row
        opts_frame = ctk.CTkFrame(body, fg_color="transparent")
        opts_frame.pack(pady=5, fill="x", padx=6)
        self.extract_archives_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(opts_frame, text="Extract Archives", variable=self.extract_archives_var).pack(side="left", padx=(8, 10))
        self.replace_orig_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(opts_frame, text="Replace Original", variable=self.replace_orig_var).pack(side="left", padx=(0, 10))
        self.check_only_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(opts_frame, text="Print Password Only", variable=self.check_only_var).pack(side="left", padx=(0, 10))
        self.mask_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(opts_frame, text="Mask", variable=self.mask_var, width=64).pack(side="left", padx=(0, 8))
        ctk.CTkButton(opts_frame, text="Unlock Files", command=self.run_unlock).pack(side="right", padx=8)

        # Results
        self.results_textbox = ctk.CTkTextbox(body, height=150, border_width=1, border_color="#99aebb")
        self.results_textbox.pack(pady=(4, 6), padx=6, fill="both", expand=True)

    def run_unlock(self):
        target_path = self.target_entry.get().strip()
        if not target_path:
            self.handle_error("Please select a target file or folder.")
            return

        passwords_file = self.pw_file_entry.get().strip() or None
        raw_pws = self.pw_textbox.get("1.0", "end").strip()
        inline_passwords = [line for line in raw_pws.splitlines() if line] if raw_pws else None
        phrase_tokens = self.phrase_tokens_entry.get().strip() or None
        try:
            phrase_min = int(self.phrase_min_entry.get().strip() or "1")
            phrase_max = int(self.phrase_max_entry.get().strip() or "3")
            phrase_cap = int(self.phrase_cap_entry.get().strip() or "500")
        except ValueError:
            self.handle_error("Phrase Min, Max, and Cap must be integers.")
            return
        phrase_sep = self.phrase_sep_entry.get().strip()
        phrase_title_case = self.phrase_title_var.get()
        formats = self._FORMAT_LABELS.get(self.format_var.get(), "all")
        output_dir = self.output_entry.get().strip() or None
        output_subfolder = self.out_subfolder_entry.get().strip()
        output_prefix = self.out_prefix_entry.get()
        output_suffix = self.out_suffix_entry.get()
        original_subfolder = self.orig_subfolder_entry.get().strip()
        original_prefix = self.orig_prefix_entry.get()
        original_suffix = self.orig_suffix_entry.get()
        replace_original = self.replace_orig_var.get()
        extract_archives = self.extract_archives_var.get()
        check_only = self.check_only_var.get()
        mask_passwords = self.mask_var.get()
        pattern = self.pattern_entry.get().strip()
        use_regex = self.regex_var.get()
        recursive = self.recursive_var.get()

        self.results_textbox.delete("1.0", "end")
        self.results_textbox.insert("end", "Processing...\n")

        def _task():
            report = unlock_files(
                target_path=target_path,
                passwords_file=passwords_file,
                passwords=inline_passwords,
                phrase_tokens=phrase_tokens,
                phrase_min_parts=phrase_min,
                phrase_max_parts=phrase_max,
                phrase_separators=phrase_sep,
                phrase_title_case=phrase_title_case,
                phrase_max_candidates=phrase_cap,
                formats=formats,
                output_dir=output_dir,
                output_subfolder=output_subfolder,
                output_prefix=output_prefix,
                output_suffix=output_suffix,
                original_subfolder=original_subfolder,
                original_prefix=original_prefix,
                original_suffix=original_suffix,
                replace_original=replace_original,
                extract_archives=extract_archives,
                recursive=recursive,
                pattern=pattern,
                use_regex=use_regex,
                check_only=check_only,
                mask_passwords=mask_passwords,
            )
            text = "\n".join(report.format_lines(mask_passwords=mask_passwords)) + "\n"
            self.after(0, lambda: self._set_results(text))

        self.run_in_thread(_task)

    def _set_results(self, text: str):
        self.results_textbox.delete("1.0", "end")
        self.results_textbox.insert("end", text)
        self.results_textbox.see("end")


PdfUnlockerFrame = FileUnlockerFrame


class PermutationFrame(BaseFrame):
    """GUI frame for generating permutations with in-place input string scrambling."""

    def __init__(self, parent):
        super().__init__(parent)

        ctk.CTkLabel(self, text="Permutation", font=("Roboto", 24)).pack(pady=(10, 6))

        in_frame = ctk.CTkFrame(self)
        in_frame.pack(pady=6, fill="x", padx=20)
        ctk.CTkLabel(in_frame, text="Input String:", width=120, anchor="w", font=("Roboto", 14)).pack(side="left", padx=8)
        self.input_entry = ctk.CTkEntry(in_frame, placeholder_text="Leave empty for PERMUTATION_DEFAULT")
        self.input_entry.pack(side="left", fill="x", expand=True, padx=(0, 6))
        ctk.CTkButton(
            in_frame,
            text="Scramble Input",
            width=120,
            border_width=1,
            border_color="#99aebb",
            command=self.scramble_input,
        ).pack(side="left", padx=(0, 8))

        cnt_frame = ctk.CTkFrame(self)
        cnt_frame.pack(pady=6, fill="x", padx=20)
        ctk.CTkLabel(cnt_frame, text="Count:", width=120, anchor="w", font=("Roboto", 14)).pack(side="left", padx=8)
        self.count_entry = ctk.CTkEntry(cnt_frame, width=100)
        self.count_entry.insert(0, "10")
        self.count_entry.pack(side="left", padx=(0, 12))
        ctk.CTkButton(cnt_frame, text="Generate", command=self.run_generate).pack(side="right", padx=8)

        self.results_textbox = ctk.CTkTextbox(self, height=220, border_width=1, border_color="#99aebb")
        self.results_textbox.pack(pady=10, padx=20, fill="both", expand=True)

    def scramble_input(self):
        current = self.input_entry.get()
        if not current:
            current = os.getenv("PERMUTATION_DEFAULT", "")
        if not current:
            self.handle_error("Enter an input string (or set PERMUTATION_DEFAULT) to scramble.")
            return
        scrambled = scramble_input_string(current)
        self.input_entry.delete(0, "end")
        self.input_entry.insert(0, scrambled)
        self.save_current_state()
        self.parent.update_status("Scrambled input string (same unique character set)")

    def run_generate(self):
        raw_input = self.input_entry.get()
        try:
            count = int(self.count_entry.get().strip() or "10")
            if count < 1:
                raise ValueError
        except ValueError:
            self.handle_error("Count must be a positive integer.")
            return

        self.results_textbox.delete("1.0", "end")
        self.results_textbox.insert("end", "Generating...\n")

        def _task():
            results = generate_permutations(raw_input, count=count)
            text = "\n".join(results) + "\n"
            self.after(0, lambda: self._set_results(text))

        self.run_in_thread(_task)

    def _set_results(self, text: str):
        self.results_textbox.delete("1.0", "end")
        self.results_textbox.insert("end", text)
        self.results_textbox.see("end")


class DuplicateFinderFrame(BaseFrame):
    """Find and safely clean duplicate files by size and SHA-256."""

    def __init__(self, parent):
        super().__init__(parent)
        ctk.CTkLabel(self, text="Duplicate File Finder", font=("Roboto", 22, "bold")).pack(pady=(10, 6))

        dir_row = ctk.CTkFrame(self, fg_color="transparent")
        dir_row.pack(fill="x", padx=20, pady=4)
        ctk.CTkLabel(dir_row, text="Directory:", width=110, anchor="w", font=("Roboto", 14)).pack(side="left")
        self.dir_entry = ctk.CTkEntry(dir_row)
        self.dir_entry.pack(side="left", fill="x", expand=True, padx=6)
        self.enable_path_drop(self.dir_entry)
        ctk.CTkButton(dir_row, text="Browse", width=90, command=lambda: self.browse_directory(self.dir_entry)).pack(side="left")

        opts_row = ctk.CTkFrame(self, fg_color="transparent")
        opts_row.pack(fill="x", padx=20, pady=4)
        self.recursive_var = ctk.BooleanVar(value=True)
        ctk.CTkCheckBox(opts_row, text="Recursive", variable=self.recursive_var, font=("Roboto", 14)).pack(side="left", padx=(0, 14))
        ctk.CTkLabel(opts_row, text="Action:", font=("Roboto", 14)).pack(side="left", padx=(0, 4))
        self.mode_var = ctk.StringVar(value="preview")
        ctk.CTkOptionMenu(opts_row, values=["preview", "quarantine", "delete"], variable=self.mode_var, width=120).pack(side="left", padx=(0, 12))
        ctk.CTkLabel(opts_row, text="Keep:", font=("Roboto", 14)).pack(side="left", padx=(0, 4))
        self.keep_var = ctk.StringVar(value="oldest")
        ctk.CTkOptionMenu(opts_row, values=["oldest", "newest", "shortest_path"], variable=self.keep_var, width=130).pack(side="left")

        self.attach_progress_controls()
        ctk.CTkButton(self, text="Scan / Run", border_width=1, border_color="#99aebb", command=self.run_scan).pack(pady=6)

        self.results_textbox = ctk.CTkTextbox(self, font=("Roboto", 14))
        self.results_textbox.pack(fill="both", expand=True, padx=20, pady=(4, 12))

    def run_scan(self):
        directory = self.dir_entry.get().strip()
        if not directory:
            self.handle_error("Please select a directory.")
            return
        mode = self.mode_var.get()
        if mode == "delete":
            if not messagebox.askyesno("Confirm Delete", "Permanently delete duplicate files (keeping one copy per group)?"):
                return
        self.results_textbox.delete("1.0", "end")
        self.results_textbox.insert("end", "Scanning...\n")

        def _task():
            report = clean_duplicates(
                directory=directory,
                recursive=self.recursive_var.get(),
                mode=mode,
                keep=self.keep_var.get(),
                cancel_event=self.cancel_event,
                progress_callback=self.update_progress,
            )
            lines = [
                f"Scanned: {report.scanned_files} files | Duplicate groups: {len(report.groups)} | Extra copies: {report.duplicate_file_count} | Reclaimable: {report.reclaimable_bytes:,} bytes",
            ]
            if report.cancelled:
                lines.append("Status: Cancelled")
            for idx, grp in enumerate(report.groups[:100], start=1):
                lines.append(f"\n[{idx}] {grp.size:,} B (sha256:{grp.sha256[:12]}...) keep={grp.kept_file}")
                for fpath in grp.files:
                    tag = "KEEP" if fpath == grp.kept_file else ("REMOVED" if fpath in grp.removed_files else "DUP")
                    lines.append(f"  - [{tag}] {fpath}")
            if report.errors:
                lines.append("\nErrors:\n" + "\n".join(report.errors))
            self.after(0, lambda: self._set_results("\n".join(lines) + "\n"))

        self.run_in_thread(_task)

    def _set_results(self, text: str):
        self.results_textbox.delete("1.0", "end")
        self.results_textbox.insert("end", text)


class ArchiveCreatorFrame(BaseFrame):
    """Create ZIP (AES-256) or 7z archives with optional password protection."""

    def __init__(self, parent):
        super().__init__(parent)
        ctk.CTkLabel(self, text="Archive Creator", font=("Roboto", 22, "bold")).pack(pady=(10, 6))

        src_row = ctk.CTkFrame(self, fg_color="transparent")
        src_row.pack(fill="x", padx=20, pady=4)
        ctk.CTkLabel(src_row, text="Source:", width=110, anchor="w", font=("Roboto", 14)).pack(side="left")
        self.src_entry = ctk.CTkEntry(src_row)
        self.src_entry.pack(side="left", fill="x", expand=True, padx=6)
        self.enable_path_drop(self.src_entry)
        ctk.CTkButton(src_row, text="File", width=70, command=lambda: self.browse_file(self.src_entry)).pack(side="left", padx=(0, 4))
        ctk.CTkButton(src_row, text="Folder", width=70, command=lambda: self.browse_directory(self.src_entry)).pack(side="left")

        out_row = ctk.CTkFrame(self, fg_color="transparent")
        out_row.pack(fill="x", padx=20, pady=4)
        ctk.CTkLabel(out_row, text="Output (opt):", width=110, anchor="w", font=("Roboto", 14)).pack(side="left")
        self.out_entry = ctk.CTkEntry(out_row, placeholder_text="Leave blank for <source>.zip / .7z")
        self.out_entry.pack(side="left", fill="x", expand=True, padx=6)
        self.enable_path_drop(self.out_entry)

        opts_row = ctk.CTkFrame(self, fg_color="transparent")
        opts_row.pack(fill="x", padx=20, pady=4)
        ctk.CTkLabel(opts_row, text="Format:", width=110, anchor="w", font=("Roboto", 14)).pack(side="left")
        self.format_var = ctk.StringVar(value="zip")
        ctk.CTkOptionMenu(opts_row, values=["zip", "7z"], variable=self.format_var, width=100).pack(side="left", padx=6)
        ctk.CTkLabel(opts_row, text="Password (opt):", font=("Roboto", 14)).pack(side="left", padx=(12, 6))
        self.password_entry = ctk.CTkEntry(opts_row, show="*", placeholder_text="Optional AES/7z password")
        self.password_entry.pack(side="left", fill="x", expand=True)

        self.attach_progress_controls()
        ctk.CTkButton(self, text="Create Archive", border_width=1, border_color="#99aebb", command=self.run_create).pack(pady=6)

        self.results_textbox = ctk.CTkTextbox(self, font=("Roboto", 14))
        self.results_textbox.pack(fill="both", expand=True, padx=20, pady=(4, 12))

    def run_create(self):
        src = self.src_entry.get().strip()
        if not src:
            self.handle_error("Please select a source file or folder.")
            return
        out = self.out_entry.get().strip() or None
        fmt = self.format_var.get()
        pw = self.password_entry.get()

        def _task():
            dest = create_archive(
                source_path=src,
                output_path=out,
                archive_format=fmt,
                password=pw,
                cancel_event=self.cancel_event,
                progress_callback=self.update_progress,
            )
            self.after(0, lambda: self.results_textbox.insert("end", f"Created: {dest}\n"))

        self.run_in_thread(_task)


class ChecksumVerifierFrame(BaseFrame):
    """Compute and verify MD5/SHA-1/SHA-256/SHA-512 checksums."""

    def __init__(self, parent):
        super().__init__(parent)
        ctk.CTkLabel(self, text="Checksum Calculator & Verifier", font=("Roboto", 22, "bold")).pack(pady=(10, 6))

        f_row = ctk.CTkFrame(self, fg_color="transparent")
        f_row.pack(fill="x", padx=20, pady=4)
        ctk.CTkLabel(f_row, text="Target File:", width=120, anchor="w", font=("Roboto", 14)).pack(side="left")
        self.file_entry = ctk.CTkEntry(f_row)
        self.file_entry.pack(side="left", fill="x", expand=True, padx=6)
        self.enable_path_drop(self.file_entry)
        ctk.CTkButton(f_row, text="Browse", width=90, command=lambda: self.browse_file(self.file_entry)).pack(side="left")

        h_row = ctk.CTkFrame(self, fg_color="transparent")
        h_row.pack(fill="x", padx=20, pady=4)
        ctk.CTkLabel(h_row, text="Expected Hash:", width=120, anchor="w", font=("Roboto", 14)).pack(side="left")
        self.expected_entry = ctk.CTkEntry(h_row, placeholder_text="Optional hex digest to verify against")
        self.expected_entry.pack(side="left", fill="x", expand=True, padx=6)

        c_row = ctk.CTkFrame(self, fg_color="transparent")
        c_row.pack(fill="x", padx=20, pady=4)
        ctk.CTkLabel(c_row, text="Compare File:", width=120, anchor="w", font=("Roboto", 14)).pack(side="left")
        self.compare_entry = ctk.CTkEntry(c_row, placeholder_text="Optional second file to compare")
        self.compare_entry.pack(side="left", fill="x", expand=True, padx=6)
        self.enable_path_drop(self.compare_entry)
        ctk.CTkButton(c_row, text="Browse", width=90, command=lambda: self.browse_file(self.compare_entry)).pack(side="left")

        btn_row = ctk.CTkFrame(self, fg_color="transparent")
        btn_row.pack(pady=6)
        ctk.CTkButton(btn_row, text="Compute All Hashes", border_width=1, border_color="#99aebb", command=self.run_compute).pack(side="left", padx=6)
        ctk.CTkButton(btn_row, text="Verify Match", border_width=1, border_color="#99aebb", command=self.run_verify).pack(side="left", padx=6)

        self.results_textbox = ctk.CTkTextbox(self, font=("Roboto", 14))
        self.results_textbox.pack(fill="both", expand=True, padx=20, pady=(4, 12))

    def run_compute(self):
        fpath = self.file_entry.get().strip()
        if not fpath:
            self.handle_error("Please select a target file.")
            return

        def _task():
            digests = compute_checksums(fpath)
            text = f"File: {fpath}\n" + "\n".join(f"  {k.upper():<7}: {v}" for k, v in digests.items()) + "\n"
            self.after(0, lambda: self._set_results(text))

        self.run_in_thread(_task)

    def run_verify(self):
        fpath = self.file_entry.get().strip()
        if not fpath:
            self.handle_error("Please select a target file.")
            return
        expected = self.expected_entry.get().strip() or None
        compare_path = self.compare_entry.get().strip() or None

        def _task():
            res = verify_file_checksum(fpath, expected_hash=expected, compare_file_path=compare_path)
            status = "MATCH" if res.matched else "MISMATCH"
            text = (
                f"[{status}] ({res.algorithm.upper()})\n"
                f"  Actual  : {res.actual_digest}\n"
                f"  Expected: {res.expected_digest}\n"
            )
            self.after(0, lambda: self._set_results(text))

        self.run_in_thread(_task)

    def _set_results(self, text: str):
        self.results_textbox.delete("1.0", "end")
        self.results_textbox.insert("end", text)


class MetadataStripperFrame(BaseFrame):
    """Inspect and strip EXIF/container metadata from images, audio, and video."""

    def __init__(self, parent):
        super().__init__(parent)
        ctk.CTkLabel(self, text="EXIF & Media Metadata Stripper", font=("Roboto", 22, "bold")).pack(pady=(10, 6))

        t_row = ctk.CTkFrame(self, fg_color="transparent")
        t_row.pack(fill="x", padx=20, pady=4)
        ctk.CTkLabel(t_row, text="File / Folder:", width=110, anchor="w", font=("Roboto", 14)).pack(side="left")
        self.target_entry = ctk.CTkEntry(t_row)
        self.target_entry.pack(side="left", fill="x", expand=True, padx=6)
        self.enable_path_drop(self.target_entry)
        ctk.CTkButton(t_row, text="File", width=70, command=lambda: self.browse_file(self.target_entry)).pack(side="left", padx=(0, 4))
        ctk.CTkButton(t_row, text="Folder", width=70, command=lambda: self.browse_directory(self.target_entry)).pack(side="left")

        o_row = ctk.CTkFrame(self, fg_color="transparent")
        o_row.pack(fill="x", padx=20, pady=4)
        ctk.CTkLabel(o_row, text="Output Dir:", width=110, anchor="w", font=("Roboto", 14)).pack(side="left")
        self.out_entry = ctk.CTkEntry(o_row, placeholder_text="Optional (defaults to *_clean beside source)")
        self.out_entry.pack(side="left", fill="x", expand=True, padx=6)
        self.enable_path_drop(self.out_entry)
        ctk.CTkButton(o_row, text="Browse", width=90, command=lambda: self.browse_directory(self.out_entry)).pack(side="left")

        opt_row = ctk.CTkFrame(self, fg_color="transparent")
        opt_row.pack(fill="x", padx=20, pady=4)
        self.in_place_var = ctk.BooleanVar(value=False)
        self.recursive_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(opt_row, text="Replace In-Place", variable=self.in_place_var, font=("Roboto", 14)).pack(side="left", padx=(0, 14))
        ctk.CTkCheckBox(opt_row, text="Recursive", variable=self.recursive_var, font=("Roboto", 14)).pack(side="left")

        self.attach_progress_controls()
        btn_row = ctk.CTkFrame(self, fg_color="transparent")
        btn_row.pack(pady=6)
        ctk.CTkButton(btn_row, text="Inspect File", border_width=1, border_color="#99aebb", command=self.run_inspect).pack(side="left", padx=6)
        ctk.CTkButton(btn_row, text="Strip Metadata", border_width=1, border_color="#99aebb", command=self.run_strip).pack(side="left", padx=6)

        self.results_textbox = ctk.CTkTextbox(self, font=("Roboto", 14))
        self.results_textbox.pack(fill="both", expand=True, padx=20, pady=(4, 12))

    def run_inspect(self):
        target = self.target_entry.get().strip()
        if not target:
            self.handle_error("Please select a file to inspect.")
            return

        def _task():
            info = inspect_metadata(target)
            import json as _json
            self.after(0, lambda: self._set_results(_json.dumps(info, indent=2) + "\n"))

        self.run_in_thread(_task)

    def run_strip(self):
        target = self.target_entry.get().strip()
        if not target:
            self.handle_error("Please select a file or folder.")
            return
        out_dir = self.out_entry.get().strip() or None

        def _task():
            report = batch_strip_metadata(
                target_path=target,
                output_dir=out_dir,
                in_place=self.in_place_var.get(),
                recursive=self.recursive_var.get(),
                cancel_event=self.cancel_event,
                progress_callback=self.update_progress,
            )
            lines = [f"Processed: {len(report.processed)} | Errors: {len(report.errors)}"]
            lines.extend(f"  OK: {p}" for p in report.processed[:50])
            lines.extend(f"  ERR: {e}" for e in report.errors)
            self.after(0, lambda: self._set_results("\n".join(lines) + "\n"))

        self.run_in_thread(_task)

    def _set_results(self, text: str):
        self.results_textbox.delete("1.0", "end")
        self.results_textbox.insert("end", text)


class SubtitleAudioFrame(BaseFrame):
    """Convert LRC subtitles to VTT/SRT, extract audio from video, or mux subtitles."""

    def __init__(self, parent):
        super().__init__(parent)
        ctk.CTkLabel(self, text="Subtitle & Audio Extractor", font=("Roboto", 22, "bold")).pack(pady=(10, 6))

        mode_row = ctk.CTkFrame(self, fg_color="transparent")
        mode_row.pack(fill="x", padx=20, pady=4)
        ctk.CTkLabel(mode_row, text="Operation:", width=110, anchor="w", font=("Roboto", 14)).pack(side="left")
        self.op_var = ctk.StringVar(value="lrc_convert")
        ctk.CTkOptionMenu(
            mode_row,
            values=["lrc_convert", "extract_audio", "mux_subtitle"],
            variable=self.op_var,
            width=160,
        ).pack(side="left", padx=6)
        ctk.CTkLabel(mode_row, text="Format:", font=("Roboto", 14)).pack(side="left", padx=(12, 4))
        self.fmt_entry = ctk.CTkEntry(mode_row, width=90)
        self.fmt_entry.insert(0, "vtt")
        self.fmt_entry.pack(side="left")

        p_row = ctk.CTkFrame(self, fg_color="transparent")
        p_row.pack(fill="x", padx=20, pady=4)
        ctk.CTkLabel(p_row, text="Input Path:", width=110, anchor="w", font=("Roboto", 14)).pack(side="left")
        self.input_entry = ctk.CTkEntry(p_row)
        self.input_entry.pack(side="left", fill="x", expand=True, padx=6)
        self.enable_path_drop(self.input_entry)
        ctk.CTkButton(p_row, text="File", width=70, command=lambda: self.browse_file(self.input_entry)).pack(side="left", padx=(0, 4))
        ctk.CTkButton(p_row, text="Folder", width=70, command=lambda: self.browse_directory(self.input_entry)).pack(side="left")

        s_row = ctk.CTkFrame(self, fg_color="transparent")
        s_row.pack(fill="x", padx=20, pady=4)
        ctk.CTkLabel(s_row, text="Subtitle (mux):", width=110, anchor="w", font=("Roboto", 14)).pack(side="left")
        self.sub_entry = ctk.CTkEntry(s_row, placeholder_text="Only used for mux_subtitle (.srt/.vtt)")
        self.sub_entry.pack(side="left", fill="x", expand=True, padx=6)
        self.enable_path_drop(self.sub_entry)
        ctk.CTkButton(s_row, text="Browse", width=90, command=lambda: self.browse_file(self.sub_entry)).pack(side="left")

        ctk.CTkButton(self, text="Run", border_width=1, border_color="#99aebb", command=self.run_tool).pack(pady=6)

        self.results_textbox = ctk.CTkTextbox(self, font=("Roboto", 14))
        self.results_textbox.pack(fill="both", expand=True, padx=20, pady=(4, 12))

    def run_tool(self):
        op = self.op_var.get()
        src = self.input_entry.get().strip()
        fmt = self.fmt_entry.get().strip() or "vtt"
        sub = self.sub_entry.get().strip()
        if not src:
            self.handle_error("Please provide an input path.")
            return

        def _task():
            if op == "lrc_convert":
                if os.path.isdir(src):
                    outs = batch_lrc_convert(src, output_format=fmt)
                    msg = f"Converted {len(outs)} file(s):\n" + "\n".join(outs)
                else:
                    out = convert_lrc_file(src, output_format=fmt)
                    msg = f"Converted: {out}"
            elif op == "extract_audio":
                out = extract_audio(src, output_format=fmt if fmt != "vtt" else "mp3")
                msg = f"Extracted audio: {out}"
            else:
                out = mux_subtitle(src, sub)
                msg = f"Muxed subtitle: {out}"
            self.after(0, lambda: self.results_textbox.insert("end", msg + "\n"))

        self.run_in_thread(_task)


class FormatConverterFrame(BaseFrame):
    """Convert JSON/YAML/CSV, Base64/URL encode/decode, and preview regex replacements."""

    def __init__(self, parent):
        super().__init__(parent)
        ctk.CTkLabel(self, text="Format Converter & Regex Tester", font=("Roboto", 22, "bold")).pack(pady=(10, 6))

        ctrl_row = ctk.CTkFrame(self, fg_color="transparent")
        ctrl_row.pack(fill="x", padx=20, pady=4)
        self.mode_var = ctk.StringVar(value="structured")
        ctk.CTkOptionMenu(ctrl_row, values=["structured", "encoding", "regex"], variable=self.mode_var, width=120).pack(side="left", padx=(0, 8))
        self.src_fmt_var = ctk.StringVar(value="json")
        ctk.CTkOptionMenu(ctrl_row, values=["json", "yaml", "csv"], variable=self.src_fmt_var, width=90).pack(side="left", padx=4)
        ctk.CTkLabel(ctrl_row, text="->", font=("Roboto", 14)).pack(side="left", padx=2)
        self.dst_fmt_var = ctk.StringVar(value="yaml")
        ctk.CTkOptionMenu(ctrl_row, values=["yaml", "json", "csv"], variable=self.dst_fmt_var, width=90).pack(side="left", padx=4)
        self.enc_var = ctk.StringVar(value="base64_encode")
        ctk.CTkOptionMenu(ctrl_row, values=["base64_encode", "base64_decode", "url_encode", "url_decode"], variable=self.enc_var, width=140).pack(side="left", padx=8)
        ctk.CTkButton(ctrl_row, text="Run", border_width=1, border_color="#99aebb", width=90, command=self.run_transform).pack(side="right")

        rx_row = ctk.CTkFrame(self, fg_color="transparent")
        rx_row.pack(fill="x", padx=20, pady=4)
        ctk.CTkLabel(rx_row, text="Regex:", font=("Roboto", 14)).pack(side="left")
        self.regex_pattern_entry = ctk.CTkEntry(rx_row, placeholder_text="Pattern (for regex mode)")
        self.regex_pattern_entry.pack(side="left", fill="x", expand=True, padx=6)
        self.regex_replace_entry = ctk.CTkEntry(rx_row, placeholder_text="Replacement")
        self.regex_replace_entry.pack(side="left", fill="x", expand=True, padx=6)
        self.regex_icase_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(rx_row, text="Ignore Case", variable=self.regex_icase_var, font=("Roboto", 14)).pack(side="left")

        panes = ctk.CTkFrame(self, fg_color="transparent")
        panes.pack(fill="both", expand=True, padx=20, pady=(4, 12))
        self.input_textbox = ctk.CTkTextbox(panes, font=("Roboto", 14))
        self.input_textbox.pack(side="left", fill="both", expand=True, padx=(0, 6))
        self.results_textbox = ctk.CTkTextbox(panes, font=("Roboto", 14))
        self.results_textbox.pack(side="left", fill="both", expand=True, padx=(6, 0))

    def run_transform(self):
        raw = self.input_textbox.get("1.0", "end").rstrip("\n")
        mode = self.mode_var.get()
        try:
            if mode == "structured":
                out = convert_structured_text(raw, self.src_fmt_var.get(), self.dst_fmt_var.get())
            elif mode == "encoding":
                out = transform_encoding(raw, self.enc_var.get())
            else:
                res = regex_preview_replace(
                    raw,
                    pattern=self.regex_pattern_entry.get(),
                    replacement=self.regex_replace_entry.get(),
                    ignore_case=self.regex_icase_var.get(),
                )
                out = f"Matches ({res['match_count']}): {res['matches']}\n\n--- Replaced ---\n{res['replaced_text']}"
            self.results_textbox.delete("1.0", "end")
            self.results_textbox.insert("1.0", out)
            self.save_current_state()
        except Exception as exc:
            self.handle_error(exc)


class ConnectionMonitorFrame(BaseFrame):
    """Continuously ping targets and record disconnection events."""

    def __init__(self, parent):
        super().__init__(parent)
        ctk.CTkLabel(self, text="Connection Monitor", font=("Roboto", 22, "bold")).pack(pady=(10, 6))

        t_row = ctk.CTkFrame(self, fg_color="transparent")
        t_row.pack(fill="x", padx=20, pady=4)
        ctk.CTkLabel(t_row, text="Ping Targets:", width=110, anchor="w", font=("Roboto", 14)).pack(side="left")
        self.targets_entry = ctk.CTkEntry(t_row)
        self.targets_entry.insert(0, "8.8.8.8, 1.1.1.1, 8.8.4.4")
        self.targets_entry.pack(side="left", fill="x", expand=True, padx=6)

        opt_row = ctk.CTkFrame(self, fg_color="transparent")
        opt_row.pack(fill="x", padx=20, pady=4)
        ctk.CTkLabel(opt_row, text="Interval (s):", width=110, anchor="w", font=("Roboto", 14)).pack(side="left")
        self.interval_entry = ctk.CTkEntry(opt_row, width=80)
        self.interval_entry.insert(0, "1.0")
        self.interval_entry.pack(side="left", padx=6)
        ctk.CTkLabel(opt_row, text="Log File:", font=("Roboto", 14)).pack(side="left", padx=(12, 4))
        self.log_file_entry = ctk.CTkEntry(opt_row)
        self.log_file_entry.insert(0, "disconnect_log.txt")
        self.log_file_entry.pack(side="left", fill="x", expand=True, padx=6)
        self.enable_path_drop(self.log_file_entry)

        self.attach_progress_controls()
        btn_row = ctk.CTkFrame(self, fg_color="transparent")
        btn_row.pack(pady=6)
        ctk.CTkButton(btn_row, text="Start Monitoring", border_width=1, border_color="#99aebb", command=self.start_monitoring).pack(side="left", padx=6)
        ctk.CTkButton(btn_row, text="Stop", border_width=1, border_color="#99aebb", command=self.cancel_task).pack(side="left", padx=6)

        self.live_status_label = ctk.CTkLabel(self, text="Status: Idle", font=("Roboto", 14, "bold"))
        self.live_status_label.pack(pady=(2, 4))

        self.results_textbox = ctk.CTkTextbox(self, font=("Roboto", 14))
        self.results_textbox.pack(fill="both", expand=True, padx=20, pady=(4, 12))

    def start_monitoring(self):
        targets = self.targets_entry.get().strip() or "8.8.8.8, 1.1.1.1, 8.8.4.4"
        try:
            interval = max(0.2, float(self.interval_entry.get().strip() or "1.0"))
        except ValueError:
            self.handle_error("Interval must be a positive number.")
            return
        log_file = self.log_file_entry.get().strip() or None
        self.results_textbox.delete("1.0", "end")
        self.results_textbox.insert("end", f"Monitoring: {targets} (every {interval}s)\n")

        def _on_event(msg: str):
            self.after(0, lambda m=msg: self.results_textbox.insert("end", m + "\n"))

        def _on_status(stats):
            state = "CONNECTED" if stats.is_healthy else "DISCONNECTED"
            text = f"Status: {state} | Checks: {stats.total_checks} | Uptime: {int(stats.uptime_seconds)}s"
            self.after(0, lambda t=text: self.live_status_label.configure(text=t))

        def _task():
            monitor_connection(
                targets=targets,
                interval_seconds=interval,
                log_file=log_file,
                cancel_event=self.cancel_event,
                on_event=_on_event,
                on_status=_on_status,
            )

        self.run_in_thread(_task)


class ListDiffFrame(BaseFrame):
    """Compare lines or regex-extracted items across two or more files."""

    def __init__(self, parent):
        super().__init__(parent)
        ctk.CTkLabel(self, text="List / Set Diff (Compare Files)", font=("Roboto", 22, "bold")).pack(pady=(10, 6))

        dir_row = ctk.CTkFrame(self, fg_color="transparent")
        dir_row.pack(fill="x", padx=20, pady=4)
        ctk.CTkLabel(dir_row, text="Directory (opt):", width=120, anchor="w", font=("Roboto", 14)).pack(side="left")
        self.dir_entry = ctk.CTkEntry(dir_row, placeholder_text="Compare all matching files in folder")
        self.dir_entry.pack(side="left", fill="x", expand=True, padx=6)
        self.enable_path_drop(self.dir_entry)
        ctk.CTkButton(dir_row, text="Browse", width=90, command=lambda: self.browse_directory(self.dir_entry)).pack(side="left")

        files_row = ctk.CTkFrame(self, fg_color="transparent")
        files_row.pack(fill="x", padx=20, pady=4)
        ctk.CTkLabel(files_row, text="Or File Paths:", width=120, anchor="w", font=("Roboto", 14)).pack(side="left")
        self.files_entry = ctk.CTkEntry(files_row, placeholder_text="Comma-separated paths (if Directory is blank)")
        self.files_entry.pack(side="left", fill="x", expand=True, padx=6)
        ctk.CTkButton(files_row, text="Add File", width=90, command=self._append_file).pack(side="left")

        opt_row = ctk.CTkFrame(self, fg_color="transparent")
        opt_row.pack(fill="x", padx=20, pady=4)
        ctk.CTkLabel(opt_row, text="Extension:", width=120, anchor="w", font=("Roboto", 14)).pack(side="left")
        self.ext_entry = ctk.CTkEntry(opt_row, width=80)
        self.ext_entry.insert(0, ".html")
        self.ext_entry.pack(side="left", padx=6)
        ctk.CTkLabel(opt_row, text="Regex (opt):", font=("Roboto", 14)).pack(side="left", padx=(10, 4))
        self.regex_entry = ctk.CTkEntry(opt_row, placeholder_text='e.g. href="([^"]+)" (blank = compare lines)')
        self.regex_entry.pack(side="left", fill="x", expand=True, padx=6)

        ctk.CTkButton(self, text="Compare Sets", border_width=1, border_color="#99aebb", command=self.run_compare).pack(pady=6)

        self.results_textbox = ctk.CTkTextbox(self, font=("Roboto", 14))
        self.results_textbox.pack(fill="both", expand=True, padx=20, pady=(4, 12))

    def _append_file(self):
        path = filedialog.askopenfilename()
        if not path:
            return
        cur = self.files_entry.get().strip()
        self.files_entry.delete(0, "end")
        self.files_entry.insert(0, f"{cur}, {path}" if cur else path)

    def run_compare(self):
        directory = self.dir_entry.get().strip() or None
        raw_files = [p.strip() for p in self.files_entry.get().split(",") if p.strip()]
        ext = self.ext_entry.get().strip() or ".html"
        regex = self.regex_entry.get().strip() or None

        def _task():
            report = compare_file_sets(
                file_paths=None if directory else raw_files,
                directory=directory,
                extension=ext,
                regex_pattern=regex,
            )
            lines = [
                f"Compared {len(report.files)} files | Union: {report.total_union_count} | Common: {len(report.common_items)}",
            ]
            for fpath in report.files:
                missing = report.missing_by_file[fpath]
                unique = report.unique_by_file[fpath]
                lines.append(f"\n=== {os.path.basename(fpath)} ({fpath}) ===")
                lines.append(f"  Missing ({len(missing)}): {', '.join(missing[:30])}" + (" ..." if len(missing) > 30 else ""))
                lines.append(f"  Unique  ({len(unique)}): {', '.join(unique[:30])}" + (" ..." if len(unique) > 30 else ""))
            self.after(0, lambda: self._set_results("\n".join(lines) + "\n"))

        self.run_in_thread(_task)

    def _set_results(self, text: str):
        self.results_textbox.delete("1.0", "end")
        self.results_textbox.insert("end", text)


class ReminderTimerFrame(BaseFrame):
    """Cross-platform interval reminder timer with pause/resume and desktop notifications."""

    def __init__(self, parent):
        super().__init__(parent)
        self.pause_event = threading.Event()
        ctk.CTkLabel(self, text="Cross-Platform Reminder Timer", font=("Roboto", 22, "bold")).pack(pady=(10, 6))

        preset_row = ctk.CTkFrame(self, fg_color="transparent")
        preset_row.pack(fill="x", padx=20, pady=4)
        ctk.CTkLabel(preset_row, text="Preset:", width=110, anchor="w", font=("Roboto", 14)).pack(side="left")
        self.preset_var = ctk.StringVar(value="Work / Relax")
        ctk.CTkOptionMenu(
            preset_row,
            values=list(DEFAULT_PRESETS.keys()),
            variable=self.preset_var,
            command=self._apply_preset,
            width=220,
        ).pack(side="left", padx=6)
        ctk.CTkLabel(preset_row, text="Interval (min):", font=("Roboto", 14)).pack(side="left", padx=(12, 4))
        self.interval_min_entry = ctk.CTkEntry(preset_row, width=80)
        self.interval_min_entry.insert(0, "15")
        self.interval_min_entry.pack(side="left")

        rem_row = ctk.CTkFrame(self, fg_color="transparent")
        rem_row.pack(fill="x", padx=20, pady=4)
        ctk.CTkLabel(rem_row, text="Reminders:", width=110, anchor="w", font=("Roboto", 14)).pack(side="left")
        self.reminders_entry = ctk.CTkEntry(rem_row)
        self.reminders_entry.insert(0, "Work, Relax")
        self.reminders_entry.pack(side="left", fill="x", expand=True, padx=6)

        opt_row = ctk.CTkFrame(self, fg_color="transparent")
        opt_row.pack(fill="x", padx=20, pady=4)
        self.repeat_var = ctk.BooleanVar(value=True)
        self.desktop_notify_var = ctk.BooleanVar(value=True)
        ctk.CTkCheckBox(opt_row, text="Repeat Loop", variable=self.repeat_var, font=("Roboto", 14)).pack(side="left", padx=(0, 14))
        ctk.CTkCheckBox(opt_row, text="Desktop Notifications", variable=self.desktop_notify_var, font=("Roboto", 14)).pack(side="left")

        self.attach_progress_controls()
        btn_row = ctk.CTkFrame(self, fg_color="transparent")
        btn_row.pack(pady=6)
        ctk.CTkButton(btn_row, text="Start", border_width=1, border_color="#99aebb", width=90, command=self.start_timer).pack(side="left", padx=6)
        self.pause_button = ctk.CTkButton(btn_row, text="Pause", border_width=1, border_color="#99aebb", width=90, command=self.toggle_pause)
        self.pause_button.pack(side="left", padx=6)
        ctk.CTkButton(btn_row, text="Stop", border_width=1, border_color="#99aebb", width=90, command=self.cancel_task).pack(side="left", padx=6)

        self.countdown_label = ctk.CTkLabel(self, text="Idle", font=("Roboto", 16, "bold"))
        self.countdown_label.pack(pady=(2, 4))

        self.results_textbox = ctk.CTkTextbox(self, font=("Roboto", 14))
        self.results_textbox.pack(fill="both", expand=True, padx=20, pady=(4, 12))

    def _apply_preset(self, choice: str):
        items = DEFAULT_PRESETS.get(choice, ["Work", "Relax"])
        self.reminders_entry.delete(0, "end")
        self.reminders_entry.insert(0, ", ".join(items))

    def toggle_pause(self):
        if self.pause_event.is_set():
            self.pause_event.clear()
            self.pause_button.configure(text="Pause")
        else:
            self.pause_event.set()
            self.pause_button.configure(text="Resume")

    def start_timer(self):
        try:
            minutes = float(self.interval_min_entry.get().strip() or "15")
            if minutes <= 0:
                raise ValueError
        except ValueError:
            self.handle_error("Interval (minutes) must be a positive number.")
            return
        interval_sec = minutes * 60.0
        reminders = self.reminders_entry.get().strip() or "Work, Relax"
        repeat = self.repeat_var.get()
        notify = self.desktop_notify_var.get()
        self.pause_event.clear()
        self.pause_button.configure(text="Pause")
        self.results_textbox.delete("1.0", "end")
        self.results_textbox.insert("end", f"Timer started ({minutes:g} min): {reminders}\n")

        def _on_tick(label: str, rem: float):
            mins, secs = divmod(int(rem), 60)
            self.update_progress(int(interval_sec - rem), int(interval_sec))
            self.after(0, lambda l=label, m=mins, s=secs: self.countdown_label.configure(text=f"Next: {l} in {m:02d}:{s:02d}"))

        def _on_trigger(label: str):
            def _notify_ui():
                self.results_textbox.insert("end", f"[REMINDER] {label}\n")
                try:
                    self.bell()
                except Exception:
                    pass
            self.after(0, _notify_ui)

        def _task():
            run_reminder_loop(
                reminders=reminders,
                interval_seconds=interval_sec,
                repeat=repeat,
                notify_desktop=notify,
                cancel_event=self.cancel_event,
                pause_event=self.pause_event,
                on_tick=_on_tick,
                on_trigger=_on_trigger,
            )

        self.run_in_thread(_task)


class ApiKeyGeneratorFrame(BaseFrame):
    """Generate strong API keys and copy them to the clipboard."""

    def __init__(self, parent):
        super().__init__(parent)
        ctk.CTkLabel(self, text="API Key Generator", font=("Roboto", 22, "bold")).pack(pady=(10, 6))

        p_row = ctk.CTkFrame(self, fg_color="transparent")
        p_row.pack(fill="x", padx=20, pady=4)
        ctk.CTkLabel(p_row, text="Prefix:", width=120, anchor="w", font=("Roboto", 14)).pack(side="left")
        self.prefix_entry = ctk.CTkEntry(p_row, placeholder_text="Optional, e.g. sk", font=("Roboto", 14))
        self.prefix_entry.pack(side="left", fill="x", expand=True, padx=6)

        b_row = ctk.CTkFrame(self, fg_color="transparent")
        b_row.pack(fill="x", padx=20, pady=4)
        ctk.CTkLabel(b_row, text="Random Bytes:", width=120, anchor="w", font=("Roboto", 14)).pack(side="left")
        self.bytes_entry = ctk.CTkEntry(b_row, width=80, font=("Roboto", 14))
        self.bytes_entry.insert(0, str(DEFAULT_KEY_BYTES))
        self.bytes_entry.pack(side="left", padx=6)

        btn_row = ctk.CTkFrame(self, fg_color="transparent")
        btn_row.pack(pady=6)
        ctk.CTkButton(btn_row, text="Generate", border_width=1, border_color="#99aebb", command=self.run_generate).pack(side="left", padx=6)
        ctk.CTkButton(btn_row, text="Copy", border_width=1, border_color="#99aebb", command=self.copy_key).pack(side="left", padx=6)

        # The "results_" name keeps the generated key out of .toolbox_state.json.
        self.results_textbox = ctk.CTkTextbox(self, height=90, font=("Courier", 14), wrap="char")
        self.results_textbox.pack(fill="x", padx=20, pady=(4, 12))

    def run_generate(self):
        try:
            num_bytes = int(self.bytes_entry.get().strip() or DEFAULT_KEY_BYTES)
            key = generate_api_key(self.prefix_entry.get().strip(), num_bytes)
        except ValueError as e:
            self._show_error_safe(str(e))
            return
        self.results_textbox.delete("1.0", "end")
        self.results_textbox.insert("end", key)
        self.save_current_state()
        self.parent.update_status("Key generated")

    def copy_key(self):
        key = self.results_textbox.get("1.0", "end").strip()
        if not key:
            return
        self.clipboard_clear()
        self.clipboard_append(key)
        self.parent.update_status("Key copied to clipboard")


class KeyPairGeneratorFrame(BaseFrame):
    """Generate Ed25519/ECDSA/RSA key pairs and copy or save them."""

    def __init__(self, parent):
        super().__init__(parent)
        self.pair = None
        ctk.CTkLabel(self, text="Key Pair Generator", font=("Roboto", 22, "bold")).pack(pady=(10, 6))

        a_row = ctk.CTkFrame(self, fg_color="transparent")
        a_row.pack(fill="x", padx=20, pady=4)
        ctk.CTkLabel(a_row, text="Algorithm:", width=120, anchor="w", font=("Roboto", 14)).pack(side="left")
        self.algorithm = ctk.StringVar(value=DEFAULT_KEY_ALGORITHM)
        ctk.CTkOptionMenu(a_row, values=list(KEY_ALGORITHMS), variable=self.algorithm).pack(side="left", padx=6)

        f_row = ctk.CTkFrame(self, fg_color="transparent")
        f_row.pack(fill="x", padx=20, pady=4)
        ctk.CTkLabel(f_row, text="Private Format:", width=120, anchor="w", font=("Roboto", 14)).pack(side="left")
        self.private_format = ctk.StringVar(value=KEY_PRIVATE_FORMATS[0])
        ctk.CTkOptionMenu(f_row, values=list(KEY_PRIVATE_FORMATS), variable=self.private_format).pack(side="left", padx=6)

        c_row = ctk.CTkFrame(self, fg_color="transparent")
        c_row.pack(fill="x", padx=20, pady=4)
        ctk.CTkLabel(c_row, text="Comment:", width=120, anchor="w", font=("Roboto", 14)).pack(side="left")
        self.comment_entry = ctk.CTkEntry(c_row, placeholder_text="Optional, e.g. user@host", font=("Roboto", 14))
        self.comment_entry.pack(side="left", fill="x", expand=True, padx=6)

        p_row = ctk.CTkFrame(self, fg_color="transparent")
        p_row.pack(fill="x", padx=20, pady=4)
        ctk.CTkLabel(p_row, text="Passphrase:", width=120, anchor="w", font=("Roboto", 14)).pack(side="left")
        # "pass_entry" keeps the passphrase out of .toolbox_state.json.
        self.pass_entry = ctk.CTkEntry(p_row, placeholder_text="Optional, encrypts the private key", show="*", font=("Roboto", 14))
        self.pass_entry.pack(side="left", fill="x", expand=True, padx=6)

        btn_row = ctk.CTkFrame(self, fg_color="transparent")
        btn_row.pack(pady=6)
        for text, cmd in (
            ("Generate", self.run_generate),
            ("Copy Public", self.copy_public),
            ("Copy Private", self.copy_private),
            ("Save...", self.save_pair),
        ):
            ctk.CTkButton(btn_row, text=text, border_width=1, border_color="#99aebb", command=cmd).pack(side="left", padx=6)

        # The "results_" name keeps generated keys out of .toolbox_state.json.
        self.results_textbox = ctk.CTkTextbox(self, height=260, font=("Courier", 12), wrap="char")
        self.results_textbox.pack(fill="both", expand=True, padx=20, pady=(4, 12))

    def run_generate(self):
        try:
            # Large RSA keys take a moment; generation is fast for Ed25519.
            self.pair = generate_key_pair(
                self.algorithm.get(),
                self.private_format.get(),
                self.pass_entry.get(),
                self.comment_entry.get().strip(),
            )
        except ValueError as e:
            self._show_error_safe(str(e))
            return
        self.results_textbox.delete("1.0", "end")
        self.results_textbox.insert(
            "end",
            f"Fingerprint: {public_key_fingerprint(self.pair.public_key)}\n\n"
            f"{self.pair.public_key}\n\n{self.pair.private_key}",
        )
        self.save_current_state()
        self.parent.update_status("Key pair generated")

    def _copy(self, text, label):
        self.clipboard_clear()
        self.clipboard_append(text)
        self.parent.update_status(f"{label} copied to clipboard")

    def copy_public(self):
        if self.pair:
            self._copy(self.pair.public_key, "Public key")

    def copy_private(self):
        if self.pair:
            self._copy(self.pair.private_key, "Private key")

    def save_pair(self):
        if not self.pair:
            return
        path = filedialog.asksaveasfilename(initialfile=f"id_{self.pair.algorithm.split('-')[0]}")
        if not path:
            return
        try:
            priv, pub = save_key_pair(self.pair, path)
        except (OSError, ValueError) as e:
            self._show_error_safe(str(e))
            return
        self.parent.update_status(f"Saved {priv.name} and {pub.name}")


class SiteCrawlerFrame(BaseFrame):
    """GUI for the Site Crawler with Chrome automation tool."""

    def __init__(self, parent):
        super().__init__(parent)
        self.crawler = None
        self.is_running = False

        self.title_label = ctk.CTkLabel(self, text="Site Crawler", font=("Roboto", 22, "bold"))
        self.title_label.pack(pady=(10, 4))
        ToolTip(
            self.title_label,
            "Crawl entire websites with sitemap support, save all assets,\n"
            "take multi-viewport screenshots, and track console errors.",
        )

        # Domain row
        domain_row = ctk.CTkFrame(self, fg_color="transparent")
        domain_row.pack(fill="x", padx=20, pady=4)
        ctk.CTkLabel(domain_row, text="Domain:", width=110, anchor="w", font=("Roboto", 14)).pack(side="left")
        self.domain_entry = ctk.CTkEntry(
            domain_row, placeholder_text="https://example.com", font=("Roboto", 14)
        )
        self.domain_entry.pack(side="left", fill="x", expand=True, padx=6)
        self.start_button = ctk.CTkButton(
            domain_row,
            text="Start Crawl",
            width=115,
            font=("Roboto", 14),
            border_width=1,
            border_color="#99aebb",
            command=self.start_crawl,
        )
        self.start_button.pack(side="left", padx=(4, 0))
        self.stop_button = ctk.CTkButton(
            domain_row,
            text="Stop",
            width=80,
            font=("Roboto", 14),
            fg_color=("#c95a5a", "#8c3b3b"),
            hover_color=("#b04848", "#a14646"),
            command=self.stop_crawl,
            state="disabled",
        )
        self.stop_button.pack(side="left", padx=(6, 0))

        # Output directory row with Browse + Open Output
        out_row = ctk.CTkFrame(self, fg_color="transparent")
        out_row.pack(fill="x", padx=20, pady=4)
        ctk.CTkLabel(out_row, text="Output Dir:", width=110, anchor="w", font=("Roboto", 14)).pack(side="left")
        self.output_entry = ctk.CTkEntry(
            out_row, placeholder_text="output/crawl (default)", font=("Roboto", 14)
        )
        self.output_entry.pack(side="left", fill="x", expand=True, padx=6)
        self.enable_path_drop(self.output_entry)
        ctk.CTkButton(
            out_row,
            text="Browse",
            width=85,
            font=("Roboto", 14),
            command=lambda: self.browse_directory(self.output_entry),
        ).pack(side="left", padx=(4, 0))
        self.open_output_button = ctk.CTkButton(
            out_row,
            text="Open Output",
            width=115,
            font=("Roboto", 14),
            border_width=1,
            border_color="#99aebb",
            command=self.open_output_folder,
        )
        self.open_output_button.pack(side="left", padx=(6, 0))

        # Options & dependency installation row
        opt_row = ctk.CTkFrame(self, fg_color="transparent")
        opt_row.pack(fill="x", padx=20, pady=4)
        self.headless_var = ctk.BooleanVar(value=False)
        self.headless_checkbox = ctk.CTkCheckBox(
            opt_row, text="Headless Chrome", variable=self.headless_var, font=("Roboto", 14)
        )
        self.headless_checkbox.pack(side="left")
        self.dep_button = ctk.CTkButton(
            opt_row,
            text="Install Dependencies",
            width=170,
            font=("Roboto", 14),
            border_width=1,
            border_color="#99aebb",
            command=self.install_dependencies,
        )
        self.dep_button.pack(side="right")

        # Status display
        status_frame = ctk.CTkFrame(self)
        status_frame.pack(pady=6, fill="x", padx=20)
        self.status_label = ctk.CTkLabel(
            status_frame, text="Status: Ready", font=("Roboto", 14, "bold"), anchor="w"
        )
        self.status_label.pack(fill="x", padx=10, pady=(4, 2))
        self.progress_label = ctk.CTkLabel(
            status_frame, text="Pages: 0 | Assets: 0 | Errors: 0", font=("Roboto", 14), anchor="w"
        )
        self.progress_label.pack(fill="x", padx=10, pady=(0, 4))

        # Activity log textbox
        self.log_textbox = ctk.CTkTextbox(self, height=220, font=("Courier", 14))
        self.log_textbox.pack(pady=(4, 12), padx=20, fill="both", expand=True)

        self.logger = logging.getLogger("SiteCrawlerGUI")
        self.handler = GuiLogHandler(lambda msg: self.after(0, lambda m=msg: self._log_to_box(m)))
        self.handler.setFormatter(logging.Formatter("%(asctime)s - %(levelname)s - %(message)s"))
        self.logger.addHandler(self.handler)
        self.logger.setLevel(logging.INFO)
        self._crawler_module_logger = logging.getLogger("automation.site_crawler")

    def _log_to_box(self, msg: str):
        self.log_textbox.insert("end", msg + "\n")
        self.log_textbox.see("end")

    def install_dependencies(self):
        self.run_in_thread(self._install_dependencies_task)

    def _install_dependencies_task(self):
        try:
            self.after(0, lambda: self.dep_button.configure(state="disabled"))
            self.logger.info("Installing automation/crawler dependencies...")
            requirements_path = os.path.join(gv.ROOT_DIR, "automation", "requirements.txt")
            process = subprocess.Popen(
                [sys.executable, "-m", "pip", "install", "-r", requirements_path],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            for line in iter(process.stdout.readline, ""):
                self.logger.info(line.strip())
            process.stdout.close()
            return_code = process.wait()
            if return_code == 0:
                self.logger.info("Dependencies installed successfully.")
                self.after(0, lambda: messagebox.showinfo("Success", "Site crawler dependencies installed successfully."))
            else:
                self.logger.error(f"Dependency installation failed with code {return_code}.")
                self.handle_error("Dependency installation failed. See logs for details.")
        except FileNotFoundError:
            self.handle_error("Could not find 'pip'. Is Python installed and in your PATH?")
        except Exception as e:
            self.logger.error(f"Error installing dependencies: {e}")
            self.handle_error(e)
        finally:
            self.after(0, lambda: self.dep_button.configure(state="normal"))

    def start_crawl(self):
        raw_domain = self.domain_entry.get().strip()
        if not raw_domain:
            self.handle_error("Please enter a domain to crawl.")
            return

        if not raw_domain.startswith(("http://", "https://")):
            raw_domain = f"https://{raw_domain}"

        domain = URLFormatter.normalize(raw_domain, scheme="auto", trailing_slash=False, lowercase=True)
        if not URLFormatter.is_valid(domain):
            self.handle_error("Invalid domain URL format.")
            return

        raw_output = self.output_entry.get().strip() or "output/crawl"
        output_dir = PathFormatter.normalize(raw_output, style="auto", expand_vars=True, expand_user=True)

        self.log_textbox.delete("1.0", "end")
        self.logger.info(f"Normalized domain: {domain}")
        self.logger.info(f"Output directory: {output_dir}")

        self.is_running = True
        self.start_button.configure(state="disabled")
        self.stop_button.configure(state="normal")
        self.domain_entry.configure(state="disabled")
        self.output_entry.configure(state="disabled")

        headless = bool(self.headless_var.get())
        self.run_in_thread(self._crawl_task, domain, output_dir, headless)

    def _crawl_task(self, domain: str, output_dir: str, headless: bool):
        self._crawler_module_logger.addHandler(self.handler)
        self._crawler_module_logger.setLevel(logging.INFO)
        try:
            self.update_status_labels("Crawling...", 0, 0, 0)
            self.crawler = SiteCrawler(
                domain=domain,
                output_dir=output_dir,
                headless=headless,
                cancel_event=self.cancel_event,
                register_signals=False,
            )
            self.crawler.crawl()
            stats = self.crawler.crawl_stats
            err_count = len(self.crawler.console_errors)
            self.update_status_labels("Completed", stats["successful_pages"], stats["total_assets"], err_count)
            self.logger.info(
                f"Crawl complete: {stats['successful_pages']}/{stats['total_pages']} pages, "
                f"{stats['total_assets']} assets, {err_count} console errors."
            )
            summary = (
                f"Successfully crawled {stats['successful_pages']} pages.\n\n"
                f"Assets: {stats['total_assets']}\n"
                f"Console Errors: {err_count}\n\n"
                f"Output: {self.crawler.current_crawl_dir}"
            )
            self.after(0, lambda: messagebox.showinfo("Crawl Complete", summary))
        except Exception as e:
            self.logger.error(f"Crawl failed: {e}")
            self.update_status_labels("Failed", 0, 0, 0)
            self.handle_error(e)
        finally:
            self._crawler_module_logger.removeHandler(self.handler)
            self.is_running = False
            self.after(0, self._reset_controls)

    def _reset_controls(self):
        self.start_button.configure(state="normal")
        self.stop_button.configure(state="disabled")
        self.domain_entry.configure(state="normal")
        self.output_entry.configure(state="normal")

    def stop_crawl(self):
        if self.is_running:
            self.cancel_event.set()
            if self.crawler is not None:
                self.crawler.graceful_shutdown = True
            self.logger.warning("Stop requested - crawler will finish current page and save progress...")
            self.stop_button.configure(state="disabled")

    def open_output_folder(self):
        raw_output = self.output_entry.get().strip() or "output/crawl"
        try:
            output_dir = PathFormatter.normalize(raw_output, style="auto", expand_vars=True, expand_user=True)
            if not os.path.exists(output_dir):
                messagebox.showinfo("Info", "Output directory does not exist yet.")
                return
            open_in_file_explorer(output_dir)
        except Exception as e:
            self.handle_error(f"Failed to open directory: {e}")

    def update_status_labels(self, status: str, pages: int, assets: int, errors: int):
        def _apply():
            self.status_label.configure(text=f"Status: {status}")
            self.progress_label.configure(text=f"Pages: {pages} | Assets: {assets} | Errors: {errors}")

        self.after(0, _apply)

    def destroy(self):
        if hasattr(self, "logger") and hasattr(self, "handler"):
            self.logger.removeHandler(self.handler)
        if hasattr(self, "_crawler_module_logger") and hasattr(self, "handler"):
            self._crawler_module_logger.removeHandler(self.handler)
        super().destroy()


class ImageDownloaderFrame(BaseFrame):
    """GUI for the Sitemap Image Downloader with quality analysis."""

    def __init__(self, parent):
        super().__init__(parent)
        self.downloader = None
        self.is_downloading = False

        self.scroll_frame = ctk.CTkScrollableFrame(self, fg_color="transparent")
        self.scroll_frame.pack(fill="both", expand=True)

        self.title_label = ctk.CTkLabel(
            self.scroll_frame, text="Sitemap Image Downloader", font=("Roboto", 22, "bold")
        )
        self.title_label.pack(pady=(10, 4))
        ToolTip(
            self.title_label,
            "Fetch website sitemaps, select pages, download images, and run quality analysis.",
        )

        self.tabview = ctk.CTkTabview(self.scroll_frame, border_width=1, border_color="#99aebb")
        self.tabview.pack(pady=8, padx=16, fill="x")
        self.tab_download = self.tabview.add("Download from Web")
        self.tab_analyze = self.tabview.add("Analyze Local Images")

        self._setup_download_tab()
        self._setup_analyze_tab()

        # Status display
        status_frame = ctk.CTkFrame(self.scroll_frame)
        status_frame.pack(pady=6, fill="x", padx=16)
        self.status_label = ctk.CTkLabel(
            status_frame, text="Status: Ready", font=("Roboto", 14, "bold"), anchor="w"
        )
        self.status_label.pack(fill="x", padx=10, pady=(4, 2))
        self.progress_label = ctk.CTkLabel(
            status_frame,
            text="Pages: 0 | Total: 0 | Processed: 0 | Low Quality: 0",
            font=("Roboto", 14),
            anchor="w",
        )
        self.progress_label.pack(fill="x", padx=10, pady=2)
        self.progress_bar = ctk.CTkProgressBar(status_frame, progress_color="#99aebb")
        self.progress_bar.pack(fill="x", padx=10, pady=(2, 6))
        self.progress_bar.set(0)

        self.log_textbox = ctk.CTkTextbox(self.scroll_frame, height=180, font=("Courier", 14))
        self.log_textbox.pack(pady=(4, 12), padx=16, fill="both", expand=True)

        self.logger = logging.getLogger("ImageDownloaderGUI")
        self.handler = GuiLogHandler(lambda msg: self.after(0, lambda m=msg: self._log_to_box(m)))
        self.handler.setFormatter(logging.Formatter("%(asctime)s - %(message)s", datefmt="%H:%M:%S"))
        self.logger.addHandler(self.handler)
        self.logger.setLevel(logging.INFO)
        self._downloader_module_logger = logging.getLogger("automation.sitemap_image_downloader")

    def _log_to_box(self, msg: str):
        self.log_textbox.insert("end", msg + "\n")
        self.log_textbox.see("end")

    def _setup_download_tab(self):
        tab = self.tab_download

        domain_row = ctk.CTkFrame(tab, fg_color="transparent")
        domain_row.pack(fill="x", padx=10, pady=4)
        ctk.CTkLabel(domain_row, text="Domain:", width=110, anchor="w", font=("Roboto", 14)).pack(side="left")
        self.domain_entry = ctk.CTkEntry(
            domain_row, placeholder_text="https://example.com", font=("Roboto", 14)
        )
        self.domain_entry.pack(side="left", fill="x", expand=True, padx=6)
        self.fetch_button = ctk.CTkButton(
            domain_row,
            text="Fetch Sitemap",
            width=130,
            font=("Roboto", 14),
            border_width=1,
            border_color="#99aebb",
            command=self.fetch_sitemap,
        )
        self.fetch_button.pack(side="left", padx=(4, 0))

        out_row = ctk.CTkFrame(tab, fg_color="transparent")
        out_row.pack(fill="x", padx=10, pady=4)
        ctk.CTkLabel(out_row, text="Output Dir:", width=110, anchor="w", font=("Roboto", 14)).pack(side="left")
        self.output_entry = ctk.CTkEntry(
            out_row, placeholder_text="output/images (default)", font=("Roboto", 14)
        )
        self.output_entry.pack(side="left", fill="x", expand=True, padx=6)
        self.enable_path_drop(self.output_entry)
        ctk.CTkButton(
            out_row,
            text="Browse",
            width=85,
            font=("Roboto", 14),
            command=lambda: self.browse_directory(self.output_entry),
        ).pack(side="left", padx=(4, 0))
        self.open_output_button = ctk.CTkButton(
            out_row,
            text="Open Output",
            width=115,
            font=("Roboto", 14),
            border_width=1,
            border_color="#99aebb",
            command=self.open_output_folder,
        )
        self.open_output_button.pack(side="left", padx=(6, 0))

        action_row = ctk.CTkFrame(tab, fg_color="transparent")
        action_row.pack(pady=6)
        self.select_button = ctk.CTkButton(
            action_row,
            text="Select Pages",
            width=140,
            font=("Roboto", 14),
            border_width=1,
            border_color="#99aebb",
            command=self.select_pages,
            state="disabled",
        )
        self.select_button.pack(side="left", padx=6)
        self.download_button = ctk.CTkButton(
            action_row,
            text="Start Download",
            width=150,
            font=("Roboto", 14),
            border_width=1,
            border_color="#99aebb",
            command=self.start_download,
            state="disabled",
        )
        self.download_button.pack(side="left", padx=6)

        self.download_settings_frame, self.download_settings_vars = self._create_settings_component(tab)
        self.download_settings_frame.pack(pady=6, fill="x", padx=10)

    def _setup_analyze_tab(self):
        tab = self.tab_analyze

        dir_row = ctk.CTkFrame(tab, fg_color="transparent")
        dir_row.pack(fill="x", padx=10, pady=4)
        ctk.CTkLabel(dir_row, text="Images Dir:", width=110, anchor="w", font=("Roboto", 14)).pack(side="left")
        self.analyze_entry = ctk.CTkEntry(
            dir_row, placeholder_text="Path to folder...", font=("Roboto", 14)
        )
        self.analyze_entry.pack(side="left", fill="x", expand=True, padx=6)
        self.enable_path_drop(self.analyze_entry)
        ctk.CTkButton(
            dir_row,
            text="Browse",
            width=85,
            font=("Roboto", 14),
            command=lambda: self.browse_directory(self.analyze_entry),
        ).pack(side="left", padx=(4, 0))
        ctk.CTkButton(
            dir_row,
            text="Open Output",
            width=115,
            font=("Roboto", 14),
            border_width=1,
            border_color="#99aebb",
            command=self.open_output_folder,
        ).pack(side="left", padx=(6, 0))

        self.analyze_button = ctk.CTkButton(
            tab,
            text="Run Quality Analysis",
            width=200,
            font=("Roboto", 14),
            border_width=1,
            border_color="#99aebb",
            command=self.run_analysis,
        )
        self.analyze_button.pack(pady=6)

        self.analyze_settings_frame, self.analyze_settings_vars = self._create_settings_component(tab)
        self.analyze_settings_frame.pack(pady=6, fill="x", padx=10)

    def _create_settings_component(self, parent):
        container = ctk.CTkFrame(parent, corner_radius=8)
        ctk.CTkLabel(
            container, text="Quality Thresholds", font=("Roboto", 14, "bold")
        ).pack(pady=(6, 4))

        grid_frame = ctk.CTkFrame(container, fg_color="transparent")
        grid_frame.pack(fill="x", padx=8, pady=2)
        grid_frame.grid_columnconfigure((0, 1, 2), weight=1)

        vars_dict = {
            "min_resolution": ctk.IntVar(value=ImageQualityAnalyzer.MIN_RESOLUTION),
            "min_blur_score": ctk.DoubleVar(value=ImageQualityAnalyzer.MIN_BLUR_SCORE),
            "min_sharpness_score": ctk.DoubleVar(value=ImageQualityAnalyzer.MIN_SHARPNESS_SCORE),
            "max_noise_level": ctk.DoubleVar(value=ImageQualityAnalyzer.MAX_NOISE_LEVEL),
            "min_contrast": ctk.DoubleVar(value=ImageQualityAnalyzer.MIN_CONTRAST),
            "min_brightness": ctk.IntVar(value=ImageQualityAnalyzer.MIN_BRIGHTNESS),
            "max_brightness": ctk.IntVar(value=ImageQualityAnalyzer.MAX_BRIGHTNESS),
        }

        sliders_meta = [
            ("Min Res", vars_dict["min_resolution"], 100, 2000, 190, "Minimum resolution (px) for width and height."),
            ("Blur", vars_dict["min_blur_score"], 0, 500, 500, "Minimum Laplacian blur variance (OpenCV)."),
            ("Sharp", vars_dict["min_sharpness_score"], 0.0, 1.0, 100, "Minimum Sobel edge sharpness 0.0-1.0 (OpenCV)."),
            ("Noise", vars_dict["max_noise_level"], 0, 100, 100, "Maximum median-residual noise level (OpenCV)."),
            ("Contrast", vars_dict["min_contrast"], 0, 100, 100, "Minimum grayscale intensity standard deviation."),
            ("Min Br", vars_dict["min_brightness"], 0, 255, 255, "Minimum average brightness (0-255)."),
            ("Max Br", vars_dict["max_brightness"], 0, 255, 255, "Maximum average brightness (0-255)."),
        ]

        for idx, (label, var, low, high, steps, tip) in enumerate(sliders_meta):
            cell = ctk.CTkFrame(grid_frame, fg_color="transparent")
            cell.grid(row=idx // 3, column=idx % 3, padx=6, pady=4, sticky="ew")
            hdr = ctk.CTkFrame(cell, fg_color="transparent")
            hdr.pack(fill="x")
            ctk.CTkLabel(hdr, text=label, font=("Roboto", 14)).pack(side="left")
            val_lbl = ctk.CTkLabel(hdr, text=f"{var.get():.1f}", font=("Courier", 14))
            val_lbl.pack(side="right")
            slider = ctk.CTkSlider(
                cell,
                from_=low,
                to=high,
                variable=var,
                number_of_steps=steps,
                command=lambda v, lbl=val_lbl: lbl.configure(text=f"{float(v):.1f}"),
            )
            slider.pack(fill="x")
            ToolTip(cell, tip)

        def reset_defaults():
            for key, var in vars_dict.items():
                var.set(getattr(ImageQualityAnalyzer, key.upper()))

        ctk.CTkButton(
            container, text="Reset Defaults", command=reset_defaults, height=28, font=("Roboto", 14)
        ).pack(pady=(4, 8))
        return container, vars_dict

    @staticmethod
    def _extract_settings_from_vars(vars_dict):
        return {k: v.get() for k, v in vars_dict.items()}

    def fetch_sitemap(self):
        domain = self.domain_entry.get().strip()
        if not domain:
            messagebox.showerror("Error", "Please enter a domain")
            return
        if not domain.startswith(("http://", "https://")):
            domain = "https://" + domain

        self.logger.info(f"Fetching sitemap from {domain}...")
        self.update_status_labels("Fetching sitemap...", 0, 0, 0, 0)
        self.fetch_button.configure(state="disabled", text="Fetching...")

        output_dir = self.output_entry.get().strip() or "output/images"

        def fetch_task():
            try:
                self.downloader = SitemapImageDownloader(
                    domain, output_dir, cancel_event=self.cancel_event
                )
                urls = self.downloader.fetch_sitemap()
                self.after(0, lambda: self.on_sitemap_fetched(len(urls)))
            except Exception as e:
                self.after(0, lambda err=str(e): self.on_fetch_error(err))

        self.run_in_thread(fetch_task)

    def on_sitemap_fetched(self, url_count: int):
        self.fetch_button.configure(state="normal", text="Fetch Sitemap")
        self.select_button.configure(state="normal")
        self.update_status_labels(f"Sitemap loaded - {url_count} pages found", 0, 0, 0, 0)
        self.logger.info(f"Found {url_count} pages in sitemap")

    def on_fetch_error(self, error: str):
        self.fetch_button.configure(state="normal", text="Fetch Sitemap")
        self.update_status_labels(f"Error: {error}", 0, 0, 0, 0)
        self.logger.error(f"Failed to fetch sitemap: {error}")
        messagebox.showerror("Fetch Error", f"Failed to fetch sitemap:\n{error}")

    def select_pages(self):
        if not self.downloader:
            self.logger.error("No downloader instance")
            return
        try:
            selected = self.downloader.show_page_selector(parent=self.winfo_toplevel())
            if selected:
                self.download_button.configure(state="normal")
                self.update_status_labels(f"{len(selected)} pages selected", len(selected), 0, 0, 0)
                self.logger.info(f"Selected {len(selected)} pages for download")
            else:
                self.update_status_labels("No pages selected", 0, 0, 0, 0)
        except Exception as e:
            self.logger.error(f"Page selector error: {e}")
            messagebox.showerror("Error", f"Page selector failed:\n{e}")

    def start_download(self):
        if not self.downloader or not self.downloader.selected_urls:
            messagebox.showerror("Error", "No pages selected")
            return

        self.download_button.configure(state="disabled", text="Downloading...")
        self.select_button.configure(state="disabled")
        self.fetch_button.configure(state="disabled")
        self.is_downloading = True
        self.progress_bar.set(0)
        settings = self._extract_settings_from_vars(self.download_settings_vars)

        def download_task():
            self._downloader_module_logger.addHandler(self.handler)
            self._downloader_module_logger.setLevel(logging.INFO)
            try:
                self.downloader.analysis_settings = settings
                self.downloader.download_images_from_pages(max_workers=5)
                self.downloader.save_metadata()
                self.after(0, self.on_download_complete)
            except Exception as e:
                self.after(0, lambda err=str(e): self.on_download_error(err))
            finally:
                self._downloader_module_logger.removeHandler(self.handler)

        self.run_in_thread(download_task)
        self.after(500, self._poll_progress)

    def _poll_progress(self):
        if not self.is_downloading or not self.downloader:
            return
        stats = self.downloader.stats
        total = stats["total_images"]
        processed = stats["successful_downloads"]
        low_quality = stats["low_quality_images"]
        pages = len(self.downloader.selected_urls)
        self.update_status_labels(
            f"Processing... ({processed}/{total})", pages, total, processed, low_quality
        )
        if total > 0:
            self.progress_bar.set((processed + stats["failed_downloads"]) / total)
        if self.is_downloading:
            self.after(500, self._poll_progress)

    def on_download_complete(self):
        self.is_downloading = False
        self.download_button.configure(state="normal", text="Start Download")
        self.select_button.configure(state="normal")
        self.fetch_button.configure(state="normal")
        self.analyze_button.configure(state="normal", text="Run Quality Analysis")
        self.progress_bar.set(1.0)

        stats = self.downloader.stats
        pages = len(self.downloader.selected_urls)
        self.update_status_labels(
            "Complete", pages, stats["total_images"], stats["successful_downloads"], stats["low_quality_images"]
        )
        self.logger.info(f"Completed: {stats['successful_downloads']} images -> {self.downloader.download_dir}")
        messagebox.showinfo(
            "Complete",
            f"Processed {stats['successful_downloads']} images.\n\n"
            f"High Quality: {stats['successful_downloads'] - stats['low_quality_images']}\n"
            f"Low Quality: {stats['low_quality_images']}\n"
            f"Failed: {stats['failed_downloads']}\n\n"
            f"Output: {self.downloader.download_dir}",
        )

    def on_download_error(self, error: str):
        self.is_downloading = False
        self.download_button.configure(state="normal", text="Start Download")
        self.select_button.configure(state="normal")
        self.fetch_button.configure(state="normal")
        self.analyze_button.configure(state="normal", text="Run Quality Analysis")
        self.update_status_labels(f"Error: {error}", 0, 0, 0, 0)
        self.logger.error(f"Operation failed: {error}")
        messagebox.showerror("Error", f"Operation failed:\n{error}")

    def run_analysis(self):
        folder = self.analyze_entry.get().strip()
        if not folder or not os.path.exists(folder):
            messagebox.showerror("Error", "Please select a valid folder")
            return

        self.analyze_button.configure(state="disabled", text="Analyzing...")
        self.update_status_labels("Analyzing local folder...", 0, 0, 0, 0)
        self.progress_bar.set(0)
        self.is_downloading = True
        settings = self._extract_settings_from_vars(self.analyze_settings_vars)

        def analysis_task():
            self._downloader_module_logger.addHandler(self.handler)
            self._downloader_module_logger.setLevel(logging.INFO)
            try:
                self.downloader = SitemapImageDownloader(
                    domain=None,
                    output_dir=folder,
                    analysis_settings=settings,
                    cancel_event=self.cancel_event,
                )
                self.downloader.analyze_local_folder()
                self.downloader.save_metadata()
                self.after(0, self.on_download_complete)
            except Exception as e:
                self.after(0, lambda err=str(e): self.on_download_error(err))
            finally:
                self._downloader_module_logger.removeHandler(self.handler)

        self.run_in_thread(analysis_task)
        self.after(500, self._poll_progress)

    def open_output_folder(self):
        output_dir = self.output_entry.get().strip() or self.analyze_entry.get().strip() or "output/images"
        try:
            if self.downloader and hasattr(self.downloader, "download_dir"):
                path = str(self.downloader.download_dir)
            else:
                path = PathFormatter.normalize(output_dir, style="auto", expand_vars=True, expand_user=True)

            if not os.path.exists(path):
                messagebox.showinfo("Info", "Output directory does not exist yet.")
                return
            open_in_file_explorer(path)
        except Exception as e:
            self.handle_error(f"Failed to open directory: {e}")

    def update_status_labels(self, status: str, pages: int, total: int, downloaded: int, low_quality: int):
        def _apply():
            self.status_label.configure(text=f"Status: {status}")
            self.progress_label.configure(
                text=f"Pages: {pages} | Total: {total} | Processed: {downloaded} | Low Quality: {low_quality}"
            )

        self.after(0, _apply)

    def destroy(self):
        if hasattr(self, "logger") and hasattr(self, "handler"):
            self.logger.removeHandler(self.handler)
        if hasattr(self, "_downloader_module_logger") and hasattr(self, "handler"):
            self._downloader_module_logger.removeHandler(self.handler)
        super().destroy()


class QuickSwitcherDialog(ctk.CTkToplevel):
    """Ctrl+K quick tool search and switcher dialog."""

    def __init__(self, app: "App"):
        super().__init__(app)
        self.app = app
        self.title("Quick Tool Switcher")
        self.geometry("560x420")
        self.transient(app)
        self.grab_set()

        self.search_entry = ctk.CTkEntry(
            self,
            placeholder_text="Search tools by name, category, or description...",
            font=("Roboto", 14),
            height=36,
        )
        self.search_entry.pack(fill="x", padx=14, pady=(14, 8))
        self.search_entry.bind("<KeyRelease>", lambda _e: self._refresh_list())
        self.search_entry.bind("<Return>", self._select_first)
        self.bind("<Escape>", lambda _e: self.destroy())

        self.list_frame = ctk.CTkScrollableFrame(self)
        self.list_frame.pack(fill="both", expand=True, padx=14, pady=(0, 14))

        self._all_items = []
        for cat, label_map in app._category_tools.items():
            for label, func in label_map.items():
                self._all_items.append((cat, label, func))
        self._filtered = list(self._all_items)
        self._refresh_list()
        self.after(50, self.search_entry.focus_set)

    def _refresh_list(self):
        query = self.search_entry.get().strip().lower()
        for child in self.list_frame.winfo_children():
            child.destroy()

        self._filtered = [
            item
            for item in self._all_items
            if not query
            or query in item[1].lower()
            or query in item[0].lower()
            or query in (item[2].get("description") or "").lower()
            or query in item[2]["function_name"].lower()
        ]
        for cat, label, func in self._filtered[:40]:
            desc = (func.get("description") or "")[:72]
            btn = ctk.CTkButton(
                self.list_frame,
                text=f"[{cat}] {label} — {desc}",
                anchor="w",
                font=("Roboto", 14),
                fg_color=("#e2e8ee", "#272d34"),
                hover_color=("#99aebb", "#3f596b"),
                text_color=("#141b22", "#f0f4f8"),
                command=lambda f=func: self._choose(f),
            )
            btn.pack(fill="x", pady=2)

    def _select_first(self, _event=None):
        if self._filtered:
            self._choose(self._filtered[0][2])

    def _choose(self, func):
        self.destroy()
        self.app.show_function_frame(func)


class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        # 📡 Trace: Log application startup event
        logging.info("Application starting...")
        # 📡 Trace: Log critical environment details for debugging context.
        # This helps diagnose issues related to Python versions, OS differences,
        # or incorrect path configurations.
        logging.info(f"Environment details: python='{sys.version.split(' ')[0]}', os='{sys.platform}', root='{gv.ROOT_DIR}'")

        self.title("Python Toolbox")
        self.geometry("920x680")
        self.minsize(780, 560)

        self.frames = {
            "hash_manipulation": HashManipulationFrame,
            "image_processor": ImageProcessorFrame,
            "media_converter": MediaConverterFrame,
            "file_copier": FileCopierFrame,
            "media_trimmer": MediaTrimmerFrame,
            "directory_flattener": DirectoryFlattenerFrame,
            "file_operations": FileOperationsFrame,
            "security_scanner": SecurityScannerFrame,
            "chrome_spreadsheet_autofilling": ChromeAutofillFrame,
            "workflow_manager": WorkflowManagerFrame,
            "WP_AutoGuard": WPAutoGuardFrame,
            "file_unlocker": FileUnlockerFrame,
            "pdf_unlocker": FileUnlockerFrame,
            "permutation": PermutationFrame,
            "duplicate_finder": DuplicateFinderFrame,
            "archive_creator": ArchiveCreatorFrame,
            "checksum_verifier": ChecksumVerifierFrame,
            "metadata_stripper": MetadataStripperFrame,
            "subtitle_audio_tool": SubtitleAudioFrame,
            "format_converter": FormatConverterFrame,
            "connection_monitor": ConnectionMonitorFrame,
            "list_diff": ListDiffFrame,
            "reminder_timer": ReminderTimerFrame,
            "api_key_generator": ApiKeyGeneratorFrame,
            "key_pair_generator": KeyPairGeneratorFrame,
            "site_crawler": SiteCrawlerFrame,
            "sitemap_image_downloader": ImageDownloaderFrame,
        }

        self.categories = {
            "File Management": [
                "file_unlocker",
                "duplicate_finder",
                "archive_creator",
                "checksum_verifier",
                "file_copier",
                "directory_flattener",
                "file_operations",
                "hash_manipulation",
            ],
            "Text Tools": ["format_converter", "list_diff", "permutation", "string_to_sum", "combine_yml_files"],
            "Media Tools": ["image_processor", "media_converter", "media_trimmer", "metadata_stripper", "subtitle_audio_tool"],
            "Workflow": ["workflow_manager", "reminder_timer"],
            "Security": ["security_scanner", "api_key_generator", "key_pair_generator"],
            "Automation": [
                "chrome_spreadsheet_autofilling",
                "WP_AutoGuard",
                "connection_monitor",
                "site_crawler",
                "sitemap_image_downloader",
            ],
        }

        self.organized_functions = {}
        self.organize_functions()
        # 📡 Trace: Log the number of tools discovered and their categories
        total_tools = sum(len(tools) for tools in self.organized_functions.values())
        logging.info(f"Discovered {total_tools} tools across {len(self.organized_functions)} categories.")
        for category, tools in self.organized_functions.items():
            if tools:
                logging.info(f"  - Category '{category}': {len(tools)} tools")

        self.state_manager = ToolStateManager()
        app_settings = self.state_manager.load_tool_state("_app_settings")
        initial_mode = app_settings.get("appearance_mode", "System")
        if initial_mode in {"System", "Light", "Dark"}:
            ctk.set_appearance_mode(initial_mode)

        self.current_tool_func = None
        self.current_tool_name = None
        self.current_frame = None
        self._tool_frames = {}       # function_name -> BaseFrame instance
        self._category_hosts = {}    # category -> CTkFrame container
        self._category_selectors = {}  # category -> CTkSegmentedButton
        self._category_tools = {}    # category -> {readable_label: func_dict}
        self._tool_to_category = {}  # function_name -> (category, readable_label)

        # Bottom bar: status label on the left, Theme + Quick Switcher + Reset Tool on the right
        bottom_bar = ctk.CTkFrame(self, fg_color="transparent")
        bottom_bar.pack(side="bottom", fill="x", padx=14, pady=(0, 8))
        self.status_bar = ctk.CTkLabel(bottom_bar, text="Ready", anchor="w", font=("Roboto", 14))
        self.status_bar.pack(side="left", fill="x", expand=True)
        self.reset_tool_button = ctk.CTkButton(
            bottom_bar,
            text="Reset Tool",
            width=110,
            height=30,
            font=("Roboto", 14),
            border_width=1,
            border_color="#99aebb",
            command=self.reset_current_tool,
            state="disabled",
        )
        self.reset_tool_button.pack(side="right", padx=(8, 0))
        self.quick_switch_button = ctk.CTkButton(
            bottom_bar,
            text="Find (Ctrl+K)",
            width=115,
            height=30,
            font=("Roboto", 14),
            border_width=1,
            border_color="#99aebb",
            command=self.open_quick_switcher,
        )
        self.quick_switch_button.pack(side="right", padx=(8, 0))
        self.theme_var = ctk.StringVar(value=initial_mode if initial_mode in {"System", "Light", "Dark"} else "System")
        self.theme_menu = ctk.CTkOptionMenu(
            bottom_bar,
            values=["System", "Light", "Dark"],
            variable=self.theme_var,
            width=95,
            height=30,
            font=("Roboto", 14),
            command=self._on_theme_changed,
        )
        self.theme_menu.pack(side="right", padx=(8, 0))
        self.bind_all("<Control-k>", lambda _e: self.open_quick_switcher())
        self.bind_all("<Command-k>", lambda _e: self.open_quick_switcher())

        # Top-level tabbed workspace (high-contrast light/dark palette derived from #99aebb)
        self.category_tabs = ctk.CTkTabview(
            self,
            command=self._on_category_tab_changed,
            border_width=1,
            border_color="#99aebb",
            segmented_button_fg_color=("#e2e8ee", "#1d2228"),
            segmented_button_selected_color=("#99aebb", "#3f596b"),
            segmented_button_selected_hover_color=("#869fae", "#4c6a7f"),
            segmented_button_unselected_color=("#d5dde5", "#272d34"),
            segmented_button_unselected_hover_color=("#c4d0db", "#333b44"),
            text_color=("#141b22", "#f0f4f8"),
        )
        self.category_tabs._segmented_button.configure(
            font=("Roboto", 14, "bold"),
            height=34,
        )
        self.category_tabs.pack(fill="both", expand=True, padx=14, pady=(10, 6))

        self._build_tabs()
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self._restore_last_tab()

    def organize_functions(self):
        functions = get_functions()
        self.organized_functions = {cat: [] for cat in self.categories.keys()}
        self.organized_functions["Other"] = []

        # Preserve configured order within each category
        by_name = {f["function_name"]: f for f in functions}
        assigned = set()
        for cat, tool_names in self.categories.items():
            for tname in tool_names:
                if tname in by_name:
                    self.organized_functions[cat].append(by_name[tname])
                    assigned.add(tname)

        for func in functions:
            if func["function_name"] not in assigned:
                self.organized_functions["Other"].append(func)

    @staticmethod
    def _readable_tool_name(function_name: str) -> str:
        return function_name.replace("_", " ").title()

    def _build_tabs(self):
        for category, tools in self.organized_functions.items():
            if not tools:
                continue

            tab = self.category_tabs.add(category)
            label_map = {}
            labels = []
            for func in tools:
                fname = func["function_name"]
                label = self._readable_tool_name(fname)
                label_map[label] = func
                labels.append(label)
                self._tool_to_category[fname] = (category, label)

            self._category_tools[category] = label_map

            if len(labels) > 1:
                selector = ctk.CTkSegmentedButton(
                    tab,
                    values=labels,
                    font=("Roboto", 14, "bold"),
                    height=32,
                    fg_color=("#e2e8ee", "#1d2228"),
                    selected_color=("#99aebb", "#3f596b"),
                    selected_hover_color=("#869fae", "#4c6a7f"),
                    unselected_color=("#d5dde5", "#272d34"),
                    unselected_hover_color=("#c4d0db", "#333b44"),
                    text_color=("#141b22", "#f0f4f8"),
                    command=lambda val, cat=category: self._on_tool_selected(cat, val),
                )
                selector.pack(fill="x", padx=8, pady=(8, 6))
                selector.set(labels[0])
                self._category_selectors[category] = selector

            host = ctk.CTkFrame(tab, fg_color="transparent")
            host.pack(fill="both", expand=True, padx=4, pady=4)
            host.update_status = self.update_status
            self._category_hosts[category] = host

    def _restore_last_tab(self):
        app_state = self.state_manager.load_tool_state("_app")
        last_cat = app_state.get("last_category")
        last_tool = app_state.get("last_tool")

        available_cats = list(self._category_tools.keys())
        if not available_cats:
            return

        if last_tool and last_tool in self._tool_to_category:
            cat, label = self._tool_to_category[last_tool]
            self.category_tabs.set(cat)
            if cat in self._category_selectors:
                self._category_selectors[cat].set(label)
            self._on_tool_selected(cat, label)
            return

        target_cat = last_cat if last_cat in self._category_tools else available_cats[0]
        self.category_tabs.set(target_cat)
        first_label = next(iter(self._category_tools[target_cat]))
        if target_cat in self._category_selectors:
            self._category_selectors[target_cat].set(first_label)
        self._on_tool_selected(target_cat, first_label)

    def _on_category_tab_changed(self):
        category = self.category_tabs.get()
        if category not in self._category_tools:
            return
        if category in self._category_selectors:
            selected_label = self._category_selectors[category].get()
        else:
            selected_label = next(iter(self._category_tools[category]))
        self._on_tool_selected(category, selected_label)

    def _on_tool_selected(self, category: str, label: str, force_rebuild: bool = False):
        func = self._category_tools.get(category, {}).get(label)
        if not func:
            return
        function_name = func["function_name"]

        # Persist currently active tool before switching
        if (
            not force_rebuild
            and self.current_frame
            and self.current_tool_name != function_name
            and hasattr(self.current_frame, "save_current_state")
        ):
            self.current_frame.save_current_state()

        host = self._category_hosts[category]
        # Hide other frames in this category host
        for child in host.winfo_children():
            child.pack_forget()

        if force_rebuild and function_name in self._tool_frames:
            old = self._tool_frames.pop(function_name)
            old.destroy()

        frame = self._tool_frames.get(function_name)
        if frame is None:
            frame_class = self.frames.get(function_name)
            if frame_class:
                frame = frame_class(host)
            else:
                # ⚛️ Catalyst: Use the generalized AutoGeneratedFrame.
                frame = AutoGeneratedFrame(host, func)
            frame._tool_name = function_name
            frame._state_manager = self.state_manager
            if hasattr(frame, "apply_state"):
                saved = self.state_manager.load_tool_state(function_name)
                if saved:
                    frame.apply_state(saved)
            self._tool_frames[function_name] = frame

        frame.pack(fill="both", expand=True)
        self.current_frame = frame
        self.current_tool_func = func
        self.current_tool_name = function_name
        self.reset_tool_button.configure(state="normal")
        self.state_manager.save_tool_state(
            "_app", {"last_category": category, "last_tool": function_name}
        )
        desc = func.get("description") or f"Opened {label}"
        self.update_status(f"{label} — {desc}")

    def show_function_frame(self, func, save_previous: bool = True):
        """Programmatically focus a tool's tab and sub-tab."""
        function_name = func["function_name"]
        if function_name not in self._tool_to_category:
            return
        category, label = self._tool_to_category[function_name]
        self.category_tabs.set(category)
        if category in self._category_selectors:
            self._category_selectors[category].set(label)
        self._on_tool_selected(category, label, force_rebuild=not save_previous)

    def reset_current_tool(self):
        """Clear saved config for the currently open tool and reload its defaults."""
        if not self.current_tool_name or self.current_tool_name not in self._tool_to_category:
            return
        tool_name = self.current_tool_name
        category, label = self._tool_to_category[tool_name]
        self.state_manager.reset_tool_state(tool_name)
        self._on_tool_selected(category, label, force_rebuild=True)
        self.update_status(f"Reset {label} to defaults")

    def on_close(self):
        if self.current_frame and hasattr(self.current_frame, "save_current_state"):
            self.current_frame.save_current_state()
        self.destroy()

    def _on_theme_changed(self, mode: str):
        if mode in {"System", "Light", "Dark"}:
            ctk.set_appearance_mode(mode)
            self.state_manager.save_tool_state("_app_settings", {"appearance_mode": mode})
            self.update_status(f"Theme: {mode}")

    def open_quick_switcher(self):
        QuickSwitcherDialog(self)

    def update_status(self, message):
        # 🛡️ Aegis: Ensure status bar updates are thread-safe.
        # This method is often called from background threads via
        # BaseFrame.run_in_thread.
        self.after(0, lambda: self.status_bar.configure(text=message))


class SelectStepDialog(ctk.CTkToplevel):
    def __init__(self, parent, step_options):
        super().__init__(parent)
        self.title("Select a Step")
        self.geometry("400x300")
        self.result = None

        self.label = ctk.CTkLabel(self, text="Choose a function to add as a step:")
        self.label.pack(pady=10)

        self.scrollable_frame = ctk.CTkScrollableFrame(self)
        self.scrollable_frame.pack(pady=10, fill="both", expand=True)

        for option in step_options:
            button = ctk.CTkButton(self.scrollable_frame, text=option, command=lambda o=option: self.on_select(o))
            button.pack(fill="x", pady=2)

    def on_select(self, option):
        self.result = option
        self.destroy()

    def on_cancel(self):
        self.destroy()

    def get_selection(self):
        self.wait_window()
        return self.result

class WorkflowManagerFrame(BaseFrame):
    """Provides the GUI for creating, editing, and running multi-step workflows.

    This frame contains two main tabs:
    - Builder: For adding, removing, and configuring steps in a workflow.
    - Runner: For loading a saved workflow and executing it on an input directory.
    """
    def __init__(self, parent):
        super().__init__(parent)

        self.workflow = Workflow("New Workflow")
        self.available_steps = self._get_available_steps()
        self.selected_step_index = -1

        label = ctk.CTkLabel(self, text="Workflow Manager", font=("Roboto", 24))
        label.pack(pady=10)

        self.tabview = ctk.CTkTabview(self)
        self.tabview.pack(pady=10, expand=True, fill="both")

        self.builder_tab = self.tabview.add("Builder")
        self.runner_tab = self.tabview.add("Runner")

        self.builder_frame = ctk.CTkFrame(self.builder_tab)
        self.builder_frame.pack(fill="both", expand=True)

        # Left side: Step list and controls
        self.step_list_frame = ctk.CTkFrame(self.builder_frame)
        self.step_list_frame.pack(side="left", fill="y", padx=10, pady=10)

        self.step_list_label = ctk.CTkLabel(self.step_list_frame, text="Workflow Steps")
        self.step_list_label.pack()

        self.step_listbox = ctk.CTkScrollableFrame(self.step_list_frame)
        self.step_listbox.pack(fill="y", expand=True)

        self.step_controls_frame = ctk.CTkFrame(self.step_list_frame)
        self.step_controls_frame.pack(fill="x")

        self.add_step_button = ctk.CTkButton(self.step_controls_frame, text="Add", command=self.add_step)
        self.add_step_button.pack(side="left")

        self.remove_step_button = ctk.CTkButton(self.step_controls_frame, text="Remove", command=self.remove_step)
        self.remove_step_button.pack(side="left")

        self.move_up_button = ctk.CTkButton(self.step_controls_frame, text="Up", command=lambda: self.move_step(-1))
        self.move_up_button.pack(side="left")

        self.move_down_button = ctk.CTkButton(self.step_controls_frame, text="Down", command=lambda: self.move_step(1))
        self.move_down_button.pack(side="left")

        self.save_button = ctk.CTkButton(self.builder_frame, text="Save Workflow", command=self.save_workflow)
        self.save_button.pack(side="bottom", pady=10)

        # Right side: Configuration panel
        self.config_frame = ctk.CTkFrame(self.builder_frame)
        self.config_frame.pack(side="right", fill="both", expand=True, padx=10, pady=10)

        self.config_label = ctk.CTkLabel(self.config_frame, text="Step Configuration")
        self.config_label.pack()

        self.runner_frame = ctk.CTkFrame(self.runner_tab)
        self.runner_frame.pack(fill="both", expand=True, padx=10, pady=10)

        # Workflow selection
        self.workflow_selection_frame = ctk.CTkFrame(self.runner_frame)
        self.workflow_selection_frame.pack(fill="x", pady=10)

        self.workflow_label = ctk.CTkLabel(self.workflow_selection_frame, text="Workflow:")
        self.workflow_label.pack(side="left")

        self.workflow_entry = ctk.CTkEntry(self.workflow_selection_frame, width=300)
        self.workflow_entry.pack(side="left", expand=True, fill="x")

        self.load_workflow_button = ctk.CTkButton(self.workflow_selection_frame, text="Load", command=self.load_workflow)
        self.load_workflow_button.pack(side="left")

        # Input directory
        self.input_dir_frame = ctk.CTkFrame(self.runner_frame)
        self.input_dir_frame.pack(fill="x", pady=10)

        self.input_dir_label = ctk.CTkLabel(self.input_dir_frame, text="Input Directory:")
        self.input_dir_label.pack(side="left")

        self.input_dir_entry = ctk.CTkEntry(self.input_dir_frame, width=300)
        self.input_dir_entry.pack(side="left", expand=True, fill="x")

        self.browse_button = ctk.CTkButton(self.input_dir_frame, text="Browse", command=lambda: self.browse_directory(self.input_dir_entry))
        self.browse_button.pack(side="left")

        # Output directory
        self.output_dir_frame = ctk.CTkFrame(self.runner_frame)
        self.output_dir_frame.pack(fill="x", pady=10)

        self.output_dir_label = ctk.CTkLabel(self.output_dir_frame, text="Output Directory:")
        self.output_dir_label.pack(side="left")

        self.output_dir_entry = ctk.CTkEntry(self.output_dir_frame, width=300)
        self.output_dir_entry.pack(side="left", expand=True, fill="x")

        self.browse_output_button = ctk.CTkButton(self.output_dir_frame, text="Browse", command=lambda: self.browse_directory(self.output_dir_entry))
        self.browse_output_button.pack(side="left")

        # Progress and Run
        self.run_button = ctk.CTkButton(self.runner_frame, text="Run Workflow", command=self.run_workflow)
        self.run_button.pack(pady=10)

        self.progress_label = ctk.CTkLabel(self.runner_frame, text="Progress:")
        self.progress_label.pack()

        self.progress_textbox = ctk.CTkTextbox(self.runner_frame, height=200)
        self.progress_textbox.pack(fill="both", expand=True)

    def _get_available_steps(self):
        steps = {}
        # Inspect core modules for public methods
        core_classes = [MediaProcessor, FileSystemManager, FileNamingManager, FileUnlocker]
        for cls in core_classes:
            for name, func in inspect.getmembers(cls, inspect.isfunction):
                if not name.startswith("_") and name != "batch_operation":
                    full_name = f"{cls.__name__}.{name}"
                    steps[full_name] = {
                        "func": func,
                        "params": inspect.signature(func).parameters
                    }
        return steps

    def add_step(self):
        dialog = SelectStepDialog(self, list(self.available_steps.keys()))
        selection = dialog.get_selection()

        if selection:
            step_info = self.available_steps[selection]

            # Create a new step with default parameter values
            new_step = {
                "name": selection,
                "params": {}
            }
            for p, v in step_info["params"].items():
                if p in ['self', 'cls']:
                    continue
                # Variadic params (**kwargs) are not user-configurable
                # fields; storing them (e.g. "kwargs": None) makes the
                # engine pass a bogus keyword the step then rejects.
                if v.kind in (inspect.Parameter.VAR_KEYWORD,
                              inspect.Parameter.VAR_POSITIONAL):
                    continue
                if p in ['input_path', 'src', 'directory', 'path', 'target_path']:
                    new_step["params"][p] = "{input}"
                else:
                    new_step["params"][p] = v.default if v.default is not inspect.Parameter.empty else None

            self.workflow.steps.append(new_step)
            self.update_step_list()

    def update_step_list(self):
        for widget in self.step_listbox.winfo_children():
            widget.destroy()

        for i, step in enumerate(self.workflow.steps):
            button = ctk.CTkButton(self.step_listbox, text=f"{i+1}. {step['name']}", command=lambda i=i: self.on_step_select(i))
            button.pack(fill="x", pady=2)
            if i == self.selected_step_index:
                button.configure(fg_color="blue")

    def remove_step(self):
        if self.selected_step_index != -1:
            del self.workflow.steps[self.selected_step_index]
            self.selected_step_index = -1
            self.update_step_list()
            self.on_step_select(-1) # Clear the config panel


    def move_step(self, direction):
        if self.selected_step_index == -1:
            return

        new_index = self.selected_step_index + direction

        if 0 <= new_index < len(self.workflow.steps):
            self.workflow.steps.insert(new_index, self.workflow.steps.pop(self.selected_step_index))
            self.selected_step_index = new_index
            self.update_step_list()

    def on_step_select(self, index):
        self.selected_step_index = index
        self.update_step_list()

        # Clear previous widgets
        for widget in self.config_frame.winfo_children():
            if widget != self.config_label:
                widget.destroy()

        if index == -1:
            return

        step = self.workflow.steps[index]

        # Create new widgets for the selected step's parameters
        for param, value in step["params"].items():
            frame = ctk.CTkFrame(self.config_frame)
            frame.pack(fill="x", pady=5)
            label = ctk.CTkLabel(frame, text=f"{param}:")
            label.pack(side="left", padx=10)
            entry = ctk.CTkEntry(frame)
            entry.pack(side="left", expand=True, fill="x")
            if value is not None:
                entry.insert(0, str(value))

            # Save the new value when the user types
            entry.bind("<KeyRelease>", lambda e, s=step, p=param, ent=entry: self.update_param(s, p, ent.get()))

    def update_param(self, step, param, value):
        try:
            # Try to evaluate the string as a Python literal
            step["params"][param] = ast.literal_eval(value)
        except (ValueError, SyntaxError):
            # If it fails, just use the raw string
            step["params"][param] = value

    def save_workflow(self):
        filepath = filedialog.asksaveasfilename(defaultextension=".json", filetypes=[("JSON files", "*.json")])
        if filepath:
            try:
                self.workflow.name = os.path.basename(filepath).replace(".json", "")
                self.workflow.output_dir = self.output_dir_entry.get().strip() or None
                self.workflow.save(filepath)
                self.parent.update_status(f"Workflow saved to {filepath}")
            except Exception as e:
                self.handle_error(e)

    def load_workflow(self):
        filepath = filedialog.askopenfilename(filetypes=[("JSON files", "*.json")])
        if filepath:
            try:
                self.workflow = Workflow.load(filepath)
                self.update_step_list()
                self.workflow_entry.delete(0, "end")
                self.workflow_entry.insert(0, self.workflow.name)
                self.output_dir_entry.delete(0, "end")
                if self.workflow.output_dir:
                    self.output_dir_entry.insert(0, self.workflow.output_dir)
                self.parent.update_status(f"Workflow loaded from {filepath}")
            except Exception as e:
                self.handle_error(e)

    def run_workflow(self):
        input_path = self.input_dir_entry.get().strip()
        if not input_path:
            self.handle_error("Please select an input directory.")
            return

        output_path = self.output_dir_entry.get().strip() or None

        engine = WorkflowEngine(self.workflow)
        self.progress_textbox.delete("1.0", "end")

        def progress_callback(message):
            # 🛡️ Aegis: Ensure progress updates are thread-safe.
            self.after(0, lambda msg=message: self._update_progress_safe(msg))

        self.run_in_thread(engine.run, input_path, progress_callback, output_path)

    def _update_progress_safe(self, message):
        self.progress_textbox.insert("end", message + "\n")
        self.progress_textbox.see("end")

if __name__ == "__main__":
    app = App()
    app.mainloop()
