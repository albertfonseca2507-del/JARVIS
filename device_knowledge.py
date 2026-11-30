"""Local system and browser lookups plus an explicit web-answer fallback."""

import ctypes
import json
import os
import platform
import re
import shutil
import sqlite3
import urllib.error
import urllib.request
from ctypes import wintypes
from pathlib import Path
from urllib.parse import quote_plus, urlencode, urlsplit


_BROWSER_PROCESS_NAMES = {
    "brave.exe": "Brave",
    "chrome.exe": "Google Chrome",
    "firefox.exe": "Firefox",
    "msedge.exe": "Microsoft Edge",
    "opera.exe": "Opera",
    "vivaldi.exe": "Vivaldi",
}


def _normalize(text):
    import unicodedata

    return " ".join(
        unicodedata.normalize("NFKD", text.lower())
        .encode("ascii", "ignore")
        .decode("ascii")
        .split()
    )


def browser_profiles():
    local = os.environ.get("LOCALAPPDATA")
    roaming = os.environ.get("APPDATA")
    roots = []
    if local:
        local = Path(local)
        roots.extend(
            [
                ("Google Chrome", local / "Google" / "Chrome" / "User Data", "chromium", True),
                ("Microsoft Edge", local / "Microsoft" / "Edge" / "User Data", "chromium", True),
                ("Brave", local / "BraveSoftware" / "Brave-Browser" / "User Data", "chromium", True),
                ("Vivaldi", local / "Vivaldi" / "User Data", "chromium", True),
            ]
        )
    if roaming:
        roaming = Path(roaming)
        roots.extend(
            [
                ("Opera", roaming / "Opera Software" / "Opera Stable", "chromium", False),
                ("Opera GX", roaming / "Opera Software" / "Opera GX Stable", "chromium", False),
                ("Firefox", roaming / "Mozilla" / "Firefox" / "Profiles", "firefox", True),
            ]
        )

    profiles = []
    for browser, root, kind, contains_profiles in roots:
        if not root.is_dir():
            continue
        try:
            folders = [folder for folder in root.iterdir() if folder.is_dir()] if contains_profiles else [root]
        except OSError as error:
            print(f"No pude revisar los perfiles de {browser}: {error}")
            continue
        for folder in folders:
            if kind == "firefox":
                history = folder / "places.sqlite"
                bookmarks = history
            else:
                history = folder / "History"
                bookmarks = folder / "Bookmarks"
            if history.is_file() or bookmarks.is_file():
                profiles.append(
                    {
                        "browser": browser,
                        "profile": folder.name,
                        "kind": kind,
                        "history": history if history.is_file() else None,
                        "bookmarks": bookmarks if bookmarks.is_file() else None,
                    }
                )
    return profiles


def installed_program_names():
    if os.name != "nt":
        return []

    import winreg

    uninstall_key = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"
    programs = set()
    views = (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY)
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for view in views:
            try:
                root = winreg.OpenKey(hive, uninstall_key, 0, winreg.KEY_READ | view)
            except FileNotFoundError:
                continue
            with root:
                for index in range(winreg.QueryInfoKey(root)[0]):
                    try:
                        subkey_name = winreg.EnumKey(root, index)
                        with winreg.OpenKey(root, subkey_name) as app:
                            name = winreg.QueryValueEx(app, "DisplayName")[0]
                    except FileNotFoundError:
                        continue
                    if isinstance(name, str) and name.strip():
                        programs.add(name.strip())
    return sorted(programs, key=str.casefold)


def installed_browser_names():
    names = {profile["browser"] for profile in browser_profiles()}
    patterns = (
        ("google chrome", "Google Chrome"),
        ("microsoft edge", "Microsoft Edge"),
        ("brave", "Brave"),
        ("firefox", "Firefox"),
        ("opera gx", "Opera GX"),
        ("opera", "Opera"),
        ("vivaldi", "Vivaldi"),
    )
    for program in installed_program_names():
        normalized = _normalize(program)
        if "webview" in normalized:
            continue
        for pattern, browser in patterns:
            if pattern in normalized:
                names.add(browser)
                break
    return sorted(names)


def _selected_browser(question):
    normalized = _normalize(question)
    aliases = (
        ("opera gx", "Opera GX"),
        ("google chrome", "Google Chrome"),
        ("chrome", "Google Chrome"),
        ("microsoft edge", "Microsoft Edge"),
        ("edge", "Microsoft Edge"),
        ("brave", "Brave"),
        ("firefox", "Firefox"),
        ("vivaldi", "Vivaldi"),
        ("opera", "Opera"),
    )
    for alias, browser in aliases:
        if re.search(rf"\b{re.escape(alias)}\b", normalized):
            return browser
    return None


