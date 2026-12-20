"""reseau — client HTTP minimal sur le SOCKS5 local de Tor (stdlib seule), fail-closed.

Copie autonome de la brique `instagram-pro` : aucune dependance a une autre
brique. Contrat identique a celui du pack `osint-anon` :

  * tout le trafic sort par 127.0.0.1:9052 (Tor local), en SOCKS5h (ATYP=3) :
    aucun nom n'est resolu localement, c'est le noeud de sortie qui resout ;
  * `enable_guard()` fait echouer toute connexion hors du proxy (loopback) ;
  * une identite SOCKS5 (user/pass) = un circuit Tor stable et distinct
    (`IsolateSOCKSAuth`, valeur par defaut de Tor). Mesure du 20/12/2026 : 3 identites -> 3 IP de sortie differentes, la meme identite
    redonne la meme IP.
"""
from __future__ import annotations

import gzip
import json
import os
import secrets
import socket
import ssl
import struct
import time
from urllib.parse import urljoin, urlsplit

DEFAULT_PROXY = ("127.0.0.1", 9052)
UA = "Mozilla/5.0 (X11; Linux x86_64; rv:128.0) Gecko/20100101 Firefox/128.0"


class ProxyError(RuntimeError):
    """Le proxy SOCKS5 est absent, refuse la destination ou casse."""


class BlockedByPolicy(RuntimeError):
    """Tentative de connexion directe (hors proxy) : refusee."""


def proxy_addr() -> tuple[str, int]:
    raw = os.environ.get("SOCIAL_SOCKS", "").strip()
    if raw:
        host, _, port = raw.rpartition(":")
        if host and port.isdigit():
            return host, int(port)
    return DEFAULT_PROXY


_guard_installed = False


def enable_guard() -> tuple[str, int]:
    """Fail-closed : apres cet appel, seul le proxy SOCKS5 est joignable."""
    global _guard_installed
    host, port = proxy_addr()
    if _guard_installed:
        return host, port

    orig_connect = socket.socket.connect
    orig_connect_ex = socket.socket.connect_ex

    def _allowed(address):
        try:
            h, p = address[0], int(address[1])
        except (TypeError, ValueError, IndexError):
            return False
        return h in ("127.0.0.1", "::1") and p == port

    def guarded_connect(self, address):
        if not _allowed(address):
            raise BlockedByPolicy(
                "connexion directe refusee: %r (seul le proxy SOCKS5 %s:%d est autorise)"
                % (address, host, port))
        return orig_connect(self, address)

    def guarded_connect_ex(self, address):
        if not _allowed(address):
            raise BlockedByPolicy(
                "connexion directe refusee: %r (seul le proxy SOCKS5 %s:%d est autorise)"
                % (address, host, port))
        return orig_connect_ex(self, address)

    socket.socket.connect = guarded_connect          # type: ignore[method-assign]
    socket.socket.connect_ex = guarded_connect_ex    # type: ignore[method-assign]
    _guard_installed = True
    return host, port


def _recv_exact(sock: socket.socket, n: int) -> bytes:
    buf = b""
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ProxyError("connexion SOCKS5 fermee par le proxy")
        buf += chunk
    return buf


def _is_ipv4(host: str) -> bool:
    parts = host.split(".")
    if len(parts) != 4:
        return False
    return all(p.isdigit() and 0 <= int(p) <= 255 for p in parts)


_REP = {
    1: "echec general du proxy",
    2: "connexion non autorisee par la politique du proxy",
    3: "reseau injoignable",
    4: "hote injoignable",
    5: "connexion refusee",
    6: "TTL expire",
    7: "commande non supportee",
    8: "type d'adresse non supporte",
}


