"""Local search over WhatsApp chat exports selected by the user."""

import codecs
import unicodedata
from collections import deque
from pathlib import Path


def _normalize(text):
    return (
        unicodedata.normalize("NFKD", text.casefold())
        .encode("ascii", "ignore")
        .decode("ascii")
    )


def save_export_directory(directory, settings_path):
    directory = Path(directory).expanduser().resolve(strict=True)
    if not directory.is_dir():
        raise NotADirectoryError(f"No es una carpeta: {directory}")
    settings_path = Path(settings_path)
    settings_path.parent.mkdir(parents=True, exist_ok=True)
    settings_path.write_text(str(directory), encoding="utf-8")
    return directory


def load_export_directory(settings_path):
    settings_path = Path(settings_path)
    try:
        directory = settings_path.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return None
    if not directory:
        raise ValueError("La carpeta de exportaciones guardada está vacía.")
    return Path(directory)


def _text_encoding(path):
    decoder = codecs.getincrementaldecoder("utf-8-sig")()
    try:
        with path.open("rb") as file:
            while True:
                block = file.read(65536)
                if not block:
                    break
                decoder.decode(block)
            decoder.decode(b"", final=True)
        return "utf-8-sig"
    except UnicodeDecodeError:
        return "cp1252"


def search_exported_messages(directory, query, limit=5):
    directory = Path(directory)
    if not directory.is_dir():
        raise FileNotFoundError(f"No existe la carpeta de exportaciones: {directory}")
    normalized_query = _normalize(query.strip())
    if not normalized_query:
        raise ValueError("Indica una palabra o frase para buscar.")
    if limit < 1:
        raise ValueError("El límite de resultados debe ser positivo.")

    files = sorted(
        (
            path for path in directory.glob("*.txt")
            if path.is_file() and not path.is_symlink()
        ),
        key=lambda path: path.name.casefold(),
    )
    results = deque(maxlen=limit)
    total_matches = 0
    files_scanned = 0
    files_skipped = 0

    for path in files:
        try:
            encoding = _text_encoding(path)
            with path.open("r", encoding=encoding) as file:
                for line_number, line in enumerate(file, start=1):
                    if normalized_query in _normalize(line):
                        total_matches += 1
                        results.append(
                            (path.stem, line_number, " ".join(line.split())[:280])
                        )
            files_scanned += 1
        except OSError:
            files_skipped += 1

    return list(results), total_matches, files_scanned, files_skipped
