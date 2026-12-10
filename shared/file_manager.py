"""Safe reading and writing of JSON files."""
import json
import os

from shared.errors import StorageError


def create_folder(base_path: str, folder_name: str) -> str:
    folder_path = os.path.join(base_path, folder_name)
    os.makedirs(folder_path, exist_ok=True)
    return folder_path


def write_json(path: str, data) -> None:
    """Write data to a JSON file safely: first to a temp file, then rename it.
    If the program crashes while writing, the old file stays intact."""
    temp_path = path + ".tmp"
    try:
        with open(temp_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(temp_path, path)
    except PermissionError as e:
        raise StorageError(f"No access to file: {path}") from e
    except OSError as e:
        raise StorageError(f"Cannot read or write file {path}: {e}") from e


def read_json(path: str):
    """Read the whole JSON file. Returns None if the file does not exist."""
    if not os.path.exists(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except json.JSONDecodeError as e:
        raise StorageError(f"Saved file is broken: {path}") from e
    except PermissionError as e:
        raise StorageError(f"No access to file: {path}") from e
    except OSError as e:
        raise StorageError(f"Cannot read or write file {path}: {e}") from e