def _socks_open(host: str, port: int, timeout: float,
                identite: str | None = None) -> socket.socket:
    """Ouvre un tunnel SOCKS5 vers (host, port) ; host peut etre un nom (ATYP 3).

    Avec `identite`, propose l'authentification user/pass (methode 0x02) : Tor
    isole alors le circuit par identite (IsolateSOCKSAuth).
    """
    phost, pport = proxy_addr()
    try:
        sock = socket.create_connection((phost, pport), timeout)
    except OSError as e:
        raise ProxyError("proxy SOCKS5 %s:%d injoignable: %s" % (phost, pport, e)) from e
    sock.settimeout(timeout)
    try:
        if identite:
            sock.sendall(b"\x05\x02\x00\x02")
            rep = _recv_exact(sock, 2)
            if rep[0] != 5:
                raise ProxyError("handshake SOCKS5 invalide")
            if rep[1] == 0x02:
                user = identite.encode("utf-8")[:255]
                passw = b"x"
                sock.sendall(b"\x01" + bytes([len(user)]) + user
                             + bytes([len(passw)]) + passw)
                if _recv_exact(sock, 2)[1] != 0:
                    raise ProxyError("authentification SOCKS5 (identite) refusee")
            elif rep[1] != 0x00:
                raise ProxyError("handshake SOCKS5 refuse (methode %d)" % rep[1])
        else:
            sock.sendall(b"\x05\x01\x00")            # SOCKS5, 1 methode, no-auth
            if _recv_exact(sock, 2) != b"\x05\x00":
                raise ProxyError("handshake SOCKS5 refuse (methode non supportee)")
        if _is_ipv4(host):
            dest = b"\x01" + socket.inet_aton(host)
        elif ":" in host:
            try:
                dest = b"\x04" + socket.inet_pton(socket.AF_INET6, host)
            except OSError as e:
                raise ProxyError("IPv6 invalide: %s" % host) from e
        else:
            name = host.encode("idna")
            if len(name) > 255:
                raise ProxyError("nom d'hote trop long pour SOCKS5")
            dest = b"\x03" + bytes([len(name)]) + name
        sock.sendall(b"\x05\x01\x00" + dest + struct.pack("!H", port))
        head = _recv_exact(sock, 4)
        if head[0] != 5:
            raise ProxyError("reponse SOCKS5 invalide")
        if head[1] != 0:
            raise ProxyError("SOCKS5: %s" % _REP.get(head[1], "code %d" % head[1]))
        atyp = head[3]
        if atyp == 1:
            _recv_exact(sock, 6)
        elif atyp == 4:
            _recv_exact(sock, 18)
        elif atyp == 3:
            ln = _recv_exact(sock, 1)[0]
            _recv_exact(sock, ln + 2)
        else:
            raise ProxyError("type d'adresse de retour inconnu")
        return sock
    except Exception:
        try:
            sock.close()
        except OSError:
            pass
        raise


class Response:
    __slots__ = ("status", "headers", "body", "url")

    def __init__(self, status, headers, body, url):
        self.status = status
        self.headers = headers
        self.body = body
        self.url = url

    def text(self) -> str:
        return self.body.decode("utf-8", "replace")

    def json(self):
        try:
            return json.loads(self.text())
        except ValueError:
            return None


def _decode_chunked(data: bytes) -> bytes:
    out = bytearray()
    i = 0
    while True:
        j = data.find(b"\r\n", i)
        if j < 0:
            break
        try:
            size = int(data[i:j].split(b";")[0].strip() or b"0", 16)
        except ValueError:
            break
        if size == 0:
            break
        start = j + 2
        out += data[start:start + size]
        i = start + size + 2
    return bytes(out)


def _read_response(sock: socket.socket, max_bytes: int) -> tuple[int, dict, bytes]:
    raw = bytearray()
    while b"\r\n\r\n" not in raw and len(raw) < 65536:
        chunk = sock.recv(8192)
        if not chunk:
            break
        raw += chunk
    sep = raw.find(b"\r\n\r\n")
    if sep < 0:
        raise ProxyError("reponse HTTP tronquee (en-tetes illisibles)")
    head = bytes(raw[:sep]).decode("latin-1")
    rest = bytearray(raw[sep + 4:])
    lines = head.split("\r\n")
    parts = lines[0].split(" ", 2)
    if len(parts) < 2 or not parts[1].isdigit():
        raise ProxyError("statut HTTP illisible: %r" % lines[0][:80])
    status = int(parts[1])
    headers: dict[str, str] = {}
    for line in lines[1:]:
        name, _, value = line.partition(":")
        headers[name.strip().lower()] = value.strip()
    chunked = "chunked" in headers.get("transfer-encoding", "").lower()
    while len(rest) < max_bytes:
        try:
            chunk = sock.recv(65536)
        except socket.timeout:
            break
        if not chunk:
            break
        rest += chunk
    body = bytes(rest)
    if chunked:
        body = _decode_chunked(body)
    if headers.get("content-encoding", "").lower() == "gzip":
        try:
            body = gzip.decompress(body)
        except OSError:
            pass
    return status, headers, body[:max_bytes]


