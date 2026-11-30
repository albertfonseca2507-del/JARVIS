"""Local Office application and document operations for Windows."""

import csv
import ctypes
import os
import re
import shutil
import subprocess
from contextlib import contextmanager
from itertools import islice
from pathlib import Path
from urllib.parse import urlencode


_OFFICE_EXECUTABLES = {
    "word": ("WINWORD.EXE", "Word.Application", "Microsoft Word"),
    "excel": ("EXCEL.EXE", "Excel.Application", "Microsoft Excel"),
    "powerpoint": ("POWERPNT.EXE", "PowerPoint.Application", "Microsoft PowerPoint"),
    "outlook": ("OUTLOOK.EXE", "Outlook.Application", "Microsoft Outlook"),
    "onenote": ("ONENOTE.EXE", "OneNote.Application", "Microsoft OneNote"),
    "access": ("MSACCESS.EXE", "Access.Application", "Microsoft Access"),
}
_OFFICE_ALIASES = {
    "word": "word",
    "microsoft word": "word",
    "excel": "excel",
    "microsoft excel": "excel",
    "powerpoint": "powerpoint",
    "power point": "powerpoint",
    "microsoft powerpoint": "powerpoint",
    "outlook": "outlook",
    "outlook clasico": "outlook",
    "onenote": "onenote",
    "one note": "onenote",
    "access": "access",
    "microsoft access": "access",
}
_OFFICE_EXTENSIONS = {
    ".doc", ".docm", ".docx", ".dot", ".dotm", ".dotx", ".rtf",
    ".xls", ".xlsb", ".xlsm", ".xlsx", ".xlt", ".xltm", ".xltx", ".csv",
    ".ppt", ".pptm", ".pptx", ".pot", ".potm", ".potx", ".pps", ".ppsm", ".ppsx",
    ".accdb", ".mdb", ".one", ".msg", ".pst",
}
_READABLE_EXTENSIONS = {
    ".doc", ".docm", ".docx", ".dot", ".dotm", ".dotx", ".rtf",
    ".xls", ".xlsb", ".xlsm", ".xlsx", ".xlt", ".xltm", ".xltx", ".csv",
    ".ppt", ".pptm", ".pptx", ".pot", ".potm", ".potx", ".pps", ".ppsm", ".ppsx",
}
_EDITABLE_EXTENSIONS = {
    ".doc", ".docm", ".docx", ".rtf",
    ".xls", ".xlsb", ".xlsm", ".xlsx", ".csv",
    ".ppt", ".pptm", ".pptx",
}
_SKIPPED_DIRECTORY_NAMES = {
    "$recycle.bin",
    "program files",
    "program files (x86)",
    "programdata",
    "recovery",
    "system volume information",
    "windows",
    "windowsapps",
}
_MAX_DOCUMENT_TEXT = 1600
WHATSAPP_APP_ID = "5319275A.WhatsAppDesktop_cv1g1gvanyjgm!App"


def _normalize(text):
    import unicodedata

    return (
        unicodedata.normalize("NFKD", text.casefold())
        .encode("ascii", "ignore")
        .decode("ascii")
        .strip()
    )


def office_app_name(name):
    return _OFFICE_ALIASES.get(_normalize(name))


def office_executable(name):
    app = office_app_name(name)
    if not app:
        return None
    executable = _OFFICE_EXECUTABLES[app][0]
    if os.name == "nt":
        import winreg

        subkey = rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{executable}"
        for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
                try:
                    with winreg.OpenKey(hive, subkey, 0, winreg.KEY_READ | view) as key:
                        path = Path(winreg.QueryValueEx(key, "")[0].strip('"'))
                    if path.is_file():
                        return path
                except OSError:
                    continue

        roots = {
            os.environ.get("ProgramW6432"),
            os.environ.get("ProgramFiles"),
            os.environ.get("ProgramFiles(x86)"),
        }
        for root in filter(None, roots):
            path = Path(root) / "Microsoft Office" / "root" / "Office16" / executable
            if path.is_file():
                return path
    else:
        located = shutil.which(executable)
        if located:
            return Path(located)
    return None


def open_office_app(name):
    app = office_app_name(name)
    path = office_executable(name)
    if not app or not path:
        raise FileNotFoundError(f"No encontré {name} instalado en este equipo.")
    subprocess.Popen([str(path)])
    return _OFFICE_EXECUTABLES[app][2]


def open_whatsapp():
    if os.name != "nt":
        raise OSError("La aplicación de WhatsApp de escritorio solo está disponible en Windows.")
    subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{WHATSAPP_APP_ID}"])


