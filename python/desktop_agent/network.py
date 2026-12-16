"""所有 HTTP 适配器统一处理本机测试和企业代理。"""

from ipaddress import ip_address


def is_loopback(host: str) -> bool:
    """Windows 的系统代理可能接管本机流量。回环请求直连，其余地址沿用代理配置。"""
    if host.casefold().rstrip(".") == "localhost":
        return True
    try:
        return ip_address(host).is_loopback
    except ValueError:
        return False
