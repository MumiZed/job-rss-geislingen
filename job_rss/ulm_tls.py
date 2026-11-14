"""Complete Ulm's missing certificate chain without disabling verification.

The public intermediate is distributed by GlobalSign at
https://secure.globalsign.com/cacert/gsgccr46alphasslca2025.crt.
The portal must still present a valid certificate for its hostname.
"""

from pathlib import Path
import ssl
from urllib.parse import urlsplit


def context_for_url(url: str) -> ssl.SSLContext | None:
    if urlsplit(url).scheme.lower() != "https" or urlsplit(url).hostname != "bewerbung.ulm.de":
        return None
    context = ssl.create_default_context()
    context.load_verify_locations(cafile=str(Path(__file__).with_name("globalsign_ulm_intermediate.pem")))
    return context