def is_browser_question(question):
    normalized = _normalize(question)
    if any(
        term in normalized
        for term in (
            "navegador",
            "historial",
            "marcador",
            "favorito",
            "pestana",
            "ventanas abiertas",
            "paginas abiertas",
            "paginas visite",
            "sitios visite",
            "busqueda que hice",
        )
    ):
        return True
    return _selected_browser(normalized) is not None and any(
        term in normalized
        for term in (
            "visite",
            "visitado",
            "visitadas",
            "visitas",
            "vi en",
            "busque",
            "busqueda",
            "paginas",
            "sitios",
            "historial",
            "favoritos",
            "marcadores",
        )
    )


def is_system_question(question):
    normalized = _normalize(question)
    if any(
        term in normalized
        for term in (
            "este equipo",
            "mi equipo",
            "computadora",
            "ordenador",
            "mi pc",
            "sistema operativo",
            "memoria",
            "ram",
            "procesador",
            "cpu",
            "disco",
            "espacio",
            "almacenamiento",
            "aplicaciones",
            "programa instalado",
        )
    ):
        return True
    if "windows" in normalized and any(
        term in normalized for term in ("version", "mi equipo", "mi pc", "sistema")
    ):
        return True
    return "instalado" in normalized and any(
        term in normalized for term in ("tengo ", "esta instalado", "esta instalada")
    )


def is_local_question(question):
    return is_browser_question(question) or is_system_question(question)


def _readonly_database(path):
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)


def _site_host(url):
    try:
        parsed = urlsplit(url)
    except ValueError:
        return None
    if parsed.scheme not in ("http", "https"):
        return None
    return parsed.hostname


def _read_history_profile(profile, limit):
    connection = _readonly_database(profile["history"])
    try:
        if profile["kind"] == "firefox":
            rows = connection.execute(
                "SELECT title, url, last_visit_date FROM moz_places "
                "WHERE last_visit_date > 0 ORDER BY last_visit_date DESC LIMIT ?",
                (limit,),
            ).fetchall()
        else:
            rows = connection.execute(
                "SELECT title, url, last_visit_time FROM urls "
                "WHERE last_visit_time > 0 ORDER BY last_visit_time DESC LIMIT ?",
                (limit,),
            ).fetchall()
    finally:
        connection.close()

    results = []
    for title, url, visited in rows:
        host = _site_host(url)
        if not host:
            continue
        timestamp = float(visited) / 1_000_000
        if profile["kind"] == "chromium":
            timestamp -= 11_644_473_600
        label = " ".join((title or host).split())[:80]
        results.append((timestamp, f"{label} ({host}, {profile['browser']})"))
    return results


def _read_chromium_bookmarks(path, browser):
    data = json.loads(path.read_text(encoding="utf-8"))
    results = []

    def visit(node):
        if not isinstance(node, dict):
            return
        if node.get("type") == "url":
            url = node.get("url", "")
            host = _site_host(url)
            if host:
                title = " ".join((node.get("name") or host).split())[:80]
                results.append(f"{title} ({host}, {browser})")
        for child in node.get("children", []):
            visit(child)

    for root in data.get("roots", {}).values():
        visit(root)
    return results


def _read_firefox_bookmarks(path, browser):
    connection = _readonly_database(path)
    try:
        rows = connection.execute(
            "SELECT p.title, p.url FROM moz_bookmarks AS b "
            "JOIN moz_places AS p ON p.id = b.fk "
            "WHERE b.type = 1 AND p.url LIKE 'http%' "
            "ORDER BY b.id DESC LIMIT 50"
        ).fetchall()
    finally:
        connection.close()

    results = []
    for title, url in rows:
        host = _site_host(url)
        if host:
            label = " ".join((title or host).split())[:80]
            results.append(f"{label} ({host}, {browser})")
    return results


def _matching_profiles(question, field):
    profiles = browser_profiles()
    browser = _selected_browser(question)
    if browser:
        profiles = [profile for profile in profiles if profile["browser"] == browser]
    return [profile for profile in profiles if profile[field] is not None]


