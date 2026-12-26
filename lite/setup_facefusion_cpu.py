"""Optional, explicitly initiated CPU setup for a trusted local FaceFusion source."""
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys


def source_folder(value):
    repo = Path(value).expanduser().resolve(strict=True)
    if not repo.is_dir() or not all((repo / name).is_file()
            for name in ("facefusion.py", "install.py", "requirements.txt")):
        raise ValueError("Chọn thư mục FaceFusion đã giải nén, chứa facefusion.py và install.py.")
    env = repo / ".venv"
    if env.exists() or env.is_symlink():
        raise FileExistsError("Đã có .venv; không ghi đè. Hãy kiểm tra Python hiện có.")
    return repo


def installer_args(help_text):
    if not re.search(r"(?<!\w)--skip-conda\b", help_text) or not re.search(r"\bdefault\b", help_text):
        raise RuntimeError("Installer không công bố lựa chọn CPU/venv. Dùng hướng dẫn Conda chính thức.")
    # Older installers use an option; newer installers use a positional argument.
    if re.search(r"(?<!\w)--onnxruntime\b", help_text):
        return ["--onnxruntime", "default", "--skip-conda"]
    if re.search(r"\{default(?:[,}])", help_text):
        return ["default", "--skip-conda"]
    raise RuntimeError("Không nhận diện được cú pháp CPU của phiên bản FaceFusion này.")


def isolated_env(python):
    env = {k: v for k, v in os.environ.items()
           if not k.upper().startswith(("PYTHON", "PIP_", "CONDA")) and k.upper() != "VIRTUAL_ENV"}
    env["PATH"] = str(python.parent) + os.pathsep + env.get("PATH", "")
    env["VIRTUAL_ENV"] = str(python.parent.parent)
    env["PYTHONUTF8"] = "1"
    env["PYTHONNOUSERSITE"] = "1"
    env["PIP_CONFIG_FILE"] = os.devnull
    env["PIP_REQUIRE_VIRTUALENV"] = "1"
    return env


def setup(repo, *, confirm=input, run=subprocess.run, report=print):
    if sys.version_info[:2] != (3, 12) or struct.calcsize("P") != 8:
        raise RuntimeError("Cần Python 3.12 64-bit riêng cho FaceFusion: https://www.python.org/downloads/")
    repo = source_folder(repo)
    report("Nguồn FaceFusion:", repo)
    report("Sẽ tạo .venv riêng và tải gói CPU qua mạng. Không cài CUDA, không tải mô hình chủ động.")
    report("Chỉ tiếp tục nếu bạn tin cậy mã nguồn FaceFusion và đồng ý tải các gói phụ thuộc.")
    if confirm("Gõ CAI DAT để xác nhận: ").strip() != "CAI DAT":
        report("Đã hủy. Không tạo môi trường.")
        return None
    venv = repo / ".venv"
    # Reserve the path exclusively; never reuse an existing environment.
    venv.mkdir()
    run([sys.executable, "-I", "-m", "venv", str(venv)], cwd=repo, check=True)
    python = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    env = isolated_env(python)
    # FaceFusion installer uses shutil.which('pip'); require the private pip.
    pip = shutil.which("pip", path=env["PATH"])
    if not python.is_file() or not pip or Path(pip).absolute().parent != python.parent.absolute():
        raise RuntimeError("Không xác nhận được pip trong .venv. Dừng để bảo vệ Python khác.")
    help_result = run([str(python), str(repo / "install.py"), "--help"],
                      cwd=repo, env=env, check=True, capture_output=True,
                      encoding="utf-8", errors="replace", timeout=60)
    args = installer_args(help_result.stdout + help_result.stderr)
    run([str(python), str(repo / "install.py"), *args], cwd=repo, env=env, check=True)
    run([str(python), "-I", "-m", "pip", "check"], cwd=repo, env=env, check=True)
    run([str(python), "-I", "-c",
         "import onnxruntime as o; assert 'CPUExecutionProvider' in o.get_available_providers()"],
        cwd=repo, env=env, check=True, timeout=60)
    report("Đã kiểm tra ONNX Runtime CPU:", python)
    report("Mở Creative Studio > Khẩu hình AI > chọn thư mục FaceFusion > Kiểm tra cài đặt.")
    report("Chưa chạy mô hình hoặc xác nhận khả năng tạo khẩu hình.")
    return python


def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    try:
        if len(sys.argv) > 2:
            raise ValueError("Chỉ nhận một đường dẫn thư mục FaceFusion.")
        if len(sys.argv) == 2:
            folder = sys.argv[1]
        else:
            print("Tải nguồn chính thức: https://github.com/facefusion/facefusion")
            print("Giải nén vào thư mục riêng trước khi chọn.")
            from tkinter import Tk, filedialog
            root = Tk()
            root.withdraw()
            try:
                folder = filedialog.askdirectory(title="Chọn thư mục FaceFusion đã giải nén")
            finally:
                root.destroy()
        if folder:
            setup(folder)
        else:
            print("Đã hủy.")
        return 0
    except (Exception, KeyboardInterrupt) as error:
        print("DỪNG:", error, file=sys.stderr)
        print("Nếu .venv đã được tạo, giữ nguyên để kiểm tra lỗi; không tự xóa hoặc cài lại.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
