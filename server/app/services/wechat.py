"""微信服务端接口：access_token、小程序码、订阅消息与 P16 虚拟支付协议。

AppSecret、AppKey、session_key、消息密钥与完整支付报文不写日志、不落库。
服务端支付签名直接针对实际发送的原始 JSON，避免二次序列化导致验签失败。
"""
import base64
import hashlib
import hmac
import json
import struct
import threading
import time
from typing import Any, Dict, Optional

import requests
from Crypto.Cipher import AES
from defusedxml import ElementTree as safe_xml

from .. import config
from ..handlers.common import BusinessError

_TOKEN_URL = "https://api.weixin.qq.com/cgi-bin/token"
_QRCODE_URL = "https://api.weixin.qq.com/wxa/getwxacodeunlimit"
_SUBSCRIBE_URL = "https://api.weixin.qq.com/cgi-bin/message/subscribe/send"
_QRCODE_PAGE = "pages/login-confirm/login-confirm"
_REFRESH_AHEAD_SECONDS = 300
_SAFE_ERROR = "小程序码生成失败，请稍后重试"

_lock = threading.Lock()
_cache: Dict[str, Any] = {"value": "", "expires_at": 0.0}


def reset_cache() -> None:
    """供测试与运维手动清空缓存。"""
    with _lock:
        _cache["value"] = ""
        _cache["expires_at"] = 0.0


def get_access_token() -> str:
    now = time.time()
    if _cache["value"] and now < _cache["expires_at"] - _REFRESH_AHEAD_SECONDS:
        return _cache["value"]

    with _lock:
        # 双重检查：并发请求只刷新一次
        now = time.time()
        if _cache["value"] and now < _cache["expires_at"] - _REFRESH_AHEAD_SECONDS:
            return _cache["value"]
        if not config.WX_APPID or not config.WX_SECRET:
            raise BusinessError("服务端未配置微信 AppID/AppSecret")
        try:
            resp = requests.get(
                _TOKEN_URL,
                params={
                    "grant_type": "client_credential",
                    "appid": config.WX_APPID,
                    "secret": config.WX_SECRET,
                },
                timeout=config.WX_HTTP_TIMEOUT,
            )
            resp.raise_for_status()
            data = resp.json()
        except (requests.RequestException, ValueError):
            raise BusinessError(_SAFE_ERROR)

        token = data.get("access_token") if isinstance(data, dict) else None
        if not token:
            raise BusinessError(_SAFE_ERROR)
        try:
            expires_in = int(data.get("expires_in") or 7200)
        except (TypeError, ValueError):
            expires_in = 7200
        _cache["value"] = token
        _cache["expires_at"] = time.time() + expires_in
        return token


def get_unlimited_qrcode(scene: str, page: Optional[str] = None) -> str:
    """生成小程序码，返回可直接放进 <img src> 的 PNG data URL。"""
    access_token = get_access_token()
    payload: Dict[str, Any] = {
        "scene": scene,
        "page": page or _QRCODE_PAGE,
        "check_path": False,
        "env_version": "release",
    }
    try:
        resp = requests.post(
            _QRCODE_URL,
            params={"access_token": access_token},
            json=payload,
            timeout=config.WX_HTTP_TIMEOUT,
        )
        resp.raise_for_status()
    except requests.RequestException:
        raise BusinessError(_SAFE_ERROR)

    content = resp.content or b""
    if not content or _looks_like_error(content):
        raise BusinessError(_SAFE_ERROR)
    return "data:image/png;base64," + base64.b64encode(content).decode("ascii")


def _looks_like_error(content: bytes) -> bool:
    """微信失败时返回 JSON（errcode/errmsg），成功时是 PNG 二进制。"""
    head = content[:1]
    return head in (b"{", b"<")


