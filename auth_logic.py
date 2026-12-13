from datetime import datetime, timedelta
import hashlib
import json
import os
import random
import secrets
from urllib import parse, request


class AuthStore:

    def __init__(self, users_path: str = "records/users.json"):
        self.users_path = users_path
        self.pending_otps = {}
        self.sms_api_key = os.environ.get("FAST2SMS_API_KEY", "").strip()
        self._init_store()

    def _init_store(self):
        folder = os.path.dirname(self.users_path)
        if folder:
            os.makedirs(folder, exist_ok=True)
        if not os.path.exists(self.users_path):
            with open(self.users_path, mode="w", encoding="utf-8") as f:
                json.dump({}, f, indent=2)

    def _load_users(self) -> dict:
        if not os.path.exists(self.users_path):
            return {}
        with open(self.users_path, mode="r", encoding="utf-8") as f:
            try:
                data = json.load(f)
                return data if isinstance(data, dict) else {}
            except json.JSONDecodeError:
                return {}

    def _save_users(self, users: dict):
        self._init_store()
        with open(self.users_path, mode="w", encoding="utf-8") as f:
            json.dump(users, f, indent=2, ensure_ascii=False)

    @staticmethod
    def clean_mobile(mobile: str) -> str:
        digits = "".join(ch for ch in str(mobile) if ch.isdigit())
        if len(digits) > 10 and digits.startswith("91"):
            digits = digits[-10:]
        return digits

    @staticmethod
    def _hash_password(password: str, salt: str) -> str:
        digest = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            salt.encode("utf-8"),
            100_000,
        )
        return digest.hex()

    def user_exists(self, mobile: str) -> bool:
        return self.clean_mobile(mobile) in self._load_users()

    def get_user(self, mobile: str):
        return self._load_users().get(self.clean_mobile(mobile))

    def _send_sms_otp(self, mob: str, code: str) -> tuple[bool, str]:
        if not self.sms_api_key:
            return False, f"SMS API Key सेट नाही (Local Demo OTP: {code})"

        try:
            url = "https://www.fast2sms.com/dev/bulkV2"
            payload = parse.urlencode({
                "route": "otp",
                "variables_values": code,
                "numbers": mob,
            }).encode("utf-8")

            req = request.Request(
                url,
                data=payload,
                headers={
                    "authorization": self.sms_api_key,
                    "Content-Type": "application/x-www-form-urlencoded",
                },
                method="POST",
            )
            with request.urlopen(req, timeout=10) as resp:
                body = resp.read().decode("utf-8")
                data = json.loads(body)
                if data.get("return"):
                    return True, "तुमच्या मोबाइल नंबरवर SMS OTP पाठवला आहे."
                return False, f"SMS पाठवण्यात अडचण: {data.get('message', 'Unknown error')}"
        except Exception as exc:
            return False, f"SMS सेवा उपलब्ध नाही ({exc}). Local OTP: {code}"

    def create_otp(self, mobile: str) -> tuple[str, bool, str]:
        mob = self.clean_mobile(mobile)
        code = f"{random.randint(100000, 999999)}"
        self.pending_otps[mob] = {
            "otp": code,
            "expires": datetime.now() + timedelta(minutes=5),
        }
        sent_ok, status_msg = self._send_sms_otp(mob, code)
        return code, sent_ok, status_msg

    def verify_otp(self, mobile: str, otp_input: str) -> bool:
        mob = self.clean_mobile(mobile)
        entry = self.pending_otps.get(mob)
        if not entry:
            return False
        if datetime.now() > entry["expires"]:
            del self.pending_otps[mob]
            return False
        if entry["otp"] == str(otp_input).strip():
            del self.pending_otps[mob]
            return True
        return False

    def register_user(self, mobile: str, org_name: str, password: str):
        mob = self.clean_mobile(mobile)
        clean_org = (org_name or "").strip()

        if len(mob) != 10:
            return False, "कृपया वैध १० अंकी मोबाइल नंबर टाका."
        if not clean_org:
            return False, "कृपया हॉस्पिटल / सेंटरचे नाव टाका."
        if len(password) < 4:
            return False, "पासवर्ड किमान ४ अक्षरांचा असावा."

        users = self._load_users()
        if mob in users:
            return False, "हा मोबाइल नंबर आधीच नोंदणीकृत आहे. कृपया लॉगिन करा."

        salt = secrets.token_hex(8)
        users[mob] = {
            "mobile": mob,
            "full_name": clean_org,
            "org_name": clean_org,
            "salt": salt,
            "password_hash": self._hash_password(password, salt),
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
        self._save_users(users)
        return (
            True,
            "अकाउंट यशस्वीरित्या तयार झाले! आता तुमचा मोबाइल नंबर आणि पासवर्ड टाकून लॉगिन करा.",
        )

    def verify_password(self, mobile: str, password: str) -> bool:
        user = self.get_user(mobile)
        if not user:
            return False
        expected = self._hash_password(password, user["salt"])
        return secrets.compare_digest(expected, user["password_hash"])

    def update_org_name(self, mobile: str, new_org_name: str):
        mob = self.clean_mobile(mobile)
        users = self._load_users()
        if mob in users and new_org_name.strip():
            clean_name = new_org_name.strip()
            users[mob]["org_name"] = clean_name
            users[mob]["full_name"] = clean_name
            self._save_users(users)