def whatsapp_chat_url(phone, message):
    if not re.fullmatch(r"\+?[0-9\s().-]+", phone.strip()):
        raise ValueError("Usa el teléfono con código de país, entre 8 y 15 dígitos.")
    digits = re.sub(r"[^0-9]", "", phone)
    if not 8 <= len(digits) <= 15:
        raise ValueError("Usa el teléfono con código de país, entre 8 y 15 dígitos.")
    return f"https://wa.me/{digits}?{urlencode({'text': message})}"


def _fixed_drive_roots():
    if os.name != "nt":
        return [Path.home()]

    get_drive_type = ctypes.windll.kernel32.GetDriveTypeW
    get_drive_type.argtypes = [ctypes.c_wchar_p]
    get_drive_type.restype = ctypes.c_uint
    drive_mask = ctypes.windll.kernel32.GetLogicalDrives()
    return [
        Path(f"{chr(ord('A') + index)}:\\")
        for index in range(26)
        if drive_mask & (1 << index)
        and get_drive_type(f"{chr(ord('A') + index)}:\\") == 3
    ]


def find_office_documents(query, roots=None, limit=8):
    terms = [term for term in _normalize(query).split() if term]
    if not terms:
        return [], 0

    matches = []
    errors = 0

    def record_error(_):
        nonlocal errors
        errors += 1

    for root in roots if roots is not None else _fixed_drive_roots():
        root = Path(root)
        if not root.is_dir():
            continue
        for directory, subdirectories, filenames in os.walk(
            root, onerror=record_error, followlinks=False
        ):
            subdirectories[:] = [
                name for name in subdirectories
                if name.casefold() not in _SKIPPED_DIRECTORY_NAMES
            ]
            for filename in filenames:
                path = Path(directory) / filename
                if path.suffix.casefold() not in _OFFICE_EXTENSIONS:
                    continue
                name = _normalize(path.stem)
                if all(term in name for term in terms):
                    matches.append(path)
                    if len(matches) >= limit:
                        return matches, errors
    return matches, errors


@contextmanager
def _office_application(progid):
    try:
        import pythoncom
        import pywintypes
        import win32com.client
    except ImportError as error:
        raise RuntimeError("Falta pywin32; instálalo con: python -m pip install pywin32") from error

    pythoncom.CoInitialize()
    app = None
    try:
        app = win32com.client.DispatchEx(progid)
        if progid != "PowerPoint.Application":
            app.Visible = False
        app.DisplayAlerts = 0
        if hasattr(app, "AutomationSecurity"):
            app.AutomationSecurity = 3
        if hasattr(app, "AskToUpdateLinks"):
            app.AskToUpdateLinks = False
        yield app
    except pywintypes.com_error as error:
        raise OSError("Microsoft Office no pudo abrir o procesar el documento.") from error
    finally:
        try:
            if app is not None:
                app.Quit()
        except pywintypes.com_error as error:
            raise OSError("Microsoft Office no pudo cerrar la operación de forma normal.") from error
        finally:
            pythoncom.CoUninitialize()


def _read_word(path):
    with _office_application("Word.Application") as app:
        document = app.Documents.Open(
            str(path),
            ConfirmConversions=False,
            ReadOnly=True,
            AddToRecentFiles=False,
            Visible=False,
        )
        try:
            return document.Content.Text
        finally:
            document.Close(False)


def _read_excel(path):
    with _office_application("Excel.Application") as app:
        workbook = app.Workbooks.Open(
            Filename=str(path),
            UpdateLinks=0,
            ReadOnly=True,
            AddToMru=False,
            IgnoreReadOnlyRecommended=True,
        )
        try:
            sections = []
            for sheet in workbook.Worksheets:
                used = sheet.UsedRange
                rows = min(used.Rows.Count, 20)
                columns = min(used.Columns.Count, 8)
                lines = []
                for row_index in range(1, rows + 1):
                    values = [
                        used.Cells(row_index, column_index).Value
                        for column_index in range(1, columns + 1)
                    ]
                    lines.append(" | ".join("" if value is None else str(value) for value in values))
                sections.append(f"{sheet.Name}: " + "\n".join(lines))
                if sum(len(section) for section in sections) >= _MAX_DOCUMENT_TEXT:
                    break
            return "\n".join(sections)
        finally:
            workbook.Close(False)


def _read_powerpoint(path):
    with _office_application("PowerPoint.Application") as app:
        presentation = app.Presentations.Open(
            str(path), ReadOnly=True, Untitled=False, WithWindow=False
        )
        try:
            sections = []
            for slide in list(presentation.Slides)[:20]:
                for shape in slide.Shapes:
                    if shape.HasTextFrame and shape.TextFrame.HasText:
                        text = shape.TextFrame.TextRange.Text.strip()
                        if text:
                            sections.append(text)
            return "\n".join(sections)
        finally:
            presentation.Close()