def browser_history_answer(question):
    profiles = _matching_profiles(question, "history")
    if not profiles:
        return "No encontré historiales disponibles para ese navegador."
    results = []
    failures = 0
    for profile in profiles:
        try:
            results.extend(_read_history_profile(profile, 10))
        except sqlite3.Error:
            failures += 1
    results.sort(key=lambda result: result[0], reverse=True)
    if not results:
        if failures:
            return "No pude leer algunos historiales; cierra el navegador e inténtalo otra vez."
        return "No encontré páginas recientes en esos historiales."
    answer = "Tus páginas visitadas más recientes son: " + "; ".join(
        label for _, label in results[:5]
    )
    if failures:
        answer += ". No pude leer uno o más perfiles; cierra los navegadores e inténtalo otra vez."
    return answer


def browser_bookmarks_answer(question):
    profiles = _matching_profiles(question, "bookmarks")
    if not profiles:
        return "No encontré marcadores disponibles para ese navegador."
    results = []
    failures = 0
    for profile in profiles:
        try:
            if profile["kind"] == "firefox":
                results.extend(_read_firefox_bookmarks(profile["bookmarks"], profile["browser"]))
            else:
                results.extend(_read_chromium_bookmarks(profile["bookmarks"], profile["browser"]))
        except (OSError, ValueError, sqlite3.Error):
            failures += 1
    results = list(dict.fromkeys(results))
    if not results:
        if failures:
            return "No pude leer algunos marcadores. Cierra el navegador e inténtalo otra vez."
        return "No encontré marcadores guardados."
    answer = "Algunos de tus marcadores son: " + "; ".join(results[:5])
    if failures:
        answer += ". No pude leer uno o más perfiles; cierra los navegadores e inténtalo otra vez."
    return answer


def open_browser_window_titles():
    if os.name != "nt":
        return []

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsWindowVisible.restype = wintypes.BOOL
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextLengthW.restype = ctypes.c_int
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowTextW.restype = ctypes.c_int
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.LPWSTR,
        ctypes.POINTER(wintypes.DWORD),
    ]
    kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL

    titles = []
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    @callback_type
    def visit_window(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if not length:
            return True
        title_buffer = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, title_buffer, length + 1)
        process_id = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(process_id))
        process = kernel32.OpenProcess(0x1000, False, process_id.value)
        if not process:
            return True
        try:
            path_buffer = ctypes.create_unicode_buffer(1024)
            path_length = wintypes.DWORD(len(path_buffer))
            if kernel32.QueryFullProcessImageNameW(
                process, 0, path_buffer, ctypes.byref(path_length)
            ):
                browser = _BROWSER_PROCESS_NAMES.get(Path(path_buffer.value).name.lower())
                if browser:
                    titles.append(f"{browser}: {title_buffer.value}")
        finally:
            kernel32.CloseHandle(process)
        return True

    enum_windows = user32.EnumWindows
    enum_windows.argtypes = [callback_type, wintypes.LPARAM]
    enum_windows.restype = wintypes.BOOL
    if not enum_windows(visit_window, 0):
        raise OSError(ctypes.get_last_error(), "No se pudieron consultar las ventanas.")
    return list(dict.fromkeys(titles))


def _browser_tabs_answer():
    titles = open_browser_window_titles()
    if not titles:
        return "No encontré ventanas abiertas de navegador."
    return "Las pestañas visibles muestran: " + "; ".join(titles[:5])


def _memory_gib():
    if os.name != "nt":
        return None

    class MemoryStatus(ctypes.Structure):
        _fields_ = [
            ("dwLength", ctypes.c_ulong),
            ("dwMemoryLoad", ctypes.c_ulong),
            ("ullTotalPhys", ctypes.c_ulonglong),
            ("ullAvailPhys", ctypes.c_ulonglong),
            ("ullTotalPageFile", ctypes.c_ulonglong),
            ("ullAvailPageFile", ctypes.c_ulonglong),
            ("ullTotalVirtual", ctypes.c_ulonglong),
            ("ullAvailVirtual", ctypes.c_ulonglong),
            ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
        ]

    status = MemoryStatus()
    status.dwLength = ctypes.sizeof(status)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        return None
    return status.ullTotalPhys / (1024 ** 3)


