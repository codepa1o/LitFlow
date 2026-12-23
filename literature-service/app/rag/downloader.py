from __future__ import annotations

import hashlib
import ipaddress
import re
import socket
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urljoin, urlparse

import httpx

from .config import RagConfig


class DownloadError(RuntimeError):
    pass


@dataclass(frozen=True)
class DownloadedFile:
    path: Path
    relative_path: str
    sha256: str
    size_bytes: int


def _safe_paper_dir(paper_id: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]", "_", str(paper_id or ""))[:120]
    return cleaned or hashlib.sha1(str(paper_id).encode("utf-8")).hexdigest()[:20]


def _is_public_address(host: str, port: int) -> bool:
    try:
        addresses = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise DownloadError(f"无法解析 PDF 地址主机：{host}") from exc
    if not addresses:
        raise DownloadError(f"PDF 地址主机没有可用 DNS 记录：{host}")
    for family, _, _, _, sockaddr in addresses:
        ip_text = sockaddr[0]
        try:
            address = ipaddress.ip_address(ip_text)
        except ValueError:
            continue
        if (
            address.is_private
            or address.is_loopback
            or address.is_link_local
            or address.is_multicast
            or address.is_reserved
            or address.is_unspecified
        ):
            return False
    return True


class PdfDownloader:
    def __init__(self, config: RagConfig) -> None:
        self.config = config
        self.root = config.storage_dir.resolve()
        self.max_bytes = max(1, config.max_file_mb) * 1024 * 1024

    def validate_url(self, url: str) -> str:
        cleaned = str(url or "").strip()
        parsed = urlparse(cleaned)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise DownloadError("仅允许 http/https 的开放获取 PDF 地址")
        if parsed.username or parsed.password:
            raise DownloadError("PDF 地址不能包含认证信息")
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        if not self.config.allow_private_hosts and not _is_public_address(parsed.hostname, port):
            raise DownloadError("PDF 地址解析到私有或保留网络，已拒绝访问")
        return cleaned

    def save_bytes(
        self,
        paper_id: str,
        data: bytes,
        *,
        suffix: str = ".pdf",
    ) -> DownloadedFile:
        if not data:
            raise DownloadError("PDF 文件为空")
        if len(data) > self.max_bytes:
            raise DownloadError(
                f"PDF 文件超过大小限制（{self.config.max_file_mb} MB）"
            )
        if suffix.lower() == ".pdf" and b"%PDF-" not in data[:1024]:
            raise DownloadError("下载内容不是有效 PDF")
        digest = hashlib.sha256(data).hexdigest()
        directory = (self.root / "documents" / _safe_paper_dir(paper_id)).resolve()
        if self.root not in directory.parents and directory != self.root:
            raise DownloadError("非法文档存储路径")
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / f"{digest}{suffix.lower()}"
        if not path.exists():
            path.write_bytes(data)
        return DownloadedFile(
            path=path,
            relative_path=path.relative_to(self.root).as_posix(),
            sha256=digest,
            size_bytes=len(data),
        )

    def download(self, paper_id: str, url: str) -> DownloadedFile:
        current = self.validate_url(url)
        timeout = httpx.Timeout(
            self.config.download_timeout_seconds,
            connect=min(10.0, self.config.download_timeout_seconds),
        )
        headers = {
            "User-Agent": "LitFlow-RAG/1.0 (+https://localhost)",
            "Accept": "application/pdf,application/octet-stream;q=0.9,*/*;q=0.5",
        }
        try:
            with httpx.Client(
                timeout=timeout,
                headers=headers,
                follow_redirects=False,
            ) as client:
                for _ in range(6):
                    with client.stream("GET", current) as response:
                        if response.status_code in {301, 302, 303, 307, 308}:
                            location = response.headers.get("location")
                            if not location:
                                raise DownloadError("PDF 地址重定向缺少 Location")
                            current = self.validate_url(urljoin(current, location))
                            continue
                        if response.status_code < 200 or response.status_code >= 300:
                            raise DownloadError(
                                f"PDF 下载失败：HTTP {response.status_code}"
                            )
                        content_length = response.headers.get("content-length")
                        if content_length:
                            try:
                                if int(content_length) > self.max_bytes:
                                    raise DownloadError(
                                        f"PDF 文件超过大小限制（{self.config.max_file_mb} MB）"
                                    )
                            except ValueError:
                                pass
                        chunks: list[bytes] = []
                        total = 0
                        for part in response.iter_bytes():
                            total += len(part)
                            if total > self.max_bytes:
                                raise DownloadError(
                                    f"PDF 文件超过大小限制（{self.config.max_file_mb} MB）"
                                )
                            chunks.append(part)
                        return self.save_bytes(paper_id, b"".join(chunks))
                raise DownloadError("PDF 地址重定向次数过多")
        except DownloadError:
            raise
        except httpx.HTTPError as exc:
            raise DownloadError(f"PDF 下载请求失败：{exc}") from exc

    def resolve_stored_path(self, relative_path: str) -> Path | None:
        if not relative_path:
            return None
        candidate = (self.root / relative_path).resolve()
        if self.root not in candidate.parents and candidate != self.root:
            return None
        if not candidate.is_file():
            return None
        return candidate

    def delete_stored_file(self, relative_path: str) -> bool:
        path = self.resolve_stored_path(relative_path)
        if path is None:
            return False
        try:
            path.unlink()
        except OSError:
            return False
        parent = path.parent
        try:
            if parent != self.root and not any(parent.iterdir()):
                parent.rmdir()
        except OSError:
            pass
        return True