def charger_cookies(chemin: str) -> list[tuple[str, str, str]]:
    """Charge un fichier de cookies au format Netscape -> [(domaine, nom, valeur)].

    Sert au mode « compte de collecte » (option --cookies) : les cookies sont
    alors joints aux requetes des domaines concernes. Aucun cookie n'est envoye
    sans cette option explicite.
    """
    out: list[tuple[str, str, str]] = []
    with open(chemin, encoding="utf-8", errors="replace") as f:
        for ligne in f:
            l = ligne.rstrip("\r\n")
            if not l:
                continue
            if l.startswith("#HttpOnly_"):
                l = l[len("#HttpOnly_"):]
            elif l.startswith("#"):
                continue
            cols = l.split("\t")
            if len(cols) >= 7:
                out.append((cols[0].lstrip(".").lower(), cols[5], cols[6]))
    return out


class Session:
    """Un circuit Tor (une identite SOCKS5) + un journal de requetes."""

    def __init__(self, identite: str, cookies=None, timeout: float = 25.0,
                 max_bytes: int = 4_000_000, ua: str = UA):
        self.identite = identite
        self.cookies = list(cookies or [])
        self.timeout = timeout
        self.max_bytes = max_bytes
        self.ua = ua
        self.journal: list[dict] = []

    def _entete_cookie(self, host: str):
        if not self.cookies:
            return None
        h = host.lower()
        vals = ["%s=%s" % (n, v) for d, n, v in self.cookies
                if h == d or h.endswith("." + d)]
        return "; ".join(vals) if vals else None

    def get(self, url: str, headers: dict | None = None, timeout: float | None = None,
            max_bytes: int | None = None, redirects: int = 4) -> Response:
        timeout = timeout or self.timeout
        max_bytes = max_bytes or self.max_bytes
        base = {"User-Agent": self.ua,
                "Accept": "text/html,application/xhtml+xml,*/*;q=0.8",
                "Accept-Language": "en-US,en;q=0.9", "Accept-Encoding": "gzip",
                "Connection": "close"}
        if headers:
            base.update(headers)
        courant = url
        vus = 0
        while True:
            sp = urlsplit(courant)
            if sp.scheme not in ("http", "https") or not sp.hostname:
                raise ProxyError("URL refusee (schema ou hote): %r" % courant[:120])
            port = sp.port or (443 if sp.scheme == "https" else 80)
            chemin = sp.path or "/"
            if sp.query:
                chemin += "?" + sp.query
            hdrs = dict(base)
            ck = self._entete_cookie(sp.hostname)
            if ck:
                hdrs["Cookie"] = ck
            t0 = time.monotonic()
            rec = {"ts": round(time.time(), 3), "hote": sp.hostname,
                   "chemin": chemin[:160], "identite": self.identite}
            try:
                sock = _socks_open(sp.hostname, port, timeout, self.identite)
                try:
                    if sp.scheme == "https":
                        ctx = ssl.create_default_context()
                        sock = ctx.wrap_socket(sock, server_hostname=sp.hostname)
                    hote_entete = (sp.hostname if sp.port is None
                                   else "%s:%d" % (sp.hostname, port))
                    lignes = ["GET %s HTTP/1.1" % chemin, "Host: %s" % hote_entete]
                    lignes += ["%s: %s" % (k, v) for k, v in hdrs.items()]
                    sock.sendall(("\r\n".join(lignes) + "\r\n\r\n").encode("latin-1"))
                    status, rh, body = _read_response(sock, max_bytes)
                finally:
                    try:
                        sock.close()
                    except OSError:
                        pass
            except (ProxyError, OSError) as e:
                rec.update({"code": None, "octets": 0,
                            "ms": int((time.monotonic() - t0) * 1000),
                            "erreur": "%s: %s" % (type(e).__name__, str(e)[:150])})
                self.journal.append(rec)
                raise
            rec.update({"code": status, "octets": len(body),
                        "ms": int((time.monotonic() - t0) * 1000)})
            self.journal.append(rec)
            if status in (301, 302, 303, 307, 308) and "location" in rh and vus < redirects:
                courant = urljoin(courant, rh["location"])
                vus += 1
                continue
            return Response(status, rh, body, courant)


def verifier_tor(session: Session | None = None) -> dict:
    """Sortie Tor verifiee (`IsTor=true`) via check.torproject.org."""
    s = session or Session("verif-" + secrets.token_hex(3), timeout=20.0)
    try:
        rep = s.get("https://check.torproject.org/api/ip")
    except (ProxyError, OSError) as e:
        return {"tor": False, "ip": None, "erreur": str(e)[:200], "identite": s.identite}
    obj = rep.json() or {}
    return {"tor": bool(obj.get("IsTor")), "ip": obj.get("IP"), "code": rep.status,
            "identite": s.identite}