def _installed_apps_answer(question):
    programs = installed_program_names()
    if not programs:
        return "No pude obtener la lista de aplicaciones instaladas."
    normalized = _normalize(question)
    if any(term in normalized for term in ("aplicacion", "programa", "lista")):
        return f"Encontré {len(programs)} aplicaciones instaladas. Algunas son: " + "; ".join(programs[:5])
    query_terms = {
        term
        for term in re.findall(r"[a-z0-9.+-]+", normalized)
        if len(term) > 2 and term not in {"tengo", "instalado", "instalada", "esta", "que"}
    }
    matches = [
        program for program in programs
        if any(term in _normalize(program) for term in query_terms)
    ]
    if matches:
        return "Sí, está instalada: " + ", ".join(matches[:3])
    return "No encontré esa aplicación en la lista de programas instalados."


def system_answer(question):
    normalized = _normalize(question)
    if (
        "aplicacion" in normalized
        or "programa" in normalized
        or ("instalado" in normalized and "tengo " in normalized)
    ):
        return _installed_apps_answer(question)

    memory = _memory_gib()
    drive = Path.home().anchor or "C:\\"
    disk = shutil.disk_usage(drive)
    processor = platform.processor() or "no identificado"
    memory_text = f"{memory:.1f} GB" if memory is not None else "no disponible"
    disk_free = disk.free / (1024 ** 3)
    disk_total = disk.total / (1024 ** 3)

    if "memoria" in normalized or re.search(r"\bram\b", normalized):
        return f"Este equipo tiene {memory_text} de memoria RAM."
    if any(term in normalized for term in ("disco", "espacio", "almacenamiento")):
        return f"En la unidad {drive} hay {disk_free:.1f} GB libres de {disk_total:.1f} GB."
    if any(term in normalized for term in ("procesador", "cpu")):
        return f"El procesador es {processor}, con {os.cpu_count() or 'un número desconocido'} procesadores lógicos."
    return (
        f"Este equipo se llama {platform.node()}. Usa {platform.system()} {platform.release()}. "
        f"Su procesador es {processor}, tiene {memory_text} de RAM y "
        f"{disk_free:.1f} GB libres en {drive}."
    )


def answer_local_question(question):
    normalized = _normalize(question)
    if any(term in normalized for term in ("pestana", "ventanas abiertas", "paginas abiertas")):
        return _browser_tabs_answer()
    if any(term in normalized for term in ("marcador", "favorito")):
        return browser_bookmarks_answer(question)
    if "historial" in normalized or (
        _selected_browser(question)
        and any(
            term in normalized
            for term in (
                "visite",
                "visitado",
                "visitadas",
                "visitas",
                "vi en",
                "busqueda",
                "busque",
            )
        )
    ):
        return browser_history_answer(question)
    if is_browser_question(question):
        browsers = installed_browser_names()
        if browsers:
            return "Los navegadores encontrados son: " + ", ".join(browsers) + "."
        return "No encontré navegadores instalados ni perfiles de navegación."
    return system_answer(question)


def _related_topic_texts(topics):
    for topic in topics:
        if not isinstance(topic, dict):
            continue
        if topic.get("Text"):
            yield topic["Text"]
        yield from _related_topic_texts(topic.get("Topics", []))


def answer_web_question(question):
    query = " ".join(question.split())[:300]
    if not query:
        return "Dime qué pregunta quieres que busque."

    params = urlencode(
        {
            "q": query,
            "format": "json",
            "no_html": "1",
            "skip_disambig": "1",
            "kl": "es-es",
        }
    )
    request = urllib.request.Request(
        f"https://api.duckduckgo.com/?{params}",
        headers={"User-Agent": "VIERNES local assistant"},
    )
    try:
        with urllib.request.urlopen(request, timeout=3) as response:
            payload = json.loads(response.read(1_000_000).decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, UnicodeDecodeError, json.JSONDecodeError) as error:
        print(f"No se pudo consultar la búsqueda web: {error}")
        return (
            "No pude consultar internet. Las funciones locales siguen disponibles; "
            "las preguntas generales requieren conexión."
        )

    answer = payload.get("Answer") or payload.get("AbstractText") or payload.get("Definition")
    source = payload.get("AbstractSource") or payload.get("DefinitionSource")
    if not answer:
        answer = next(_related_topic_texts(payload.get("RelatedTopics", [])), "")
        source = source or "DuckDuckGo"
    if answer:
        answer = " ".join(answer.split())
        if len(answer) > 320:
            answer = answer[:317].rsplit(" ", 1)[0] + "..."
        return f"{answer} Fuente: {source}." if source else answer

    import webbrowser

    webbrowser.open("https://www.google.com/search?q=" + quote_plus(query))
    return "No encontré una respuesta breve; abrí resultados de búsqueda en Google."
