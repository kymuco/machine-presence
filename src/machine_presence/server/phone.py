from __future__ import annotations

from dataclasses import dataclass

from machine_presence.diagnostics.network import NetworkInfo
from machine_presence.server.auth import is_public_bind, is_wildcard_bind
from machine_presence.server.qr import qr_svg_for_text


@dataclass(frozen=True, slots=True)
class PhoneConnectionCandidate:
    kind: str
    label: str
    host: str
    url: str
    recommended: bool = False

    def to_dict(self) -> dict[str, bool | str]:
        return {
            "kind": self.kind,
            "label": self.label,
            "host": self.host,
            "url": self.url,
            "recommended": self.recommended,
        }


@dataclass(frozen=True, slots=True)
class PhoneConnectionInfo:
    phone_ready: bool
    best_url: str | None
    best_path: str
    best_path_label: str
    summary: str
    bind_host: str
    port: int
    public_bind: bool
    wildcard_bind: bool
    candidates: tuple[PhoneConnectionCandidate, ...]
    qr_svg: str | None = None
    qr_error: str | None = None

    def to_dict(self) -> dict[str, object]:
        data: dict[str, object] = {
            "phone_ready": self.phone_ready,
            "best_url": self.best_url,
            "best_path": self.best_path,
            "best_path_label": self.best_path_label,
            "summary": self.summary,
            "bind_host": self.bind_host,
            "port": self.port,
            "public_bind": self.public_bind,
            "wildcard_bind": self.wildcard_bind,
            "candidates": [candidate.to_dict() for candidate in self.candidates],
        }
        if self.qr_svg is not None:
            data["qr_svg"] = self.qr_svg
        if self.qr_error is not None:
            data["qr_error"] = self.qr_error
        return data


def build_phone_connection_info(
    *,
    bind_host: str,
    port: int,
    network: NetworkInfo,
    scheme: str = "http",
) -> PhoneConnectionInfo:
    normalized_host = bind_host.strip()
    wildcard_bind = is_wildcard_bind(normalized_host)
    public_bind = is_public_bind(normalized_host)
    candidates = _connection_candidates(
        bind_host=normalized_host,
        port=port,
        network=network,
        scheme=scheme,
    )

    best = candidates[0] if candidates else None
    if best is None:
        return PhoneConnectionInfo(
            phone_ready=False,
            best_url=None,
            best_path="local_only",
            best_path_label="Local only",
            summary=(
                "Server is bound to a local-only address. Start serve on a concrete "
                "Tailscale/LAN IP to open the panel from a phone."
            ),
            bind_host=normalized_host,
            port=port,
            public_bind=public_bind,
            wildcard_bind=wildcard_bind,
            candidates=(),
        )

    qr_svg: str | None = None
    qr_error: str | None = None
    try:
        qr_svg = qr_svg_for_text(best.url)
    except ValueError as exc:
        qr_error = str(exc)

    summary = _summary_for_best_path(best, wildcard_bind=wildcard_bind)
    return PhoneConnectionInfo(
        phone_ready=True,
        best_url=best.url,
        best_path=best.kind,
        best_path_label=best.label,
        summary=summary,
        bind_host=normalized_host,
        port=port,
        public_bind=public_bind,
        wildcard_bind=wildcard_bind,
        candidates=candidates,
        qr_svg=qr_svg,
        qr_error=qr_error,
    )


def _connection_candidates(
    *,
    bind_host: str,
    port: int,
    network: NetworkInfo,
    scheme: str,
) -> tuple[PhoneConnectionCandidate, ...]:
    if _is_local_only(bind_host):
        return ()

    if is_wildcard_bind(bind_host):
        hosts = [
            *(
                _candidate("tailscale", "Tailscale", host, port, scheme)
                for host in network.tailscale_ipv4
            ),
            *(_candidate("lan", "LAN", host, port, scheme) for host in network.lan_ipv4),
        ]
        return _mark_first_recommended(tuple(hosts))

    kind, label = _classify_specific_host(bind_host, network)
    return (
        PhoneConnectionCandidate(
            kind=kind,
            label=label,
            host=bind_host,
            url=_url_for_host(bind_host, port, scheme),
            recommended=True,
        ),
    )


def _candidate(
    kind: str,
    label: str,
    host: str,
    port: int,
    scheme: str,
) -> PhoneConnectionCandidate:
    return PhoneConnectionCandidate(
        kind=kind,
        label=label,
        host=host,
        url=_url_for_host(host, port, scheme),
    )


def _mark_first_recommended(
    candidates: tuple[PhoneConnectionCandidate, ...],
) -> tuple[PhoneConnectionCandidate, ...]:
    if not candidates:
        return candidates
    first = candidates[0]
    return (
        PhoneConnectionCandidate(
            kind=first.kind,
            label=first.label,
            host=first.host,
            url=first.url,
            recommended=True,
        ),
        *candidates[1:],
    )


def _classify_specific_host(host: str, network: NetworkInfo) -> tuple[str, str]:
    if host in network.tailscale_ipv4 or host.endswith(".ts.net"):
        return "tailscale", "Tailscale"
    if host in network.lan_ipv4:
        return "lan", "LAN"
    return "private", "Private network"


def _summary_for_best_path(candidate: PhoneConnectionCandidate, *, wildcard_bind: bool) -> str:
    if wildcard_bind:
        return (
            f"Best phone path is {candidate.label}. Server is using wildcard bind, "
            "so prefer restarting on this specific address when possible."
        )
    return f"Best phone path is {candidate.label} via {candidate.host}."


def _url_for_host(host: str, port: int, scheme: str) -> str:
    display_host = f"[{host}]" if ":" in host and not host.startswith("[") else host
    return f"{scheme}://{display_host}:{port}/"


def _is_local_only(host: str) -> bool:
    normalized = host.strip().lower()
    return normalized in {"127.0.0.1", "localhost", "::1", "[::1]"} or normalized.startswith(
        "127."
    )