def read_office_document(path):
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError("No encontré ese archivo.")
    extension = path.suffix.casefold()
    if extension not in _READABLE_EXTENSIONS:
        raise ValueError("Puedo leer documentos de Word, Excel, PowerPoint, CSV y RTF.")
    if extension == ".csv":
        read_encoding, _ = _csv_encodings(path)
        with path.open("r", encoding=read_encoding, newline="") as file:
            rows = list(islice(csv.reader(file), 20))
        text = "\n".join(" | ".join(row) for row in rows)
    elif extension in {".doc", ".docm", ".docx", ".dot", ".dotm", ".dotx", ".rtf"}:
        text = _read_word(path)
    elif extension in {".xls", ".xlsb", ".xlsm", ".xlsx", ".xlt", ".xltm", ".xltx"}:
        text = _read_excel(path)
    else:
        text = _read_powerpoint(path)
    return " ".join(text.split())[:_MAX_DOCUMENT_TEXT]


def is_editable_office_document(path):
    return Path(path).suffix.casefold() in _EDITABLE_EXTENSIONS


def _csv_encodings(path):
    try:
        with Path(path).open("r", encoding="utf-8-sig") as file:
            while file.read(65536):
                pass
        return "utf-8-sig", "utf-8"
    except UnicodeDecodeError:
        return "cp1252", "cp1252"


def append_to_office_document(path, text):
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError("No encontré ese archivo.")
    extension = path.suffix.casefold()
    if extension in {".doc", ".docm", ".docx", ".rtf"}:
        with _office_application("Word.Application") as app:
            document = app.Documents.Open(
                str(path),
                ConfirmConversions=False,
                ReadOnly=False,
                AddToRecentFiles=False,
                Visible=False,
            )
            try:
                document.Content.InsertAfter(f"\r\n{text}")
                document.Save()
            finally:
                document.Close(False)
    elif extension in {".xls", ".xlsb", ".xlsm", ".xlsx"}:
        with _office_application("Excel.Application") as app:
            workbook = app.Workbooks.Open(
                Filename=str(path),
                UpdateLinks=0,
                ReadOnly=False,
                AddToMru=False,
                IgnoreReadOnlyRecommended=True,
            )
            try:
                sheet = workbook.Worksheets(1)
                last_row = sheet.Cells(sheet.Rows.Count, 1).End(-4162).Row
                if sheet.Cells(last_row, 1).Value not in (None, ""):
                    last_row += 1
                sheet.Cells(last_row, 1).Value = text
                workbook.Save()
            finally:
                workbook.Close(False)
    elif extension in {".ppt", ".pptm", ".pptx"}:
        with _office_application("PowerPoint.Application") as app:
            presentation = app.Presentations.Open(
                str(path), ReadOnly=False, Untitled=False, WithWindow=False
            )
            try:
                slide = presentation.Slides.Add(presentation.Slides.Count + 1, 2)
                slide.Shapes.Title.TextFrame.TextRange.Text = "Nota"
                slide.Shapes.Placeholders(2).TextFrame.TextRange.Text = text
                presentation.Save()
            finally:
                presentation.Close()
    elif extension == ".csv":
        _, append_encoding = _csv_encodings(path)
        with path.open("a", encoding=append_encoding, newline="") as file:
            csv.writer(file).writerow([text])
    else:
        raise ValueError("La edición automática está disponible para Word, Excel, PowerPoint y CSV.")
    return path.name


def is_office_request(command):
    normalized = _normalize(command)
    return any(
        normalized.startswith(prefix)
        for prefix in (
            "busca documento ",
            "busca archivo ",
            "busca archivos de office ",
            "lee documento ",
            "lee archivo ",
            "agrega al documento ",
            "anade al documento ",
        )
    ) or any(
        term in normalized
        for term in (
            "documento",
            "archivo",
            "office",
            "outlook",
            "correo",
            "onenote",
            "one note",
            "access",
            "excel",
            "word",
            "powerpoint",
            "presentacion",
            "hoja de calculo",
        )
    )


def is_whatsapp_question(command):
    normalized = _normalize(command)
    return "whatsapp" in normalized or any(
        phrase in normalized
        for phrase in (
            "quien me mando un mensaje",
            "quien me envio un mensaje",
            "quien me escribio",
            "mensajes recientes",
            "mis conversaciones",
        )
    )


def office_document_query(command, action):
    prefixes = {
        "search": ("busca archivos de office ", "busca documento ", "busca archivo "),
        "read": ("lee documento ", "lee archivo "),
        "append": ("agrega al documento ", "añade al documento ", "anade al documento "),
    }
    normalized = command.casefold()
    for prefix in prefixes[action]:
        if normalized.startswith(prefix):
            return command[len(prefix):].strip()
    return ""
