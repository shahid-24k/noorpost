"""
publisher/token_manager.py — Meta Graph API Token Management & Diagnostics
Validates Instagram Graph API access tokens, inspects permissions,
and provides clear diagnostic reporting without leaking credentials.
"""

import os
import json
import urllib.request
import urllib.parse
from datetime import datetime, timezone
from typing import Dict, Any, Optional, Tuple

import config
from logger import log

DEFAULT_GRAPH_VERSION = "v21.0"
GRAPH_BASE_URL = f"https://graph.facebook.com/{DEFAULT_GRAPH_VERSION}"

# Required permissions for Instagram Reels publishing & media reading
REQUIRED_PERMISSIONS = {
    "instagram_basic",
    "instagram_content_publish",
}


def mask_token(token: Optional[str]) -> str:
    """Mask token safely for logs: keeps first 4 and last 4 chars."""
    if not token:
        return "[NOT SET]"
    if len(token) <= 10:
        return "[REDACTED]"
    return f"{token[:4]}...{token[-4:]}"


class AuthErrorCode:
    MISSING_CREDENTIALS = "MISSING_CREDENTIALS"
    TOKEN_EXPIRED = "TOKEN_EXPIRED"
    TOKEN_REVOKED = "TOKEN_REVOKED"
    INSUFFICIENT_PERMISSIONS = "INSUFFICIENT_PERMISSIONS"
    RATE_LIMIT = "RATE_LIMIT"
    NETWORK_ERROR = "NETWORK_ERROR"
    UNKNOWN = "UNKNOWN"


class TokenManager:
    """Manages Instagram Graph API access tokens and diagnostics."""

    def __init__(
        self,
        access_token: Optional[str] = None,
        account_id: Optional[str] = None,
        graph_version: str = DEFAULT_GRAPH_VERSION,
    ):
        self.access_token = (
            access_token
            or getattr(config, "INSTAGRAM_ACCESS_TOKEN", None)
            or os.environ.get("INSTAGRAM_ACCESS_TOKEN")
        )
        self.account_id = (
            account_id
            or getattr(config, "INSTAGRAM_ACCOUNT_ID", None)
            or os.environ.get("INSTAGRAM_ACCOUNT_ID")
            or "17841463111853515"
        )
        self.graph_version = graph_version
        self.base_url = f"https://graph.facebook.com/{graph_version}"

    def is_configured(self) -> bool:
        """Check if minimum required credentials exist."""
        return bool(self.access_token and self.account_id)

    def diagnose_credentials(self) -> Dict[str, Any]:
        """
        Diagnostic inspection of configured credentials without leaking secrets.
        Returns detailed status dictionary.
        """
        status: Dict[str, Any] = {
            "configured": self.is_configured(),
            "account_id": self.account_id,
            "token_present": bool(self.access_token),
            "token_preview": mask_token(self.access_token),
            "valid": False,
            "error_code": None,
            "error_message": None,
            "expires_at": None,
            "days_until_expiry": None,
            "scopes": [],
        }

        if not self.access_token:
            status["error_code"] = AuthErrorCode.MISSING_CREDENTIALS
            status["error_message"] = "INSTAGRAM_ACCESS_TOKEN secret is not configured in environment or .env"
            return status

        # Validate with Meta Graph API
        url = f"{self.base_url}/me?fields=id,name&access_token={urllib.parse.quote(self.access_token)}"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "NoorPost-Publisher/2.3"})
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                status["valid"] = True
                status["user_info"] = data
                log(f"✅ Instagram token validated successfully for user/page ID {data.get('id')}")
        except urllib.error.HTTPError as e:
            try:
                err_data = json.loads(e.read().decode("utf-8"))
                fb_err = err_data.get("error", {})
                code = fb_err.get("code")
                subcode = fb_err.get("error_subcode")
                msg = fb_err.get("message", str(e))

                if code == 190:
                    if subcode in (463, 467):
                        status["error_code"] = AuthErrorCode.TOKEN_EXPIRED
                    else:
                        status["error_code"] = AuthErrorCode.TOKEN_REVOKED
                elif code in (4, 17, 32):
                    status["error_code"] = AuthErrorCode.RATE_LIMIT
                elif code in (10, 200):
                    status["error_code"] = AuthErrorCode.INSUFFICIENT_PERMISSIONS
                else:
                    status["error_code"] = AuthErrorCode.UNKNOWN

                status["error_message"] = f"Meta Graph API error (code {code}, subcode {subcode}): {msg}"
            except Exception:
                status["error_code"] = AuthErrorCode.UNKNOWN
                status["error_message"] = str(e)
        except Exception as e:
            status["error_code"] = AuthErrorCode.NETWORK_ERROR
            status["error_message"] = f"Network failure connecting to Meta Graph API: {e}"

        return status
