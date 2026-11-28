"""Arranca Rodi Vision con HTTPS en la red local (para la cámara integrada del móvil).

Los navegadores solo dejan usar la cámara dentro de la página con HTTPS. Este script:
  1. crea (o reutiliza) un certificado autofirmado para las IPs de este portátil
     en data/https/ (ignorado por git; nunca se sube),
  2. arranca el servidor en https://<IP>:8443.

Uso (PowerShell, desde la raíz del repo):
    .venv\\Scripts\\python.exe herramientas\\https_local.py
    .venv\\Scripts\\python.exe herramientas\\https_local.py --puerto 8443 --ip 172.20.10.4

En el móvil, la primera vez saldrá «La conexión no es privada» (es nuestro propio
certificado): «Mostrar detalles» → «visitar este sitio web» (iPhone) o
«Configuración avanzada» → «Acceder» (Android). No necesita internet.
Si cambia la IP del portátil (otra red), se regenera solo.
"""

from __future__ import annotations

import argparse
import datetime as dt
import ipaddress
import socket
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
CARPETA = RAIZ / "data" / "https"
CLAVE = CARPETA / "clave.pem"
CERT = CARPETA / "cert.pem"


def ips_locales(extra: list[str]) -> list[str]:
    ips = {"127.0.0.1", *extra}
    try:
        ips.update(socket.gethostbyname_ex(socket.gethostname())[2])
    except OSError:
        pass
    try:  # IP de la interfaz con ruta por defecto (no envía nada)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            ips.add(s.getsockname()[0])
    except OSError:
        pass
    return sorted(ip for ip in ips if not ip.startswith("169.254."))


def certificado_vale(ips: list[str]) -> bool:
    """¿Existe y cubre todas las IPs actuales y no caduca en 1 día?"""
    if not (CLAVE.exists() and CERT.exists()):
        return False
    from cryptography import x509

    cert = x509.load_pem_x509_certificate(CERT.read_bytes())
    san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    cubiertas = {str(ip) for ip in san.get_values_for_type(x509.IPAddress)}
    caduca = cert.not_valid_after_utc
    return set(ips) <= cubiertas and caduca - dt.datetime.now(dt.timezone.utc) > dt.timedelta(days=1)


def crear_certificado(ips: list[str]) -> None:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    clave = ec.generate_private_key(ec.SECP256R1())
    nombre = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Rodi Vision (local)")])
    ahora = dt.datetime.now(dt.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(nombre)
        .issuer_name(nombre)
        .public_key(clave.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(ahora - dt.timedelta(minutes=5))
        .not_valid_after(ahora + dt.timedelta(days=30))
        .add_extension(
            x509.SubjectAlternativeName(
                [x509.DNSName("localhost")] + [x509.IPAddress(ipaddress.ip_address(ip)) for ip in ips]
            ),
            critical=False,
        )
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(x509.ExtendedKeyUsage([x509.oid.ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .sign(clave, hashes.SHA256())
    )
    CARPETA.mkdir(parents=True, exist_ok=True)
    CLAVE.write_bytes(
        clave.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        )
    )
    CERT.write_bytes(cert.public_bytes(serialization.Encoding.PEM))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Rodi Vision con HTTPS local (cámara del móvil)")
    ap.add_argument("--puerto", type=int, default=8443)
    ap.add_argument("--ip", action="append", default=[], help="IP extra a incluir en el certificado")
    ap.add_argument("--solo-certificado", action="store_true", help="crear el certificado y salir")
    args = ap.parse_args(argv)

    ips = ips_locales(args.ip)
    if certificado_vale(ips):
        print("Certificado existente: vale para", ", ".join(ips))
    else:
        crear_certificado(ips)
        print("Certificado nuevo para", ", ".join(ips))
    if args.solo_certificado:
        return 0

    print("\nAbre en el móvil (misma red):")
    for ip in ips:
        if ip != "127.0.0.1":
            print(f"    https://{ip}:{args.puerto}")
    print("La primera vez acepta el aviso de «conexión no privada» (es nuestro certificado).\n")

    sys.path.insert(0, str(RAIZ))
    import uvicorn

    uvicorn.run(
        "backend.main:app",
        host="0.0.0.0",
        port=args.puerto,
        ssl_keyfile=str(CLAVE),
        ssl_certfile=str(CERT),
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
