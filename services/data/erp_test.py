"""Conexión a ERP.TEST para los SELECT de Análisis de Desempeño."""

import os
from contextlib import contextmanager
from pathlib import Path

import pyodbc
from dotenv import dotenv_values

ENV_PATH = Path(__file__).resolve().parents[2] / ".env"
DATABASE = "ERP.TEST"


def _opciones_conexion():
    archivo = dotenv_values(ENV_PATH, encoding="utf-8-sig")

    def leer(nombre, defecto=""):
        return os.environ.get(nombre, archivo.get(nombre) or defecto)

    base = leer("SQLSRV_ERP_TEST_DB", DATABASE).strip()
    if base.upper() != DATABASE:
        raise ValueError("SQLSRV_ERP_TEST_DB debe apuntar a ERP.TEST.")

    confianza = leer("SQLSRV_ERP_TEST_TRUST_SERVER_CERTIFICATE", "no").strip().lower()
    if confianza not in {"yes", "no"}:
        raise ValueError("SQLSRV_ERP_TEST_TRUST_SERVER_CERTIFICATE debe ser yes o no.")

    host = leer("SQLSRV_ERP_TEST_HOST").strip() or leer("SQLSRV_ERP_HOST").strip()
    usuario = leer("SQLSRV_ERP_USER")
    clave = leer("SQLSRV_ERP_PASSWORD")
    if not all((host, usuario, clave)):
        raise ValueError("La conexión a ERP.TEST requiere servidor, usuario y contraseña.")

    puerto = leer("SQLSRV_ERP_PORT", "1433").strip()
    if not puerto.isascii() or not puerto.isdecimal() or not 1 <= int(puerto) <= 65535:
        raise ValueError("SQLSRV_ERP_PORT debe ser un puerto válido.")

    return {
        "DRIVER": "ODBC Driver 18 for SQL Server",
        "SERVER": f"tcp:{host},{puerto}",
        "DATABASE": DATABASE,
        "UID": usuario,
        "PWD": clave,
        "Encrypt": "yes",
        "TrustServerCertificate": confianza,
        "ApplicationIntent": "ReadOnly",
    }


@contextmanager
def conectar_erp_test():
    """Abre y cierra una conexión para consultas al ERP de pruebas."""
    opciones = _opciones_conexion()
    cadena = ";".join(
        f"{clave}={{{valor.replace('}', '}}')}}}" for clave, valor in opciones.items()
    )
    conexion = pyodbc.connect(cadena, timeout=8, autocommit=True)
    try:
        yield conexion
    finally:
        conexion.close()