def send_subscribe_message(openid: str, template_id: str,
                           page: Optional[str] = None,
                           data: Optional[dict] = None) -> Dict[str, Any]:
    """发送订阅消息，统一返回 {errcode, errmsg}（errcode=0 表示成功）。

    约束：任何网络/解析异常都折叠成 errcode=-1，不把微信原始错误透传客户端；
    调用方（services.notify）据 errcode 决定 sent / skipped / failed。
    """
    try:
        access_token = get_access_token()
    except BusinessError:
        return {"errcode": -1, "errmsg": "access_token unavailable"}

    payload: Dict[str, Any] = {
        "touser": openid,
        "template_id": template_id,
        "page": page or "pages/index/index",
        "data": data or {},
    }
    try:
        resp = requests.post(
            _SUBSCRIBE_URL,
            params={"access_token": access_token},
            json=payload,
            timeout=config.WX_HTTP_TIMEOUT,
        )
        resp.raise_for_status()
        result = resp.json()
    except (requests.RequestException, ValueError):
        return {"errcode": -1, "errmsg": "request failed"}

    if not isinstance(result, dict):
        return {"errcode": -1, "errmsg": "invalid response"}
    try:
        errcode = int(result.get("errcode") or 0)
    except (TypeError, ValueError):
        errcode = -1
    return {"errcode": errcode, "errmsg": str(result.get("errmsg") or "")}


# ---------------------------------------------------------------------------
# P16 虚拟支付：两套 HMAC 签名、查单、发货回执与安全模式消息推送
# ---------------------------------------------------------------------------
_QUERY_ORDER_URL = "https://api.weixin.qq.com/xpay/query_order"
_NOTIFY_GOODS_URL = "https://api.weixin.qq.com/xpay/notify_provide_goods"
_PAYMENT_SAFE_ERROR = "微信支付服务暂时不可用，请稍后重试"


def payment_enabled() -> bool:
    return bool(config.PAY_OFFER_ID and config.PAY_APP_KEY
                and config.PAY_NOTIFY_TOKEN and config.PAY_NOTIFY_AES_KEY
                and config.PAY_PRODUCT_MAP)


def require_payment_config() -> None:
    if not payment_enabled():
        raise BusinessError("微信虚拟支付尚未完整配置，暂不能下单")


def calc_pay_sig(uri: str, post_body: str, appkey: Optional[str] = None) -> str:
    key = appkey if appkey is not None else config.PAY_APP_KEY
    return hmac.new(key.encode("utf-8"), (uri + "&" + post_body).encode("utf-8"),
                    hashlib.sha256).hexdigest()


def calc_signature(post_body: str, session_key: str) -> str:
    return hmac.new(session_key.encode("utf-8"), post_body.encode("utf-8"),
                    hashlib.sha256).hexdigest()


def build_payment_data(order: dict, session_key: str) -> dict:
    require_payment_config()
    sign_data = json.dumps({
        "offerId": config.PAY_OFFER_ID,
        "buyQuantity": int(order["months"]),
        "env": 0,
        "currencyType": "CNY",
        "productId": order["product_id"],
        "goodsPrice": int(order["unit_price_fen"]),
        "outTradeNo": order["order_no"],
        "attach": order["attach"],
    }, ensure_ascii=False, separators=(",", ":"))
    return {
        "signData": sign_data,
        "paySig": calc_pay_sig("requestVirtualPayment", sign_data),
        "signature": calc_signature(sign_data, session_key),
        "mode": "short_series_goods",
    }


def _payment_access_token() -> str:
    try:
        return get_access_token()
    except BusinessError:
        raise BusinessError(_PAYMENT_SAFE_ERROR)


def _payment_json(response) -> dict:
    try:
        response.raise_for_status()
        result = response.json()
    except (requests.RequestException, ValueError):
        raise BusinessError(_PAYMENT_SAFE_ERROR)
    if not isinstance(result, dict) or result.get("errcode"):
        raise BusinessError(_PAYMENT_SAFE_ERROR)
    return result


