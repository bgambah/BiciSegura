"""Configuración local de Gmail para el usuario de Windows que ejecuta Django."""
import ctypes
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile


def credential_path():
    return Path(os.environ['LOCALAPPDATA']) / 'BiciSegura' / 'gmail.dpapi'


def use_local_mail():
    return os.name == 'nt' and not any(os.getenv(k) for k in (
        'EMAIL_HOST', 'EMAIL_BACKEND', 'EMAIL_HOST_USER', 'EMAIL_HOST_PASSWORD',
    ))


class Blob(ctypes.Structure):
    _fields_ = [('size', ctypes.c_uint32), ('data', ctypes.c_void_p)]


def protect(data, *, decrypt=False):
    """DPAPI con el perfil actual de Windows, sin diálogos interactivos."""
    crypt = ctypes.WinDLL('crypt32', use_last_error=True)
    operation = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    buffer = ctypes.create_string_buffer(data)
    source = Blob(len(data), ctypes.addressof(buffer))
    result = Blob()
    if not operation(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(result)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.string_at(result.data, result.size)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(result.data))


def save_account(email, password, port):
    path = credential_path()
    encrypted = protect(json.dumps([email, password, port]).encode())
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        temp.write(encrypted)
    Path(temp.name).replace(path)


def load_account():
    return json.loads(protect(credential_path().read_bytes(), decrypt=True))


def gmail_settings(email, password, port=587):
    if port not in (465, 587):
        raise ValueError('Puerto SMTP no válido')
    return {
        'EMAIL_BACKEND': 'django.core.mail.backends.smtp.EmailBackend',
        'EMAIL_HOST': 'smtp.gmail.com', 'EMAIL_PORT': port,
        'EMAIL_USE_TLS': port == 587, 'EMAIL_USE_SSL': port == 465,
        'EMAIL_TIMEOUT': 15,
        'EMAIL_HOST_USER': email, 'EMAIL_HOST_PASSWORD': password,
        'DEFAULT_FROM_EMAIL': f'BiciSegura <{email}>',
    }
