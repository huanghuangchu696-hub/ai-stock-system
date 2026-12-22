"""带超时、重试和中文报错的 HTTP 请求封装。"""
from __future__ import annotations

import os
import ssl
import threading
import time
from typing import Any, Optional

import httpx

DEFAULT_TIMEOUT = 10.0  # 秒
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)


class DataSourceError(Exception):
    """数据源请求失败。message 为可直接展示给用户的中文说明。"""


_client: Optional[httpx.Client] = None
_client_lock = threading.Lock()


def get_client() -> httpx.Client:
    """全局复用的 HTTP 客户端。

    默认按系统环境变量使用代理。个别环境的 NO_PROXY 里带有 httpx 解析不了的
    IPv6 写法（如 ::1），这时改为只读取 HTTPS_PROXY / HTTP_PROXY 手动设置代理。
    """
    global _client
    with _client_lock:
        if _client is None:
            # 使用操作系统的证书库校验 HTTPS（公司网络或代理自带根证书时也能正常工作）
            verify = ssl.create_default_context()
            try:
                _client = httpx.Client(follow_redirects=True, verify=verify)
            except (httpx.InvalidURL, ValueError):
                proxy = None
                for name in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"):
                    if os.environ.get(name):
                        proxy = os.environ[name]
                        break
                _client = httpx.Client(follow_redirects=True, trust_env=False, proxy=proxy, verify=verify)
        return _client


def get_json(
    url: str,
    params: Optional[dict] = None,
    *,
    timeout: float = DEFAULT_TIMEOUT,
    retries: int = 1,
    source: str = "数据源",
    referer: str = "https://data.eastmoney.com/",
) -> Any:
    """GET 请求并解析 JSON。失败时抛出 DataSourceError（中文原因）。"""
    headers = {"User-Agent": USER_AGENT, "Referer": referer}
    last_error = f"{source}请求失败"
    for attempt in range(retries + 1):
        try:
            resp = get_client().get(url, params=params, headers=headers, timeout=timeout)
        except httpx.TimeoutException:
            last_error = f"{source}响应超时（超过 {timeout:.0f} 秒）"
        except httpx.HTTPError as exc:
            last_error = f"{source}网络错误：{type(exc).__name__}"
        except httpx.InvalidURL:
            raise DataSourceError(f"{source}请求失败：本机的代理或网址配置有误")
        else:
            if resp.status_code == 403:
                # 被拒绝时重试没有意义
                raise DataSourceError(f"{source}拒绝了请求（HTTP 403）")
            if resp.status_code != 200:
                last_error = f"{source}返回异常状态（HTTP {resp.status_code}）"
            else:
                try:
                    return resp.json()
                except ValueError:
                    last_error = f"{source}返回的内容不是合法 JSON"
        if attempt < retries:
            time.sleep(0.6)
    raise DataSourceError(last_error)