def query_order(openid: str, order_no: str) -> dict:
    require_payment_config()
    body = json.dumps({"openid": openid, "env": 0, "order_id": order_no},
                      ensure_ascii=False, separators=(",", ":"))
    try:
        response = requests.post(
            _QUERY_ORDER_URL,
            params={"access_token": _payment_access_token(),
                    "pay_sig": calc_pay_sig("/xpay/query_order", body)},
            data=body.encode("utf-8"),
            headers={"Content-Type": "application/json"},
            timeout=config.WX_HTTP_TIMEOUT,
        )
    except requests.RequestException:
        raise BusinessError(_PAYMENT_SAFE_ERROR)
    return _payment_json(response)


def notify_provide_goods(order_no: str, wx_order_id: Optional[str]) -> None:
    require_payment_config()
    payload: Dict[str, Any] = {"order_id": order_no, "env": 0}
    if wx_order_id:
        payload["wx_order_id"] = wx_order_id
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    try:
        response = requests.post(
            _NOTIFY_GOODS_URL,
            params={"access_token": _payment_access_token()},
            data=body.encode("utf-8"),
            headers={"Content-Type": "application/json"},
            timeout=config.WX_HTTP_TIMEOUT,
        )
    except requests.RequestException:
        raise BusinessError(_PAYMENT_SAFE_ERROR)
    _payment_json(response)


def _message_signature(token: str, timestamp: str, nonce: str, encrypted: str = "") -> str:
    parts = [token, timestamp, nonce]
    if encrypted:
        parts.append(encrypted)
    return hashlib.sha1("".join(sorted(parts)).encode("utf-8")).hexdigest()


def verify_notify_echo(signature: str, timestamp: str, nonce: str, echostr: str) -> str:
    if not config.PAY_NOTIFY_TOKEN:
        raise BusinessError("支付消息推送未配置")
    expected = _message_signature(config.PAY_NOTIFY_TOKEN, timestamp, nonce)
    if not hmac.compare_digest(expected, str(signature or "")):
        raise BusinessError("支付消息推送验签失败")
    return echostr


def _xml_dict(element) -> dict:
    return {child.tag: (_xml_dict(child) if len(child) else (child.text or "").strip())
            for child in element}


def _parse_xml(raw: bytes):
    upper = raw.upper()
    if b"<!DOCTYPE" in upper or b"<!ENTITY" in upper:
        raise BusinessError("支付消息 XML 不合法")
    try:
        return safe_xml.fromstring(raw)
    except Exception:
        raise BusinessError("支付消息 XML 不合法")


def decrypt_notification(raw: bytes, msg_signature: str,
                         timestamp: str, nonce: str) -> dict:
    if not config.PAY_NOTIFY_TOKEN or not config.PAY_NOTIFY_AES_KEY:
        raise BusinessError("支付消息推送未配置")
    outer = _parse_xml(raw)
    encrypted = outer.findtext("Encrypt") or ""
    expected = _message_signature(config.PAY_NOTIFY_TOKEN, timestamp, nonce, encrypted)
    if not encrypted or not hmac.compare_digest(expected, str(msg_signature or "")):
        raise BusinessError("支付消息推送验签失败")
    try:
        key = base64.b64decode(config.PAY_NOTIFY_AES_KEY + "=", validate=True)
        if len(key) != 32:
            raise ValueError("invalid key length")
        decrypted = AES.new(key, AES.MODE_CBC, key[:16]).decrypt(
            base64.b64decode(encrypted, validate=True))
        pad = decrypted[-1]
        if not 1 <= pad <= 32 or decrypted[-pad:] != bytes([pad]) * pad:
            raise ValueError("invalid padding")
        plain = decrypted[:-pad]
        size = struct.unpack("!I", plain[16:20])[0]
        message = plain[20:20 + size]
        appid = plain[20 + size:].decode("utf-8")
    except (ValueError, IndexError, UnicodeDecodeError, struct.error):
        raise BusinessError("支付消息解密失败")
    if appid != config.WX_APPID:
        raise BusinessError("支付消息 AppID 不匹配")
    root = _parse_xml(message)
    return _xml_dict(root)
